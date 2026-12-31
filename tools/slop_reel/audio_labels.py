"""Human audio annotations on the main review clock, independent of the edit."""

import json
import os
import sqlite3
from bisect import bisect_left, bisect_right
from contextlib import closing
from dataclasses import dataclass
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from audio_hump import adjacent_hump, hump_at
from level_plot import HEADER
from player import mpv
from timecode import format_timecode
from timeline import Waveform

TAGS = {
    "B": "Breath",
    "T": "Typing",
    "C": "Click",
    "S": "Speech",
    "L": "Laugh",
    "O": "Other",
    "Q": "Quiet",
    "X": "Unsure",
}
EXCLUSIVE = {"Q", "X"}
CONTEXT_MS = 600
AUDITIONS = {
    Qt.Key.Key_1: (
        "Before · 1",
        "before",
        "Play the 600 ms leading into the selection",
    ),
    Qt.Key.Key_2: ("Skip · 2", "skip", "Join the two sides without the selection"),
    Qt.Key.Key_3: ("After · 3", "after", "Play the 600 ms after the selection"),
    Qt.Key.Key_Space: ("Listen · Space", "selection", "Play just the selection"),
    Qt.Key.Key_R: ("Context · R", "context", "Include 600 ms on either side"),
}


HINT = "Click to seek · drag to label audio · Shift+click to select a hump"


@dataclass(frozen=True)
class Annotation:
    tags: list[str]
    note: str = ""

    @property
    def text(self):
        return " · ".join(filter(None, [", ".join(self.tags), self.note]))


class Labels:
    """One record per [in, out) on a specific revision of the reviewed file."""

    def __init__(self, path, root=None):
        self.source = Path(path).resolve()
        info = self.source.stat()
        self.identity = (str(self.source), info.st_size, info.st_mtime_ns)
        self.db = (
            root or Path.home() / ".local/state/slop-reel"
        ) / "audio-labels.sqlite3"

    def read(self):
        if not self.db.exists():
            return {}
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT start_ms,end_ms,labels,note FROM audio_labels WHERE source=? AND size=? AND mtime_ns=? ORDER BY start_ms,end_ms",
                self.identity,
            )
            return {
                (a, b): Annotation(json.loads(data), note) for a, b, data, note in rows
            }

    def connect(self):
        self.db.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        db = sqlite3.connect(self.db, timeout=0.5)
        db.execute("""CREATE TABLE IF NOT EXISTS audio_labels (
          source TEXT, size INTEGER, mtime_ns INTEGER, start_ms INTEGER, end_ms INTEGER,
          labels TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', PRIMARY KEY(source,size,mtime_ns,start_ms,end_ms),
          CHECK(start_ms>=0 AND end_ms>start_ms))""")
        if not db.execute(
            "SELECT 1 FROM pragma_table_info('audio_labels') WHERE name='note'"
        ).fetchone():
            with db:
                db.execute("BEGIN IMMEDIATE")
                if not any(
                    c[1] == "note"
                    for c in db.execute("PRAGMA table_info(audio_labels)")
                ):
                    db.execute(
                        "ALTER TABLE audio_labels ADD COLUMN note TEXT NOT NULL DEFAULT ''"
                    )
        return db

    def save(self, old, span, labels):
        info = self.source.stat()
        if (info.st_size, info.st_mtime_ns) != self.identity[1:]:
            raise ValueError("The recording changed. Reopen it before labeling.")
        with closing(self.connect()) as db, db:
            if old is not None:
                previous, values = old
                deleted = db.execute(
                    "DELETE FROM audio_labels WHERE source=? AND size=? AND mtime_ns=? AND start_ms=? AND end_ms=? AND labels=? AND note=?",
                    (*self.identity, *previous, json.dumps(values.tags), values.note),
                )
                if not deleted.rowcount:
                    raise ValueError(
                        "This label changed in another window. Select it again."
                    )
            if labels:
                db.execute(
                    "INSERT INTO audio_labels(source,size,mtime_ns,start_ms,end_ms,labels,note) VALUES (?,?,?,?,?,?,?)",
                    (*self.identity, *span, json.dumps(labels.tags), labels.note),
                )


class LabelWaveform(Waveform):
    notice = Signal(str)

    def __init__(self, path, player, root=None):
        super().__init__(flexible_height=True)
        self.player = player
        self.above = None
        self.store = Labels(path, root)
        self.preview = None
        self.saved = {}
        self.spans = []
        self.selection = None
        self.editing = None
        self.last_saved = None
        self.humps = QPushButton("Labels · U")
        self.humps.setCheckable(True)
        self.humps.setToolTip(
            "Show saved labels and click humps (U) · Shift+click once without this mode"
        )
        self.humps.toggled.connect(self.toggle_labels)
        self.history = QWidget()
        row = QHBoxLayout(self.history)
        row.setContentsMargins(6, 0, 6, 0)
        self.count = QLabel()
        row.addWidget(self.count)
        self.items = QListWidget()
        self.items.setAccessibleName("Saved audio labels")
        self.items.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.items.setFlow(QListWidget.Flow.LeftToRight)
        self.items.setHorizontalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.items.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.items.setFixedHeight(self.items.fontMetrics().height() + 28)
        self.items.setStyleSheet("""
            QListWidget { border: none; background: transparent; }
            QListWidget::item { background: #203948; color: #a8f3df; padding: 4px 8px; margin-right: 4px; border-radius: 4px; }
            QListWidget::item:selected { background: #70e5cc; color: #10202a; }
        """)
        self.items.itemClicked.connect(self.open_item)
        row.addWidget(self.items, 1)
        self.history.hide()
        self.zoom_changed.connect(self.reset_hover)
        self.hover_span = None
        self.press = None
        self.anchor = None
        self.bar = QWidget()
        layout = QVBoxLayout(self.bar)
        layout.setContentsMargins(6, 3, 6, 4)
        layout.setSpacing(3)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.stamp = QLabel()
        self.stamp.setStyleSheet("color:#74e8d1;font-weight:600")
        top.addWidget(self.stamp)
        self.note = QLineEdit()
        self.note.setPlaceholderText("Add a note · /")
        self.note.setAccessibleName("Audio note")
        self.note.setMaxLength(2000)
        self.note.setStyleSheet(
            "QLineEdit {padding:5px; border:1px solid #4a6473; border-radius:4px} QLineEdit:focus {border-color:#74e8d1}"
        )
        self.note.textChanged.connect(self.refresh)
        self.note.returnPressed.connect(self.commit)
        top.addWidget(self.note, 1)

        def button(row, title, callback):
            btn = QPushButton(title)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.clicked.connect(callback)
            row.addWidget(btn)
            return btn

        button(row, "‹ K", lambda: self.navigate(-1)).setToolTip("Previous hump · K")
        button(row, "Pick · P", self.pick).setToolTip(
            "Select the hump at the playhead · P"
        )
        button(row, "J ›", lambda: self.navigate(1)).setToolTip("Next hump · J")
        self.stamp.setToolTip("Nudge In 5 ms with , or . · hold Shift to nudge Out")
        self.auditions = {}
        for title, mode, hint in AUDITIONS.values():
            btn = button(top, title, lambda checked=False, m=mode: self.listen(m))
            btn.setToolTip(hint)
            self.auditions[mode] = btn
        self.remove_button = button(
            top, "Delete label", lambda: self.commit(remove=True)
        )
        button(top, "Cancel · Esc", self.clear)
        tags = QHBoxLayout()
        layout.addLayout(tags)
        self.buttons = {}
        for key, title in TAGS.items():
            btn = button(
                tags,
                title + " · " + key,
                lambda checked, k=key: self.choose(k, checked),
            )
            btn.setCheckable(True)
            self.buttons[key] = btn
        self.save_button = button(tags, "Save · Enter", self.commit)
        self.save_button.setEnabled(False)
        self.bar.hide()
        self.setToolTip(HINT)

    def review_layout(self, split):
        """Keep the video and waveform stretch factors independent of tools."""
        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.above = QVBoxLayout()
        self.above.setSpacing(0)
        self.above.addWidget(split, 1)
        layout.addLayout(self.above, 1)
        layout.addWidget(self)
        self.below = QVBoxLayout()
        self.below.setSpacing(0)
        layout.addLayout(self.below)
        for tools in (self.history, self.bar):
            self.below.addWidget(tools)
        self.video_minimum = self.player.minimumHeight()
        self.expanded_height = None
        self.added_heights = {}
        return layout

    def show_tools(self, tools, show):
        if show == (not tools.isHidden()):
            return
        win = self.window()
        if self.above is None or not win.isVisible():
            tools.setVisible(show)
            return
        # Only undo height we added ourselves. Respect manual window resizing.
        normal = not (win.isMaximized() or win.isFullScreen())
        if not normal or win.height() != self.expanded_height:
            self.added_heights.clear()
        if show:
            room = (
                win.screen().availableGeometry().bottom() - win.frameGeometry().bottom()
            )
            height = tools.sizeHint().height()
            grow = normal and height <= room
            target = self.below if grow else self.above
            if target.indexOf(tools) < 0:
                (self.above if grow else self.below).removeWidget(tools)
                target.addWidget(tools)
            if grow:
                self.added_heights[tools] = height

        # Leave the split pane's combined minimum unchanged, including when
        # the half-height waveform has already squeezed the picture.
        tools.setVisible(show)
        occupied = sum(
            row.sizeHint().height()
            for row in (self.history, self.bar)
            if not row.isHidden() and self.above.indexOf(row) >= 0
        )
        self.player.setMinimumHeight(max(1, self.video_minimum - occupied))
        change = (
            self.added_heights.get(tools, 0)
            if show
            else -self.added_heights.pop(tools, 0)
        )
        if change:
            win.resize(win.width(), win.height() + change)
        self.expanded_height = win.height() if self.added_heights else None

    @property
    def zoom_center(self):
        if self.selection and self.selection[0] < self.selection[1]:
            return sum(self.selection) / 2000
        return self.position

    def set_position(self, position):
        if self.last_saved and self.position != position:
            self.last_saved = None
            self.sync_history()
        # A paused player still publishes its time every 40 ms. Keep the
        # selection in view during zoom until playback actually moves.
        if (self.selection or self.last_saved) and self.position == position:
            return
        previous_start = self.start
        super().set_position(position)
        if self.start != previous_start:
            self.reset_hover()

    def toggle_labels(self, enabled):
        self.reset_hover()
        if enabled and self.selection is None:
            self.reload_labels()
        self.show_tools(self.history, enabled)
        self.sync_history()

    def sync_history(self):
        span = self.editing or self.last_saved
        if span and span in self.saved:
            self.items.setCurrentRow(bisect_left(self.spans, span))
            self.items.scrollToItem(self.items.currentItem())
        else:
            self.items.setCurrentRow(-1)

    def open_item(self, item):
        if self.can_leave():
            self.select(self.spans[self.items.row(item)], existing=True)
            self.reveal()
            self.setFocus()
        else:
            self.sync_history()

    def reload_labels(self):
        try:
            self.saved = self.store.read()
        except (OSError, sqlite3.Error, ValueError) as e:
            self.notice.emit(f"Cannot read audio labels: {e}")
        self.spans = list(self.saved)  # sorted by (in, out) in Labels.read
        self.count.setText(f"{len(self.spans)} saved · ⇧K / ⇧J")
        self.items.clear()
        for (a, b), annotation in self.saved.items():
            text = self.items.fontMetrics().elidedText(
                annotation.text, Qt.TextElideMode.ElideRight, 200
            )
            item = QListWidgetItem(f"{format_timecode(a / 1000)}  {text}")
            item.setToolTip(
                f"<b>{escape(annotation.text)}</b><br>{b - a} ms · click to review"
            )
            self.items.addItem(item)
        self.sync_history()
        self.update()

    def stop_preview(self):
        if self.preview is not None:
            self.preview.stop()

    def shutdown(self):
        if self.preview is not None:
            self.preview.terminate()
            self.preview = None

    def listen(self, mode):
        if not self.selection or not self.auditions[mode].isEnabled():
            return
        a, b = self.selection
        left = max(0, a - CONTEXT_MS)
        right = min(round(self.duration * 1000), b + CONTEXT_MS)
        source = str(self.store.source)
        if mode == "skip" and left < a and b < right:
            # One gapless mpv edit list. Escape the path by byte count for
            # Unicode names and literal EDL delimiters. Taper only the join
            # (2 ms per side) so the preview doesn't manufacture a tick.
            ref = f"%{len(os.fsencode(source))}%{source}"
            join = (a - left) / 1000
            source = (
                f"edl://{ref},{left / 1000:.3f},{join:.3f};"
                f"{ref},{b / 1000:.3f},{(right - b) / 1000:.3f}"
            )
            options = {
                "af": f"[lavfi=[aeval='val(ch)*clip(abs(t-{join:.3f})*500,0,1)':c=same]]"
            }
        else:
            start, end = {
                "before": (left, a),
                "after": (b, right),
                "skip": (left, a) if left < a else (b, right),
                "selection": (a, b),
                "context": (left, right),
            }[mode]
            options = {"start": f"{start / 1000:.3f}", "end": f"{end / 1000:.3f}"}
        self.player.engine.pause = True
        if self.preview is None:
            self.preview = mpv.MPV(
                vid="no", aid=1, audio_display="no", config=False, terminal=False
            )
        self.preview.loadfile(source, **options)

    def choose(self, key, checked):
        if checked:
            for k, button in self.buttons.items():
                if k != key and (key in EXCLUSIVE or k in EXCLUSIVE):
                    button.setChecked(False)
        self.refresh()

    def tags(self):
        return [
            TAGS[k].lower() for k, button in self.buttons.items() if button.isChecked()
        ]

    def refresh(self):
        if self.selection is None:
            return
        a, b = self.selection
        self.stamp.setText(
            f"{format_timecode(a / 1000)} – {format_timecode(b / 1000)}   ·   {b - a} ms"
            if a < b
            else "In marked · move playhead and press O"
        )
        self.remove_button.setVisible(self.editing is not None)
        self.note.setEnabled(a < b)
        before = a > 0
        after = b < round(self.duration * 1000)
        available = {"before": before, "after": after, "skip": before or after}
        for mode, btn in self.auditions.items():
            btn.setEnabled(a < b and available.get(mode, True))
        self.save_button.setEnabled(
            a < b and bool(self.tags() or self.note.text().strip())
        )
        self.update()

    def select(self, span, existing=False):
        self.stop_preview()
        self.player.engine.pause = True
        self.last_saved = None
        self.selection = span
        self.editing = span if existing else None
        self.hover_span = None
        annotation = self.saved[span] if existing else Annotation([])
        for k, button in self.buttons.items():
            button.setChecked(TAGS[k].lower() in annotation.tags)
        self.note.setText(annotation.note)
        self.refresh()
        self.show_tools(self.bar, True)
        self.sync_history()

    def clear(self):
        self.stop_preview()
        self.selection = self.editing = self.press = self.anchor = None
        self.note.clear()
        self.setFocus()
        self.show_tools(self.bar, False)
        self.sync_history()
        self.unsetCursor()
        self.set_position(self.position)
        self.update()

    def commit(self, *, remove=False):
        annotation = (
            None if remove else Annotation(self.tags(), self.note.text().strip())
        )
        if not remove and not self.save_button.isEnabled():
            return
        old = (self.editing, self.saved[self.editing]) if self.editing else None
        try:
            self.store.save(old, self.selection, annotation)
        except (OSError, ValueError, sqlite3.Error) as e:
            self.notice.emit(f"Audio labels unchanged: {e}")
            return
        self.notice.emit(
            "Deleted audio label"
            if remove
            else f"Saved {', '.join(annotation.tags) or 'note'} · {self.stamp.text()}"
        )
        self.last_saved = None if remove else self.selection
        self.clear()
        self.reload_labels()

    def can_leave(self):
        if self.selection is None:
            return True
        original = self.saved.get(self.editing, Annotation([]))
        if (self.editing and self.selection != self.editing) or original != Annotation(
            self.tags(), self.note.text().strip()
        ):
            self.notice.emit("Save with Enter or cancel with Esc before moving on.")
            return False
        return True

    def reveal(self, edge=None):
        a, b = self.selection
        if a / 1000 < self.start or b / 1000 > self.start + self.span:
            focus = self.zoom_center if edge is None else self.selection[edge] / 1000
            self.set_start(focus - self.span / 2)
            self.reset_hover()

    def match_hump(self, span):
        # Approaching the same sound from opposite sides can shift a valley
        # a few samples. Reopen a unique close match, preserving hand trims.
        if not span or span in self.saved:
            return span
        a, b = span
        matches = [
            (x, y) for x, y in self.spans if abs(x - a) <= 10 and abs(y - b) <= 10
        ]
        return matches[0] if len(matches) == 1 else span

    def pick(self):
        if not self.can_leave():
            return
        if span := self.match_hump(hump_at(self.peaks, self.position, self.duration)):
            self.select(span, existing=span in self.saved)
            self.reveal()
        else:
            self.notice.emit(
                "No clear hump here. Use K / J to browse or I / O to mark a range."
            )

    def navigate(self, direction, saved_only=False):
        if not self.can_leave():
            return
        anchor = self.selection or self.last_saved
        if saved_only:
            if not self.humps.isChecked():
                self.humps.setChecked(True)
            if not self.saved:
                self.notice.emit("No saved labels for this recording yet.")
                return
            if anchor:
                index = (
                    bisect_right(self.spans, anchor)
                    if direction > 0
                    else bisect_left(self.spans, anchor) - 1
                )
            else:
                index = bisect_left(self.spans, (round(self.position * 1000), 0))
                if direction < 0:
                    index -= 1
            span = self.spans[index % len(self.spans)]
        else:
            pos = anchor[1 if direction > 0 else 0] / 1000 if anchor else self.position
            span = self.match_hump(
                adjacent_hump(self.peaks, pos, self.duration, direction)
            )
            if span is None:
                self.notice.emit("No more humps in that direction.")
                return
        self.select(span, existing=span in self.saved)
        self.reveal()

    def nudge(self, out, delta):
        a, b = self.selection
        self.stop_preview()
        if out:
            b = max(a + 1, min(round(self.duration * 1000), b + delta))
        else:
            a = max(0, min(b - 1, a + delta))
        self.selection = (a, b)
        self.reveal(int(out))
        self.refresh()

    def handle_label_key(self, event):
        key = event.key()
        modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        shift = modifiers == Qt.KeyboardModifier.ShiftModifier
        if modifiers and not shift:
            return False
        if key in (Qt.Key.Key_J, Qt.Key.Key_K):
            self.navigate(1 if key == Qt.Key.Key_J else -1, saved_only=shift)
            return True
        if self.selection and self.selection[0] < self.selection[1]:
            # Qt can report the shifted punctuation itself on macOS.
            if key in (Qt.Key.Key_Comma, Qt.Key.Key_Less):
                self.nudge(shift or key == Qt.Key.Key_Less, -5)
                return True
            if key in (Qt.Key.Key_Period, Qt.Key.Key_Greater):
                self.nudge(shift or key == Qt.Key.Key_Greater, 5)
                return True
        if shift:
            return False
        if key == Qt.Key.Key_P:
            if not event.isAutoRepeat():
                self.pick()
            return True
        if key == Qt.Key.Key_U:
            if not event.isAutoRepeat():
                self.humps.click()
            return True
        if (
            key == Qt.Key.Key_I
            and len(self.peaks)
            and (not self.selection or self.selection[0] == self.selection[1])
        ):
            if not event.isAutoRepeat():
                ms = round(max(0, min(self.duration, self.position)) * 1000)
                self.select((ms, ms))
            return True
        if self.selection is None:
            return False
        a, b = self.selection
        if key == Qt.Key.Key_Escape:
            self.clear()
        elif a == b:
            if key != Qt.Key.Key_O:
                return False
            end = round(min(self.duration, self.position) * 1000)
            if end > a:
                self.select((a, end), existing=(a, end) in self.saved)
            else:
                self.notice.emit("Place Out after In.")
        elif key == Qt.Key.Key_Slash:
            self.note.setFocus()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat():
                self.commit()
        elif key in AUDITIONS:
            if not event.isAutoRepeat():
                self.auditions[AUDITIONS[key][1]].click()
        elif 0 <= key < 128 and chr(key) in self.buttons:
            if not event.isAutoRepeat():
                self.buttons[chr(key)].click()
        else:
            return False
        return True

    @property
    def strip_y(self):
        return self.height() - 33

    def edges(self, span):
        return tuple(self.x_at(t / 1000) for t in span)

    def marker(self, pos):
        if self.strip_y - 2 <= pos.y() < self.strip_y + 8:
            for span in self.saved:
                a, b = self.edges(span)
                if a <= pos.x() < max(a + 4, b):
                    return span
        return None

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        for span in self.saved:
            a, b = self.edges(span)
            p.fillRect(a, self.strip_y, max(4, b - a), 6, QColor("#70e5cc"))
        if self.hover_span:
            a, b = self.edges(self.hover_span)
            top = self.plot_top + (HEADER if self.levels_visible else 0)
            p.fillRect(
                a,
                top,
                max(2, b - a),
                self.height() - 24 - top,
                QColor(85, 229, 197, 32),
            )
            p.fillRect(a, top, max(2, b - a), 3, QColor("#70e5cc"))
        if self.selection:
            a, b = self.edges(self.selection)
            top = self.plot_top + (HEADER if self.levels_visible else 0)
            h = self.height() - 24 - top
            p.fillRect(a, top, b - a, h, QColor(85, 229, 197, 50))
            for x in (a, b):
                p.fillRect(x - 1, top, 2, h, QColor("#70e5cc"))
        p.end()

    def reset_hover(self):
        self.hover_span = None
        self.unsetCursor()
        self.update()

    def leaveEvent(self, event):
        self.reset_hover()
        super().leaveEvent(event)

    def picking(self, event):
        if self.selection and self.selection[0] == self.selection[1]:
            return False  # I/O still needs a normal seek.
        return (
            self.humps.isChecked()
            or bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        ) and self.plot_top <= event.position().y() < self.height() - 24

    def hump(self, pt):
        return self.match_hump(hump_at(self.peaks, self.time_at(pt.x()), self.duration))

    def mousePressEvent(self, event):
        self.reset_hover()
        pt = event.position()
        if (
            event.button() != Qt.MouseButton.LeftButton
            or not len(self.peaks)
            or pt.y() < self.plot_top
        ):
            return super().mousePressEvent(event)
        self.press = pt
        self.anchor = None
        if self.selection and self.selection[0] != self.selection[1]:
            for edge, x in enumerate(self.edges(self.selection)):
                if abs(x - pt.x()) <= 5:
                    self.anchor = self.selection[1 - edge]
                    break

    def drag_to(self, pt):
        if abs(pt.x() - self.press.x()) < 3 and self.anchor is None:
            return
        if self.anchor is None:
            if not self.can_leave():
                return
            self.anchor = round(self.time_at(self.press.x()) * 1000)
            self.select((self.anchor, self.anchor))
        end = round(self.time_at(pt.x()) * 1000)
        if end != self.anchor:
            self.selection = tuple(sorted((self.anchor, end)))
            self.refresh()

    def mouseMoveEvent(self, event):
        if self.press is not None:
            self.drag_to(event.position())
            return
        if self.hover_span:
            self.hover_span = None
            self.update()
        resizing = (
            self.selection
            and self.selection[0] < self.selection[1]
            and any(
                abs(x - event.position().x()) <= 5 for x in self.edges(self.selection)
            )
        )
        if resizing:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        else:
            self.unsetCursor()
        if span := self.marker(event.position()):
            self.setToolTip(
                f"<b>{escape(self.saved[span].text)}</b><br>{span[0] / 1000:.3f}–{span[1] / 1000:.3f}s · click to edit"
            )
            return
        if self.picking(event) and not resizing:
            self.hover_span = self.hump(event.position())
            if self.hover_span:
                self.setCursor(Qt.CursorShape.CrossCursor)
                self.setToolTip(
                    "Click to select this hump · drag to choose your own edges"
                )
            else:
                self.setToolTip("No clear hump · drag to choose your own edges")
            self.update()
            return
        super().mouseMoveEvent(event)
        if self.toolTip() == "Click to seek":
            self.setToolTip(HINT)

    def mouseReleaseEvent(self, event):
        if self.press is None or event.button() != Qt.MouseButton.LeftButton:
            return super().mouseReleaseEvent(event)
        self.drag_to(event.position())
        if self.anchor is None and self.can_leave():
            if span := self.marker(self.press):
                self.select(span, existing=True)
            elif self.picking(event):
                if span := self.hump(self.press):
                    self.select(span, existing=span in self.saved)
                else:
                    self.notice.emit("No clear hump here. Drag to mark the range.")
            else:
                self.highlight_target = None
                if self.selection and self.selection[0] != self.selection[1]:
                    self.clear()
                self.seek.emit(self.time_at(self.press.x()))
        self.press = self.anchor = None

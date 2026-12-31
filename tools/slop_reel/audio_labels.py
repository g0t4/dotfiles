"""Human audio annotations on the main review clock, independent of the edit."""

import json
import sqlite3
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
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from audio_hump import hump_at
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
        self.store = Labels(path, root)
        self.preview = None
        self.saved = {}
        self.selection = None
        self.editing = None
        self.humps = QPushButton("Humps · U")
        self.humps.setCheckable(True)
        self.humps.setToolTip(
            "Click a waveform hump to mark it (U) · Shift+click once without this mode"
        )
        self.humps.toggled.connect(self.reset_hover)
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

        button(top, "Listen · Space", lambda: self.listen(0))
        button(top, "Context · R", lambda: self.listen(600))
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

    @property
    def zoom_center(self):
        if self.selection and self.selection[0] < self.selection[1]:
            return sum(self.selection) / 2000
        return self.position

    def set_position(self, position):
        # A paused player still publishes its time every 40 ms. Keep the
        # selection in view during zoom until playback actually moves.
        if self.selection and self.position == position:
            return
        previous_start = self.start
        super().set_position(position)
        if self.start != previous_start:
            self.reset_hover()

    def reload_labels(self):
        try:
            self.saved = self.store.read()
        except (OSError, sqlite3.Error, ValueError) as e:
            self.notice.emit(f"Cannot read audio labels: {e}")
        self.update()

    def stop_preview(self):
        if self.preview is not None:
            self.preview.stop()

    def shutdown(self):
        if self.preview is not None:
            self.preview.terminate()
            self.preview = None

    def listen(self, pad):
        if not self.selection or self.selection[0] == self.selection[1]:
            return
        a, b = self.selection
        self.player.engine.pause = True
        if self.preview is None:
            self.preview = mpv.MPV(
                vid="no", aid=1, audio_display="no", config=False, terminal=False
            )
        self.preview.loadfile(
            str(self.store.source),
            start=f"{max(0, a - pad) / 1000:.3f}",
            end=f"{min(self.duration, (b + pad) / 1000):.3f}",
        )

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
        self.save_button.setEnabled(
            a < b and bool(self.tags() or self.note.text().strip())
        )
        self.update()

    def select(self, span, existing=False):
        self.stop_preview()
        self.player.engine.pause = True
        self.selection = span
        self.editing = span if existing else None
        self.hover_span = None
        annotation = self.saved[span] if existing else Annotation([])
        for k, button in self.buttons.items():
            button.setChecked(TAGS[k].lower() in annotation.tags)
        self.note.setText(annotation.note)
        self.refresh()
        self.bar.show()

    def clear(self):
        self.stop_preview()
        self.selection = self.editing = self.press = self.anchor = None
        self.note.clear()
        self.setFocus()
        self.bar.hide()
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
        self.clear()
        self.reload_labels()

    def handle_label_key(self, event):
        key = event.key()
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
                self.select((a, end))
            else:
                self.notice.emit("Place Out after In.")
        elif key == Qt.Key.Key_Slash:
            self.note.setFocus()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat():
                self.commit()
        elif key in (Qt.Key.Key_Space, Qt.Key.Key_R):
            if not event.isAutoRepeat():
                self.listen(0 if key == Qt.Key.Key_Space else 600)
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
        return hump_at(self.peaks, self.time_at(pt.x()), self.duration)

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
        if self.anchor is None:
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

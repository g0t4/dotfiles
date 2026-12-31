"""Human audio annotations on the main review clock, independent of the edit."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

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
                "SELECT start_ms,end_ms,labels FROM audio_labels WHERE source=? AND size=? AND mtime_ns=? ORDER BY start_ms,end_ms",
                self.identity,
            )
            return {(a, b): json.loads(data) for a, b, data in rows}

    def connect(self):
        self.db.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        db = sqlite3.connect(self.db, timeout=0.5)
        db.execute("""CREATE TABLE IF NOT EXISTS audio_labels (
          source TEXT, size INTEGER, mtime_ns INTEGER, start_ms INTEGER, end_ms INTEGER,
          labels TEXT NOT NULL, PRIMARY KEY(source,size,mtime_ns,start_ms,end_ms),
          CHECK(start_ms>=0 AND end_ms>start_ms))""")
        return db

    def save(self, old, span, labels):
        info = self.source.stat()
        if (info.st_size, info.st_mtime_ns) != self.identity[1:]:
            raise ValueError("The recording changed. Reopen it before labeling.")
        with closing(self.connect()) as db, db:
            if old is not None:
                previous, values = old
                deleted = db.execute(
                    "DELETE FROM audio_labels WHERE source=? AND size=? AND mtime_ns=? AND start_ms=? AND end_ms=? AND labels=?",
                    (*self.identity, *previous, json.dumps(values)),
                )
                if not deleted.rowcount:
                    raise ValueError(
                        "This label changed in another window. Select it again."
                    )
            if labels:
                db.execute(
                    "INSERT INTO audio_labels VALUES (?,?,?,?,?,?)",
                    (*self.identity, *span, json.dumps(labels)),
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
        top.addWidget(self.stamp, 1)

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
        self.setToolTip("Click to seek · drag to label audio · I / O at playhead")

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
        super().set_position(position)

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
        a, b = self.selection
        self.stamp.setText(
            f"{format_timecode(a / 1000)} – {format_timecode(b / 1000)}   ·   {b - a} ms"
            if a < b
            else "In marked · move playhead and press O"
        )
        self.remove_button.setVisible(self.editing is not None)
        self.save_button.setEnabled(a < b and bool(self.tags()))
        self.update()

    def select(self, span, existing=False):
        self.stop_preview()
        self.player.engine.pause = True
        self.selection = span
        self.editing = span if existing else None
        for k, button in self.buttons.items():
            button.setChecked(existing and TAGS[k].lower() in self.saved[span])
        self.refresh()
        self.bar.show()

    def clear(self):
        self.stop_preview()
        self.selection = self.editing = self.press = self.anchor = None
        self.bar.hide()
        self.unsetCursor()
        self.set_position(self.position)
        self.update()

    def commit(self, *, remove=False):
        tags = [] if remove else self.tags()
        if not remove and not self.save_button.isEnabled():
            return
        old = (self.editing, self.saved[self.editing]) if self.editing else None
        try:
            self.store.save(old, self.selection, tags)
        except (OSError, ValueError, sqlite3.Error) as e:
            self.notice.emit(f"Audio labels unchanged: {e}")
            return
        self.notice.emit(
            "Deleted audio label"
            if remove
            else f"Saved {', '.join(tags)} · {self.stamp.text()}"
        )
        self.clear()
        self.reload_labels()

    def handle_label_key(self, event):
        key = event.key()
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
        if self.selection:
            a, b = self.edges(self.selection)
            top = self.plot_top + (HEADER if self.levels_visible else 0)
            h = self.height() - 24 - top
            p.fillRect(a, top, b - a, h, QColor(85, 229, 197, 50))
            for x in (a, b):
                p.fillRect(x - 1, top, 2, h, QColor("#70e5cc"))
        p.end()

    def mousePressEvent(self, event):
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
        if self.selection and any(
            abs(x - event.position().x()) <= 5 for x in self.edges(self.selection)
        ):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        else:
            self.unsetCursor()
        if span := self.marker(event.position()):
            self.setToolTip(
                f"{', '.join(self.saved[span])} · {span[0] / 1000:.3f}–{span[1] / 1000:.3f}s · click to edit"
            )
            return
        super().mouseMoveEvent(event)
        if self.toolTip() == "Click to seek":
            self.setToolTip("Click to seek · drag to label audio · I / O at playhead")

    def mouseReleaseEvent(self, event):
        if self.press is None or event.button() != Qt.MouseButton.LeftButton:
            return super().mouseReleaseEvent(event)
        self.drag_to(event.position())
        if self.anchor is None:
            if span := self.marker(self.press):
                self.select(span, existing=True)
            else:
                self.highlight_target = None
                if self.selection and self.selection[0] != self.selection[1]:
                    self.clear()
                self.seek.emit(self.time_at(self.press.x()))
        self.press = self.anchor = None

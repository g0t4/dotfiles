"""Temporary dialogue selections on expanded source waveforms."""

from bisect import bisect_right
from collections import Counter
from dataclasses import replace
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from cut_sequence import Piece, handoff, playlist, stamp
from full_take import DUAL_PREVIEW, MIC_DELAY_MS, FullTake, take_directory
from media import waveform
from player import Player, handle_speed_key
from take_catalog import load_catalog
from take_chapters import TakeSpan
from take_feedback import original
from take_navigation import HINT, arrow, destination
from timeline import Waveform
from word_alignment import align_words


class TakeScrollArea(QScrollArea):
    def keyPressEvent(self, event):
        # Let arrow presses from the focused waveform reach the dialog.
        if arrow(event):
            event.ignore()
            return
        super().keyPressEvent(event)


class Playground(QDialog):
    def __init__(self, parent, span=None, draft=None):
        super().__init__(parent)
        self.setObjectName("playground")
        QShortcut(QKeySequence.StandardKey.Close, self).activated.connect(self.reject)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.path = parent.path
        self.commands = parent.commands
        self.history = getattr(parent, "reviews", None)
        self.wave_jobs = parent.wave_jobs
        self.spans = tuple(parent.wave.takes)
        self.base = tuple(Piece.from_span(s) for s in self.spans)
        self.pieces = self.base
        self.take_colors = {}
        self.holds = TemporaryDirectory(prefix="slop-reel-holds-")
        self.hold_offset = None
        self.undo = []
        self.redo = []
        self.words = {}
        self.word_jobs = getattr(parent, "word_jobs", self.wave_jobs)
        self.words_button = QPushButton("Words · T")
        self.words_button.setAutoDefault(False)
        self.words_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.words_button.setCheckable(True)
        self.words_button.clicked.connect(self.toggle_words)
        self.closed = False
        self.loaded = False
        self.play_when_ready = False
        self.fine = False
        self.sources = {}
        self.requested = set()
        engine = getattr(parent.player, "engine", None)
        self.catalog = load_catalog(
            getattr(engine, "metadata", None), take_directory(self.path, 1).parent
        )
        self.filters = {}
        self.rows = []
        self.setWindowTitle(f"Playground · {self.path.name} · Temporary")
        self.resize(1280, 910)
        current = span or parent.wave.take_at(parent.player.position) or self.spans[0]
        self.index = self.spans.index(current)
        if draft:
            self.pieces = self.replacing(draft)
            if self.pieces != self.base:
                self.undo.append((self.base, self.index))
        edl, self.raw = self.media_for(self.pieces)
        self.player = Player(edl, self)
        self.player.engine.af = "lavfi=[pan=stereo|c0=c0|c1=c0]" if self.raw else ""
        self.player.loaded.connect(self.ready)
        self.status = QLabel()
        self.player.failed.connect(self.status.setText)
        layout = QVBoxLayout(self)
        self.picture = QStackedWidget()
        self.picture.addWidget(self.player)
        layout.addWidget(self.picture, 4)
        self.source_player = None
        self.source_ready = False
        self.source_number = None
        self.dual = QPushButton("Side by side · G")
        self.dual.setCheckable(True)
        self.dual.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.dual.setAutoDefault(False)
        self.dual.setToolTip(
            "Toggle framed edit and original screen + camera. Outside the selection, paused inspection shows both sources automatically."
        )
        self.dual.clicked.connect(lambda: self.show_picture(force=True))
        info = QHBoxLayout()
        close_key = QKeySequence(QKeySequence.StandardKey.Close).toString(QKeySequence.NativeText)
        info.addWidget(QLabel(f"PLAYGROUND   ·   Temporary   ·   Esc / {close_key} discards"))
        for group, key in [("Notes", "N"), ("Omitted", "H"), ("Trash", "⇧X")]:
            button = QPushButton()
            button.setCheckable(True)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setAutoDefault(False)
            button.clicked.connect(self.draw_rows)
            info.addWidget(button)
            self.filters[group] = button, key
        info.addWidget(self.words_button)
        info.addWidget(self.dual)
        info.addStretch()
        self.clock = QLabel()
        info.addWidget(self.clock)
        layout.addLayout(info)
        self.actions = {
            ord(k): b.click for b, k in self.filters.values() if len(k) == 1
        }
        self.actions[ord("T")] = self.words_button.click
        self.actions[ord("G")] = self.dual.click
        location = QAction("Copy location", self)
        location.setShortcut(QKeySequence("Ctrl+Alt+Shift+C"))
        location.triggered.connect(self.copy_location)
        self.addAction(location)
        for controls in [
            [
                ("Play / pause", "Space", self.toggle),
                ("Prev", "[", lambda: self.jump(-1)),
                ("Next", "]", lambda: self.jump(1)),
                ("Hear In", "P", lambda: self.audition(False)),
                ("Hear Out", "U", lambda: self.audition(True)),
                ("Full take", "F", self.detail),
                ("Hide cursor", "Q", self.toggle_cursor),
                ("Good Job", "V", self.approve),
                (
                    "Copy location",
                    location.shortcut().toString(QKeySequence.NativeText),
                    self.copy_location,
                ),
                ("Copy changes", "Y", self.copy_changes),
            ],
            [
                ("Set In", "I", lambda: self.mark("in")),
                ("Set Out", "O", lambda: self.mark("out")),
                ("Step 1 frame", "K", self.precision),
                ("Hold", "W", self.edit_hold),
                ("Reverse hold", "⇧W", self.reverse_hold),
                ("Split", "S", self.split),
                ("Duplicate", "B", self.duplicate),
                ("Remove", "X", self.remove),
                ("Undo", "Z", self.back),
                ("Redo", "⇧Z", self.forward),
                ("Reset", "R", self.reset),
            ],
        ]:
            row = QHBoxLayout()
            layout.addLayout(row)
            for name, key, action in controls:
                button = QPushButton(f"{name} · {key}")
                button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                button.setAutoDefault(False)
                button.clicked.connect(lambda checked=False, fn=action: fn())
                row.addWidget(button)
                if len(key) == 1 or key == "Space":
                    self.actions[ord(key) if key != "Space" else Qt.Key.Key_Space] = (
                        action
                    )
                if key == "Q":
                    self.cursor_button = button
                    button.setCheckable(True)
                    button.setToolTip(
                        "Hide the recorded pointer on this selection only. Split to isolate a shorter range."
                    )
                if key == "K":
                    self.precision_button = button
        self.scroll = TakeScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout.addWidget(self.scroll, 5)
        footer = QHBoxLayout()
        footer.addWidget(self.status, 1)
        footer.addWidget(QLabel(HINT))
        layout.addLayout(footer)
        self.draw_rows()
        neighbors = self.spans[max(0, self.index - 1) : self.index + 2]
        for number in dict.fromkeys(
            s.number for s in [current, *neighbors, *self.spans]
        ):
            self.load_source(number)
        self.target = round(parent.player.position * 1000)
        if draft:
            self.target = self.join_point(
                self.base[self.index].marks.in_ms == draft.in_ms
            )
        self.target = max(0, min(self.total - 1, self.target))
        self.follow(self.target)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(30)
        self.finished.connect(self.shutdown)

        # Keep the original window's video height. Give extra space to takes.
        layout.activate()
        self.picture.setMaximumHeight(self.picture.height())

    def open(self):
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.showMaximized()

    @property
    def piece(self):
        return self.pieces[self.index]

    @property
    def wave(self):
        return self.rows[self.index][1]

    def directory(self, number):
        folder = take_directory(self.path, number)
        if (
            not folder.is_dir()
            and number in self.catalog
            and self.catalog[number].label == "Notes"
        ):
            return folder.with_name(folder.name + "-production")
        return folder

    def media_for(self, pieces):
        return playlist(
            self.path,
            pieces,
            lambda n: self.directory(n) / "nocursor.mov",
            MIC_DELAY_MS,
            self.holds.name,
        )

    def load_source(self, number):
        if number in self.requested:
            return
        self.requested.add(number)
        path = self.directory(number) / "nocursor.mov"

        def done(result, error):
            if self.closed:
                return
            self.sources[number] = None if error else result
            if number in self.extras:
                self.update_extra(number)
            for i, p in enumerate(self.pieces):
                if p.origin.number == number:
                    self.update_row(i)

        if not path.is_file():
            done(None, True)
            return
        self.wave_jobs.submit(
            lambda: (
                None
                if self.closed
                else waveform(path, commands=self.commands, mic_delay_ms=MIC_DELAY_MS)
            ),
            done,
        )

    def toggle_words(self):
        # Queue the active take first. Shared recordings only need one job.
        for i in [self.index, *range(len(self.rows))]:
            self.row_words(self.pieces[i].origin.number, self.rows[i][1])
        for number, (_, wave) in self.extras.items():
            self.row_words(number, wave)

    def row_words(self, number, wave):
        visible = self.words_button.isChecked()
        wave.set_words_visible(visible)
        if not visible:
            return
        if number in self.words:
            if self.words[number] is not None:
                wave.set_words(self.words[number])
            return
        path = self.directory(number) / "nocursor.mov"
        if not path.is_file():
            return
        self.words[number] = None
        self.words_button.setText("Aligning… · T")

        def done(words, error):
            if self.closed:
                return
            if error or words is None:
                self.words.pop(number, None)
                if error:
                    self.status.setText(
                        f"Take {number:03} · word alignment failed · toggle T to retry"
                    )
            else:
                delay = MIC_DELAY_MS / 1000
                aligned = tuple(
                    replace(w, start=w.start + delay, end=w.end + delay) for w in words
                )
                self.words[number] = aligned
                for i, piece in enumerate(self.pieces):
                    if piece.origin.number == number:
                        self.rows[i][1].set_words(aligned)
                if number in self.extras:
                    self.extras[number][1].set_words(aligned)
            if None not in self.words.values():
                self.words_button.setText("Words · T")

        self.word_jobs.submit(
            lambda: None if self.closed else align_words(path, self.commands), done
        )

    def extra_rows(self):
        numbers = [p.origin.number for p in self.pieces]
        unused = [r for n, r in sorted(self.catalog.items()) if n not in numbers]
        for group, (button, key) in self.filters.items():
            count = sum(r.group == group for r in unused)
            button.setText(f"{group} {count} · {key}")
            button.setVisible(bool(count))
        # Group references before the following recorded take, never between
        # separate selections of that same take. Keep the comp order intact.
        slots = {}
        for r in unused:
            if self.filters[r.group][0].isChecked():
                i = next(
                    (i for i, n in enumerate(numbers) if n > r.number), len(numbers)
                )
                slots.setdefault(i, []).append(r)
        return slots

    def add_extra(self, column, r):
        row = QHBoxLayout()
        button = QPushButton()
        button.setAutoDefault(False)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setFixedSize(218, 66)
        button.setStyleSheet("color:#f5ce88" if r.group == "Notes" else "color:#abb5bf")
        button.clicked.connect(lambda: self.inspect_extra(r, 0))
        row.addWidget(button)
        wave = Waveform()
        wave.show_playhead = False
        wave.setFixedHeight(70)
        wave.seek.connect(lambda seconds: self.inspect_extra(r, seconds))
        row.addWidget(wave, 1)
        column.addLayout(row)
        self.extras[r.number] = (button, wave)
        self.row_words(r.number, wave)
        self.update_extra(r.number)
        self.load_source(r.number)

    def update_extra(self, number):
        button, wave = self.extras[number]
        r = self.catalog[number]
        source = self.sources.get(number)
        duration, peaks = source or (max(0.001, r.duration), [])
        wave.set_data(duration, peaks)
        available = (self.directory(number) / "camera.mov").is_file()
        button.setText(
            f"Take {number:03d}  ·  {r.label or 'Unlabeled'}\n{stamp(round(duration * 1000))}  ·  {'Listen' if available else 'Offline'}"
        )
        button.setEnabled(available)
        button.setToolTip("Reference only · excluded from playback and copy")
        wave.setToolTip(button.toolTip())

    def inspect_extra(self, r, seconds):
        directory = self.directory(r.number)
        if not (directory / "camera.mov").is_file():
            self.status.setText(f"Take {r.number:03} · original recording unavailable")
            return
        self.player.engine.pause = True
        self.play_when_ready = False
        span = TakeSpan(r.number, 0, r.duration, 0, r.label or "Unlabeled")
        popup = FullTake(self, directory, span, seconds, reference_only=True)
        popup.open()

    def draw_rows(self):
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(3, 3, 3, 3)
        column.setSpacing(5)
        self.rows = []
        self.hold_rows = {}
        self.extras = {}
        # Keep a take's color through splits, removals and undo.
        self.take_counts = Counter(p.origin.number for p in self.pieces)
        for number, count in self.take_counts.items():
            if count > 1 and number not in self.take_colors:
                hue = (330 + 137 * len(self.take_colors)) % 360
                self.take_colors[number] = QColor.fromHsv(hue, 165, 255).name()
        slots = self.extra_rows()
        self.starts = []
        total = 0
        for i, p in enumerate(self.pieces):
            for r in slots.get(i, []):
                self.add_extra(column, r)
            self.starts.append(total)
            total += p.length + p.hold_ms
            box = QWidget()
            row = QHBoxLayout(box)
            row.setContentsMargins(2, 2, 2, 2)
            label = QPushButton()
            label.setAutoDefault(False)
            label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            label.setFixedSize(218, 86)
            label.clicked.connect(
                lambda checked=False, i=i: self.select(i, self.pieces[i].marks.in_ms)
            )
            label.setToolTip(p.origin.title)
            row.addWidget(label)
            number = p.origin.number
            color = self.take_colors[number] if self.take_counts[number] > 1 else None
            wave = Waveform(take_color=color)
            wave.setFixedHeight(92)
            wave.seek.connect(
                lambda seconds, i=i: self.select(i, round(seconds * 1000))
            )
            row.addWidget(wave, 1)
            column.addWidget(box)
            self.rows.append((label, wave))
            self.row_words(p.origin.number, wave)
            self.update_row(i)
            if p.hold_ms:
                frame = "Next first frame" if p.hold_next else "Last frame"
                hold = QPushButton(
                    f"Ⅱ   Silent hold   ·   {frame}   ·   {p.hold_ms} ms   ·   Click to adjust or remove"
                )
                hold.setAutoDefault(False)
                hold.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                hold.clicked.connect(
                    lambda checked=False, i=i: self.edit_hold(
                        i, incoming=self.pieces[i].hold_next
                    )
                )
                column.addWidget(hold)
                self.hold_rows[i] = hold
        for r in slots.get(len(self.pieces), []):
            self.add_extra(column, r)
        column.addStretch()
        self.total = total
        # A key event on the old waveform may still be in flight.
        scroll_y = self.scroll.verticalScrollBar().value()
        previous = self.scroll.takeWidget()
        if previous is not None:
            previous.setParent(self.scroll)
            previous.hide()
            previous.deleteLater()
        self.scroll.setWidget(body)
        self.scroll.verticalScrollBar().setValue(scroll_y)
        if hasattr(self, "target"):
            self.wave.set_position(self.cursor / 1000)
        self.status.setText(
            "Green ranges play in order. Click the waveform to place a mark. "
            + (
                "Extended range · raw screen beyond rendered frames."
                if self.raw
                else ""
            )
        )
        QTimer.singleShot(0, self.reveal)

    def update_row(self, i):
        p = self.pieces[i]
        label, wave = self.rows[i]
        source = self.sources.get(p.origin.number)
        text = f"{i + 1:02}   {p.origin.label}    ·    {stamp(self.starts[i])}\n{stamp(p.marks.in_ms)} – {stamp(p.marks.out_ms)}"
        metrics = label.fontMetrics()
        width = label.width() - 32
        title = " ".join(p.origin.title.split())
        if title:
            visible = metrics.elidedText(title, Qt.TextElideMode.ElideRight, width)
            text += "\n" + visible.replace("&", "&&")
        recording = self.catalog.get(p.origin.number)
        details = []
        if recording and recording.label:
            details.append(recording.label)
        if p.hide_cursor:
            details.append("Cursor off")
        if source is None:
            details.append(
                "Source unavailable"
                if p.origin.number in self.sources
                else "Loading waveform…"
            )
        if details:
            status = "  ·  ".join(details)
            text += "\n" + metrics.elidedText(status, Qt.TextElideMode.ElideRight, width)
        if p.marks.approved:
            text = "✓ " + text
        label.setText(text)
        self.highlight(i)
        wave.used_range = p.marks.seconds
        wave.set_data(*(source or (p.marks.out_ms / 1000, [])))

    def highlight(self, i):
        label, wave = self.rows[i]
        wave.show_playhead = i == self.index
        style = (
            "background:#20544f;color:#cefff5;border:1px solid #67d7bd;"
            if wave.show_playhead
            else ""
        )
        if wave.take_color:
            style += f"border-left: 7px solid {wave.take_color};"
        label.setStyleSheet(style)
        wave.update()

    def reveal(self):
        if not self.closed:
            bar = self.scroll.verticalScrollBar()
            row = self.wave.parentWidget()
            top = row.y()
            bottom = self.hold_rows.get(self.index, row).geometry().bottom() + 1
            height = self.scroll.viewport().height()
            if top < bar.value():
                bar.setValue(top)
            elif bottom > bar.value() + height:
                bar.setValue(bottom - height)

    def activate(self, i, source_ms, hold_offset=None):
        self.hold_offset = hold_offset
        previous = self.index
        self.index = i
        if previous != i:
            self.highlight(previous)
            self.highlight(i)
            self.reveal()
        self.cursor_button.setChecked(self.piece.hide_cursor)
        self.cursor = source_ms
        self.wave.set_position(source_ms / 1000)
        self.refresh_clock()
        self.show_picture()

    def refresh_clock(self):
        source_ms = self.cursor
        prefix = "Ⅱ HOLD  " if self.hold_offset is not None else ""
        self.clock.setText(
            f"{prefix}{self.piece.origin.label}   ·   Source {stamp(source_ms)}   ·   Edit {stamp(self.position())} / {stamp(self.total)}   ·   {self.player.speed:g}×"
        )

    def source_loaded(self):
        if self.closed:
            return
        self.source_ready = True
        self.show_picture(force=True)

    def show_picture(self, *, force=False):
        # The edit player remains the audio clock. Only switch the picture.
        number = self.piece.origin.number
        a, b = original(self.piece.origin)
        outside = not a <= self.cursor < b
        paused = self.player.engine.pause
        selected = self.piece.marks.in_ms <= self.cursor < self.piece.marks.out_ms
        inspect = self.dual.isChecked() or (paused and (outside or not selected))
        if self.hold_offset is not None:
            inspect = False
        source = self.source_player
        if inspect and number != self.source_number:
            folder = self.directory(number)
            camera, screen = folder / "camera.mov", folder / "nocursor.mov"
            if not camera.is_file() or not screen.is_file():
                inspect = False
                self.status.setText(f"Take {number:03d} · original pair unavailable")
            else:
                self.source_ready = False
                self.source_number = number
                if source is None:
                    source = self.source_player = Player(camera, self)
                    source.loaded.connect(self.source_loaded)
                    source.failed.connect(self.status.setText)
                    source.engine.mute = True
                    source.engine.rebase_start_time = False
                    source.engine.audio_files = [str(screen)]
                    source.engine.lavfi_complex = DUAL_PREVIEW
                    self.picture.addWidget(source)
                else:
                    source.engine.pause = True
                    source.engine.audio_files = [str(screen)]
                    source.engine.play(str(camera))
        if not inspect:
            if source and self.picture.currentWidget() is source:
                source.engine.pause = True
                self.picture.setCurrentWidget(self.player)
            self.dual.setText("Raw screen · G" if outside else "Framed · G")
            return
        if self.dual.isChecked():
            self.dual.setText("Side by side · G")
        else:
            self.dual.setText("Auto sources · G")
        if self.picture.currentWidget() is not source:
            self.picture.setCurrentWidget(source)
            force = True
        if not self.source_ready:
            return
        target = self.cursor / 1000
        if source.speed != self.player.speed:
            source.engine.speed = self.player.speed
        if (
            force
            or paused
            or source.engine.pause
            or abs(source.position - target) > 0.2
        ):
            source.seek(target)
        if source.engine.pause != paused:
            source.engine.pause = paused

    def position(self):
        if self.hold_offset is not None:
            return self.starts[self.index] + self.piece.length + self.hold_offset
        return self.starts[self.index] + min(
            self.piece.length, max(0, self.cursor - self.piece.marks.in_ms)
        )

    def follow(self, ms):

        ms = max(0, min(self.total, ms))
        i = bisect_right(self.starts, ms) - 1
        piece = self.pieces[i]
        offset = ms - self.starts[i]
        if piece.hold_ms and offset >= piece.length:
            self.activate(i, piece.marks.out_ms - 1, offset - piece.length)
        else:
            self.activate(i, piece.marks.in_ms + offset)

    def ready(self):
        if self.closed:
            return
        # A queued file-loaded signal can belong to a superseded edit.
        engine = self.player.engine
        if engine.path != self.player.path or not engine.duration:
            return
        self.loaded = True
        self.player.engine.aid = 2 if self.raw else "auto"
        # A paused cursor can be outside the selected range while media loads.
        self.player.seek(self.target / 1000)
        self.reveal()
        if self.play_when_ready:
            self.play_when_ready = False
            self.player.engine.pause = False

    def seek(self, ms):
        self.target = max(0, min(self.total - 1, ms))
        self.follow(self.target)
        if self.loaded:
            self.player.seek(self.target / 1000)

    def select(self, i, ms):
        self.player.engine.pause = True
        self.play_when_ready = False
        self.activate(i, ms)
        self.target = min(self.total - 1, self.position())
        if self.loaded:
            self.player.seek(self.target / 1000)

    def tick(self):
        if self.loaded and not self.player.engine.pause:
            self.follow(round(self.player.position * 1000))
        elif (
            self.source_player
            and self.source_ready
            and not self.source_player.engine.pause
        ):
            self.show_picture(force=True)

    def toggle(self):
        if not self.loaded:
            self.play_when_ready = not self.play_when_ready
            return
        if self.player.engine.pause:
            if self.player.engine.eof_reached:
                self.seek(0)
            self.player.engine.pause = False
        else:
            self.player.engine.pause = True
            self.follow(round(self.player.position * 1000))

    def jump(self, direction):
        self.player.engine.pause = True
        self.seek(
            self.starts[max(0, min(len(self.pieces) - 1, self.index + direction))]
        )

    def join_point(self, tail):
        return max(
            0, self.starts[self.index] + (self.piece.length if tail else 0) - 2000
        )

    def audition(self, tail):
        self.seek(self.join_point(tail))
        if self.loaded:
            self.player.engine.pause = False
        else:
            self.play_when_ready = True

    def replacing(self, marks):
        return (
            self.pieces[: self.index]
            + (replace(self.piece, marks=marks),)
            + self.pieces[self.index + 1 :]
        )

    def toggle_cursor(self):
        row = replace(self.piece, hide_cursor=not self.piece.hide_cursor)
        self.change(
            self.pieces[: self.index] + (row,) + self.pieces[self.index + 1 :],
            self.index,
        )
        self.cursor_button.setChecked(self.piece.hide_cursor)

    def change(self, pieces, index, *, remember=True, tail=False):
        if self.pieces == pieces:
            return
        try:
            edl, raw = self.media_for(pieces)
        except ValueError as error:
            self.status.setText(str(error))
            return
        # A picture-only comparison should stay on the exact same frame.
        same_time = (
            index == self.index
            and len(pieces) == len(self.pieces)
            and all(
                old == new or old == replace(new, hide_cursor=old.hide_cursor)
                for old, new in zip(self.pieces, pieces)
            )
        )
        resume = same_time and (not self.player.engine.pause or self.play_when_ready)
        if remember:
            self.redo.clear()
            self.undo.append((self.pieces, self.index))
        self.player.engine.pause = True
        old = self.pieces
        old_index = self.index
        self.pieces, self.index, self.raw = pieces, index, raw
        self.loaded = False
        self.play_when_ready = resume
        if [(p.origin, p.hold_ms, p.hold_next) for p in old] != [
            (p.origin, p.hold_ms, p.hold_next) for p in pieces
        ]:
            self.draw_rows()
        else:
            self.total = 0
            for i, p in enumerate(pieces):
                if (
                    i in (old_index, index)
                    or p != old[i]
                    or self.starts[i] != self.total
                ):
                    self.starts[i] = self.total
                    self.update_row(i)
                self.total += p.length + p.hold_ms
            self.status.setText(
                "Extended range · raw screen beyond rendered frames."
                if raw
                else "Temporary changes · Y copies the sequence"
            )
        self.player.engine.af = "lavfi=[pan=stereo|c0=c0|c1=c0]" if raw else ""
        if same_time:
            self.target = min(self.total - 1, self.position())
            self.activate(index, self.cursor, self.hold_offset)
        else:
            self.target = self.starts[index] + (self.piece.length - 1 if tail else 0)
            self.follow(self.target)
        self.player.path = edl
        self.player.engine.play(edl)

    def approve(self):
        self.redo.clear()
        self.undo.append((self.pieces, self.index))
        self.pieces = self.replacing(self.piece.marks.toggle())
        self.update_row(self.index)
        self.status.setText(
            "Temporary approval · Y includes it in the handoff"
            if self.piece.marks.approved
            else "Approval removed"
        )

    def mark(self, edge):
        try:
            marks = self.piece.marks.at_playhead(
                edge, self.cursor / 1000, self.wave.duration
            )
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.change(self.replacing(marks), self.index, tail=edge == "out")

    def precision(self):
        self.fine = not self.fine
        self.precision_button.setText(
            "Step 5 ms · K" if self.fine else "Step 1 frame · K"
        )

    def nudge(self, edge, direction):
        marks = self.piece.marks.step(
            edge, direction, self.wave.duration, fine=self.fine
        )
        self.change(self.replacing(marks), self.index, tail=edge == "out")

    def reverse_hold(self):
        self.edit_hold(incoming=True)

    def edit_hold(self, i=None, *, incoming=False):
        if i is None:
            i = self.index
        if incoming and i + 1 == len(self.pieces):
            self.status.setText("Reverse hold needs a following selection")
            return
        self.player.engine.pause = True
        piece = self.pieces[i]
        frame = (
            f"first frame of the next row ({self.pieces[i + 1].origin.label})"
            if incoming
            else f"last frame of {piece.origin.label}"
        )
        ms, ok = QInputDialog.getInt(
            self,
            "Reverse hold" if incoming else "Silent hold",
            f"Freeze the {frame} for how many ms? (0 removes)",
            piece.hold_ms or 500,
            0,
            60000,
            50,
        )
        if ok:
            self.change(
                self.pieces[:i]
                + (replace(piece, hold_ms=ms, hold_next=incoming and ms > 0),)
                + self.pieces[i + 1 :],
                i,
                tail=True,
            )

    def split(self):
        try:
            parts = self.piece.split(self.cursor)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.change(
            self.pieces[: self.index] + parts + self.pieces[self.index + 1 :],
            self.index + 1,
        )

    def duplicate(self):
        self.change(
            self.pieces[: self.index + 1]
            + (replace(self.piece, marks=replace(self.piece.marks, approved=False)),)
            + self.pieces[self.index + 1 :],
            self.index + 1,
        )

    def remove(self):
        if len(self.pieces) > 1:
            remaining = self.pieces[: self.index] + self.pieces[self.index + 1 :]
            # Deleting the last row also removes a hold that depended on it.
            if remaining[-1].hold_next:
                remaining = remaining[:-1] + (
                    replace(remaining[-1], hold_next=False, hold_ms=0),
                )
            self.change(
                remaining,
                min(self.index, len(self.pieces) - 2),
            )

    def back(self):
        if self.undo:
            self.restore(self.undo, self.redo)

    def forward(self):
        if self.redo:
            self.restore(self.redo, self.undo)

    def restore(self, stack, opposite):
        before = self.pieces, self.index
        self.change(*stack[-1], remember=False)
        if self.pieces != before[0]:
            opposite.append(before)
            stack.pop()

    def reset(self):
        self.change(self.base, self.spans.index(self.piece.origin))

    def detail(self):
        self.player.engine.pause = True
        span = self.piece.origin
        directory = self.directory(span.number)
        if not (directory / "camera.mov").is_file():
            self.status.setText("No camera recording for this take.")
            return
        popup = FullTake(self, directory, span, span.start, scratch=self.piece.marks)
        popup.target = self.cursor / 1000
        popup.fine = self.fine
        popup.refresh()

        def apply():
            if self.fine != popup.fine:
                self.precision()
            self.change(
                self.replacing(popup.draft),
                self.index,
                tail=popup.draft.in_ms == self.piece.marks.in_ms,
            )

        popup.accepted.connect(apply)
        popup.open()

    def copy_location(self):
        text = (
            f"{self.path.name} · {self.index + 1:02} {self.piece.origin.label}"
            f" @ {self.cursor / 1000:.3f}s"
        )
        QApplication.clipboard().setText(text)
        self.status.setText(f"Copied {text}")
        if self.history:
            self.history.record(
                self.piece.origin,
                "copy_reference",
                None,
                view="playground",
                row=self.index + 1,
                position_ms=self.cursor,
            )

    def copy_changes(self, marks=None):
        pieces = self.replacing(marks) if marks else self.pieces
        QApplication.clipboard().setText(handoff(self.path.name, self.spans, pieces))
        self.status.setText(
            "Copied changes · original edit times and ordered source selections"
        )

    def move_cursor(self, mode, direction):
        start = self.cursor
        try:
            target = destination(self.wave, start, mode, direction)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.select(self.index, target)
        self.status.setText(f"{mode.title()} · {stamp(target)}")
        if self.history:
            warning = self.history.record(
                self.piece.origin,
                "take_move",
                None,
                view="playground",
                row=self.index + 1,
                position_ms=start,
                target_ms=target,
                mode=mode,
                direction=direction,
            )
            if warning:
                self.status.setText(warning)

    def keyPressEvent(self, event):
        if movement := arrow(event):
            self.move_cursor(*movement)
            return
        if event.modifiers() == Qt.KeyboardModifier.ShiftModifier:
            actions = {
                ord("W"): self.reverse_hold,
                ord("Z"): self.forward,
                ord("X"): self.filters["Trash"][0].click,
            }
            if event.key() in actions:
                if not event.isAutoRepeat():
                    actions[event.key()]()
                return
        if handle_speed_key(
            event,
            lambda d: self.player.change_speed(d) if d else self.player.reset_speed(),
        ):
            self.refresh_clock()
            return
        if not (event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier):
            key = event.key()
            if self.wave.handle_zoom_key(key):
                return
            if key == Qt.Key.Key_M:
                self.wave.cycle_zoom()
                return
            nudges = {
                ord("A"): ("in", -1),
                ord("D"): ("in", 1),
                ord("J"): ("out", -1),
                ord("L"): ("out", 1),
            }
            if key in nudges:
                self.nudge(*nudges[key])
                return
            if key in self.actions:
                if not event.isAutoRepeat():
                    self.actions[key]()
                return
        super().keyPressEvent(event)

    def shutdown(self):
        self.closed = True
        self.timer.stop()
        if self.source_player:
            self.source_player.close_player()
        self.player.close_player()
        self.holds.cleanup()

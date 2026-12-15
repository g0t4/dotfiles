"""Temporary dialogue selections on expanded source waveforms."""

from bisect import bisect_right
from dataclasses import replace

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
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
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.path = parent.path
        self.commands = parent.commands
        self.history = getattr(parent, "reviews", None)
        self.wave_jobs = parent.wave_jobs
        self.spans = tuple(parent.wave.takes)
        self.base = tuple(Piece.from_span(s) for s in self.spans)
        self.pieces = self.base
        self.undo = []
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
        info.addWidget(QLabel("PLAYGROUND   ·   Temporary   ·   Esc discards"))
        for group, key in [("Notes", "N"), ("Omitted", "H"), ("Trash", "T")]:
            button = QPushButton()
            button.setCheckable(True)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setAutoDefault(False)
            button.clicked.connect(self.draw_rows)
            info.addWidget(button)
            self.filters[group] = button, key
        info.addWidget(self.dual)
        info.addStretch()
        self.clock = QLabel()
        info.addWidget(self.clock)
        layout.addLayout(info)
        self.actions = {ord(k): b.click for b, k in self.filters.values()}
        self.actions[ord("G")] = self.dual.click
        for controls in [
            [
                ("Play / pause", "Space", self.toggle),
                ("Prev", "[", lambda: self.jump(-1)),
                ("Next", "]", lambda: self.jump(1)),
                ("Hear In", "P", lambda: self.audition(False)),
                ("Hear Out", "U", lambda: self.audition(True)),
                ("Full take", "F", self.detail),
                ("Good Job", "V", self.approve),
                ("Copy changes", "Y", self.copy_changes),
            ],
            [
                ("Set In", "I", lambda: self.mark("in")),
                ("Set Out", "O", lambda: self.mark("out")),
                ("Step 1 frame", "K", self.precision),
                ("Split", "S", self.split),
                ("Duplicate", "B", self.duplicate),
                ("Remove", "X", self.remove),
                ("Undo", "Z", self.back),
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
                self.actions[ord(key) if key != "Space" else Qt.Key.Key_Space] = action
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
        self.extras = {}
        slots = self.extra_rows()
        self.starts = []
        total = 0
        for i, p in enumerate(self.pieces):
            for r in slots.get(i, []):
                self.add_extra(column, r)
            self.starts.append(total)
            total += p.length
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
            wave = Waveform()
            wave.setFixedHeight(92)
            wave.seek.connect(
                lambda seconds, i=i: self.select(i, round(seconds * 1000))
            )
            row.addWidget(wave, 1)
            column.addWidget(box)
            self.rows.append((label, wave))
            self.update_row(i)
        for r in slots.get(len(self.pieces), []):
            self.add_extra(column, r)
        column.addStretch()
        self.total = total
        # A key event on the old waveform may still be in flight.
        previous = self.scroll.takeWidget()
        if previous is not None:
            previous.setParent(self.scroll)
            previous.hide()
            previous.deleteLater()
        self.scroll.setWidget(body)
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
        recording = self.catalog.get(p.origin.number)
        if recording and recording.label:
            text += f"\n{recording.label}"
        if source is None:
            text += (
                "\nSource unavailable"
                if p.origin.number in self.sources
                else "\nLoading waveform…"
            )
        if p.marks.approved:
            text = "✓ " + text
        label.setText(text)
        self.highlight(i)
        wave.used_range = p.marks.seconds
        wave.set_data(*(source or (p.marks.out_ms / 1000, [])))

    def highlight(self, i):
        label, wave = self.rows[i]
        wave.show_playhead = i == self.index
        label.setStyleSheet(
            "background:#20544f;color:#cefff5;border:1px solid #67d7bd"
            if wave.show_playhead
            else ""
        )
        wave.update()

    def reveal(self):
        if not self.closed:
            bar = self.scroll.verticalScrollBar()
            y = self.wave.parentWidget().y()
            bar.setValue(
                y - (self.scroll.viewport().height() - self.wave.height()) // 2
            )

    def activate(self, i, source_ms):
        previous = self.index
        self.index = i
        if previous != i:
            self.highlight(previous)
            self.highlight(i)
            self.reveal()
        self.cursor = source_ms
        self.wave.set_position(source_ms / 1000)
        self.clock.setText(
            f"{self.piece.origin.label}   ·   Source {stamp(source_ms)}   ·   Edit {stamp(self.position())} / {stamp(self.total)}   ·   {self.player.speed:g}×"
        )

        self.show_picture()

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
        return self.starts[self.index] + min(
            self.piece.length, max(0, self.cursor - self.piece.marks.in_ms)
        )

    def follow(self, ms):

        ms = max(0, min(self.total, ms))
        i = bisect_right(self.starts, ms) - 1
        self.activate(i, self.pieces[i].marks.in_ms + ms - self.starts[i])

    def ready(self):
        if self.closed:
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

    def change(self, pieces, index, *, remember=True, tail=False):
        if self.pieces == pieces:
            return
        try:
            edl, raw = self.media_for(pieces)
        except ValueError as error:
            self.status.setText(str(error))
            return
        if remember:
            self.undo.append((self.pieces, self.index))
        self.player.engine.pause = True
        old = self.pieces
        old_index = self.index
        self.pieces, self.index, self.raw = pieces, index, raw
        self.loaded = False
        self.play_when_ready = False
        if [p.origin for p in old] != [p.origin for p in pieces]:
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
                self.total += p.length
            self.status.setText(
                "Extended range · raw screen beyond rendered frames."
                if raw
                else "Temporary changes · Y copies the sequence"
            )
        self.player.engine.af = "lavfi=[pan=stereo|c0=c0|c1=c0]" if raw else ""
        self.target = self.starts[index] + (self.piece.length - 1 if tail else 0)
        self.follow(self.target)
        self.player.engine.play(edl)

    def approve(self):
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
            self.change(
                self.pieces[: self.index] + self.pieces[self.index + 1 :],
                min(self.index, len(self.pieces) - 2),
            )

    def back(self):
        if self.undo:
            self.change(*self.undo.pop(), remember=False)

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
        if handle_speed_key(
            event,
            lambda d: self.player.change_speed(d) if d else self.player.reset_speed(),
        ):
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

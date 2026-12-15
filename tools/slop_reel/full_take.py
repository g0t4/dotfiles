"""Peek at the screen, camera and microphone around a cut, on their capture clock."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from media import waveform
from player import Player, handle_speed_key
from take_feedback import Feedback, original
from take_navigation import HINT, arrow, destination
from timecode import format_timecode
from timeline import Waveform

# Cam Link / MixPre calibration used in the M1 camera review.
MIC_DELAY_MS = 90

# mpv exposes the video from audio_files as vid2. Keep the camera as the
# primary input so variable camera timestamps still drive frame stepping.
# Fit the entire desktop even when recording a non-16:9 display.
DUAL_PREVIEW = (
    "[vid1]scale=960:540,format=yuv420p,setsar=1,pad=1920:540:960:0[camera];"
    "[vid2]scale=960:540:force_original_aspect_ratio=decrease:force_divisible_by=2,"
    "format=yuv420p,setsar=1,pad=960:540:(ow-iw)/2:(oh-ih)/2[screen];"
    "[camera][screen]overlay=eof_action=repeat[vo]"
)


def take_directory(review, number):
    folder = f"take-{number:03d}"
    project = review.parent / review.stem.removesuffix("-takes")
    if not project.is_dir():
        project = review.parent
    return project / folder


class FullTake(QDialog):
    def __init__(
        self, parent, directory, span, position, *, scratch=None, reference_only=False
    ):
        super().__init__(parent)
        self.setObjectName("fullTake")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(f"{directory.parent.name} — {span.label} — {span.title}")
        self.resize(1080, 810)
        self.span = span
        self.reference_only = reference_only
        self.reviews = (
            parent.reviews if scratch is None and not reference_only else None
        )
        self.history = self.reviews or getattr(parent, "history", None)
        self.draft = scratch or Feedback(*original(span))
        if scratch is not None:
            self.setWindowTitle("Playground · Temporary · " + self.windowTitle())
        self.previewing = False
        self.fine = False
        self.duration = 0
        self.target = span.source_at(position)
        self.closed = False
        self.mic_delay_ms = None
        mic = directory / "nocursor.mov"
        self.player = Player(directory / "camera.mov", self)
        engine = self.player.engine
        # The first camera frame and first mic sample have distinct timestamps.
        engine.rebase_start_time = False
        if mic.is_file():
            engine.audio_files = [str(mic)]
            engine.lavfi_complex = DUAL_PREVIEW
            available = parent.screen().availableGeometry()
            width = min(1680, int(available.width() * 0.9))
            self.resize(
                width, min(width * 9 // 32 + 275, int(available.height() * 0.9))
            )
            engine.audio_delay = MIC_DELAY_MS / 1000
            engine.af = "lavfi=[pan=mono|c0=c0]"
        self.wave = Waveform()
        if not reference_only:
            self.wave.used_range = span.source, span.source_at(span.end)
        self.wave.seek.connect(self.seek)
        self.wave.zoom_changed.connect(
            lambda level: self.log_review("waveform_zoom", level=level)
        )
        self.player.loaded.connect(self.ready)
        self.status = QLabel("Opening camera…")
        self.player.failed.connect(self.status.setText)
        layout = QVBoxLayout(self)
        layout.addWidget(self.player, 1)
        row = QHBoxLayout()
        row.addWidget(self.status, 1)
        self.rate = QLabel("1×")
        self.rate.setToolTip("Playback speed · ⌘− / ⌘+ · ⌘0 to reset")
        row.addWidget(QLabel(HINT))
        row.addWidget(self.rate)
        layout.addLayout(row)
        layout.addWidget(self.wave)
        self.key_actions = {
            Qt.Key.Key_M: self.wave.cycle_zoom,
        }
        for label, key, action in [
            ("Play / pause", "Space", self.toggle),
            ("Prev frame", "Left", lambda: self.step(-1)),
            ("Next frame", "Right", lambda: self.step(1)),
            ("Return to edit", "Esc", self.reject),
        ]:
            button = QPushButton(
                f"{label} · {QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)}"
            )
            button.setAutoDefault(False)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(action)
            row.addWidget(button)
            self.key_actions[QKeySequence(key)[0].key()] = action
        if not reference_only:
            self.add_trim_controls(layout, span)
        QShortcut(QKeySequence.StandardKey.Close, self).activated.connect(self.reject)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(40)
        self.finished.connect(self.shutdown)
        cached = getattr(parent, "sources", {}).get(span.number)
        if cached:
            self.wave_ready(cached, None)
        elif mic.is_file():
            parent.wave_jobs.submit(
                lambda: waveform(
                    mic, commands=parent.commands, mic_delay_ms=MIC_DELAY_MS
                ),
                self.wave_ready,
            )

    def add_trim_controls(self, layout, span):
        trims = QHBoxLayout()
        layout.addLayout(trims)
        self.bounds = QLabel()
        trims.addWidget(self.bounds, 1)
        transport = QHBoxLayout()
        layout.addLayout(transport)
        for label, key, action in [
            ("Set In", "I", lambda: self.mark("in")),
            ("In −", "A", lambda: self.nudge("in", -1)),
            ("In +", "D", lambda: self.nudge("in", 1)),
            ("Set Out", "O", lambda: self.mark("out")),
            ("Out −", "J", lambda: self.nudge("out", -1)),
            ("Out +", "L", lambda: self.nudge("out", 1)),
            ("Step", "K", self.toggle_precision),
            ("Preview", "P", self.preview),
            ("Last 2 s", "U", lambda: self.preview(tail=True)),
            ("Reset", "R", lambda: self.change(Feedback(*original(span)), reset=True)),
            ("Good Job", "V", lambda: self.change(self.draft.toggle())),
            ("Apply to Playground", "C", self.apply_selection),
            ("Copy", "Y", self.copy_reference),
        ]:
            button = QPushButton(f"{label} · {key}")
            button.setAutoDefault(False)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(action)
            if key in "IADOJLK":
                trims.addWidget(button)
            else:
                transport.addWidget(button)
            if key == "K":
                self.precision = button
                button.setToolTip("Toggle between one 30 fps output frame and 5 ms")
            self.key_actions[ord(key)] = action
            if key == "V":
                self.approval = button
                button.setCheckable(True)
        self.refresh()

    def tick(self):
        self.wave.set_position(self.player.position)
        if (
            self.previewing
            and self.player.engine.pause
            and self.player.engine.eof_reached
        ):
            self.log_review("preview_end_observed")
            self.unbound()

    def set_speed(self, direction):
        speed = (
            self.player.change_speed(direction)
            if direction
            else self.player.reset_speed()
        )
        self.rate.setText(f"{speed:g}×")
        self.log_review("speed")

    def move_cursor(self, mode, direction):
        if not self.duration:
            return
        current = round(self.player.position * 1000)
        try:
            target = destination(self.wave, current, mode, direction)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.unbound()
        self.player.engine.pause = True
        self.player.seek(min(target / 1000, max(0, self.duration - 0.001)))
        self.status.setText(f"{mode.title()} · {format_timecode(target / 1000)}")
        if self.history:
            warning = self.history.record(
                self.span,
                "take_move",
                None,
                view="full_take",
                position_ms=current,
                target_ms=target,
                mode=mode,
                direction=direction,
            )
            if warning:
                self.status.setText(warning)

    def keyPressEvent(self, event):
        if (movement := arrow(event)) and movement[0] != "frame":
            self.move_cursor(*movement)
            return
        if handle_speed_key(event, self.set_speed):
            return
        if not (
            event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        ) and self.wave.handle_zoom_key(event.key()):
            return
        action = self.key_actions.get(event.key())
        if action and not (event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier):
            if not event.isAutoRepeat() or event.key() not in (
                Qt.Key.Key_V,
                Qt.Key.Key_P,
                Qt.Key.Key_O,
                Qt.Key.Key_I,
                Qt.Key.Key_U,
                Qt.Key.Key_K,
                Qt.Key.Key_C,
            ):
                action()
            return
        super().keyPressEvent(event)

    def ready(self):
        if self.closed:
            return
        engine = self.player.engine
        self.duration = duration = engine.duration or 0
        self.wave.set_data(duration, self.wave.peaks)
        self.player.seek(min(self.target, max(0, duration - 0.001)))
        has_mic = any(
            t["type"] == "audio" and t["selected"] and t["external"]
            for t in engine.track_list
        )
        self.mic_delay_ms = MIC_DELAY_MS if has_mic else None
        audio = f"Mic +{MIC_DELAY_MS} ms" if has_mic else "No external mic"
        self.status.setText(audio)
        if self.reference_only:
            engine.pause = False
            self.status.setText(
                f"{self.span.label} · {self.span.title} · Outside comp · {audio}"
            )
            return
        try:
            if self.reviews:
                self.draft = self.reviews.get(self.span)
            self.log_review(
                "open",
                target_ms=round(self.target * 1000),
                mic_delay_ms=self.mic_delay_ms,
            )
            self.refresh()
        except (OSError, ValueError) as error:
            self.duration = 0
            self.status.setText(f"Review unavailable: {error}")

    def refresh(self):
        self.precision.setText("Step 5 ms · K" if self.fine else "Step 1 frame · K")
        self.wave.used_range = self.draft.seconds
        self.wave.background = None
        self.wave.update()
        a, b = original(self.span)
        self.bounds.setText(
            f"In {format_timecode(self.draft.seconds[0])} ({self.draft.in_ms - a:+d} ms)   "
            f"Out {format_timecode(self.draft.seconds[1])} ({self.draft.out_ms - b:+d} ms)"
        )
        self.approval.setChecked(self.draft.approved)
        self.approval.setText(
            "✓ Good Job · V" if self.draft.approved else "Good Job · V"
        )

    def context(self):
        return {
            "view": "full_take",
            "position_ms": round(self.player.position * 1000),
            "speed": self.player.speed,
            "paused": self.player.engine.pause,
        }

    def log_review(self, event, **fields):
        if self.reviews and self.duration and not self.closed:
            warning = self.reviews.record(
                self.span, event, self.draft, **self.context(), **fields
            )
            if warning:
                self.status.setText(warning)

    def change(self, item, *, reset=False, **details):
        self.approval.setChecked(self.draft.approved)
        if not self.duration or item == self.draft:
            return
        try:
            warning = None
            if self.reviews:
                warning = self.reviews.save(
                    self.span, item, reset=reset, **self.context(), **details
                )
        except (OSError, ValueError) as error:
            self.status.setText(f"Could not save: {error}")
            return
        if item.seconds != self.draft.seconds and self.previewing:
            self.player.engine.pause = True
            self.unbound()
        self.draft = item
        self.refresh()
        if not self.reviews:
            self.status.setText("Temporary · C to apply · Esc to cancel")
            return
        if warning:
            self.status.setText(f"Saved · {warning}")
            return
        self.status.setText(
            "Good Job ✓ saved"
            if item.approved
            else "Draft saved"
            if item != Feedback(*original(self.span))
            else "Original cut"
        )

    def toggle_precision(self):
        self.fine = not self.fine
        self.refresh()
        self.log_review("trim_precision", fine=self.fine)

    def mark(self, edge):
        if not self.duration:
            return
        self.player.engine.pause = True
        self.unbound()
        position = self.player.position
        try:
            item = self.draft.at_playhead(edge, position, self.duration)
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.change(item, method="playhead", edge=edge)

    def nudge(self, edge, direction):
        if self.duration:
            self.player.engine.pause = True
            item = self.draft.step(edge, direction, self.duration, fine=self.fine)
            self.change(item, method="fine" if self.fine else "frame", edge=edge)
            self.unbound()
            self.player.seek(self.draft.boundary(edge) / 1000)

    def unbound(self):
        if self.previewing:
            self.player.engine.end = "none"
            self.previewing = False

    def seek(self, seconds):
        self.log_review("seek", target_ms=round(seconds * 1000))
        self.unbound()
        self.player.seek(seconds)

    def step(self, direction):
        self.log_review("frame_step", direction=direction)
        self.unbound()
        self.player.step(direction)

    def preview(self, *, tail=False):
        if not self.duration:
            return
        start, end = self.draft.seconds
        engine = self.player.engine
        engine.pause = True
        engine.end = end
        self.previewing = True
        begin = max(start, end - 2) if tail else start
        self.player.seek(begin)
        engine.pause = False
        self.log_review(
            "preview_requested",
            mode="tail" if tail else "full",
            start_ms=round(begin * 1000),
        )

    def wave_ready(self, result, error):
        if self.closed:
            return
        if error:
            self.status.setText(f"Waveform unavailable: {error}")
        else:
            self.wave.set_data(self.player.engine.duration or result[0], result[1])

    def toggle(self):
        self.unbound()
        self.player.engine.pause = not self.player.engine.pause
        self.log_review("pause" if self.player.engine.pause else "play")

    def reference_at(self, position):
        start, end = self.span.source, self.span.source_at(self.span.end)
        text = f"{self.span.label} @ {format_timecode(position)}"
        if start <= position < end:
            text += f" · Edit {format_timecode(self.span.start + position - start)}"
        return text

    def apply_selection(self):
        if self.duration:
            self.player.engine.pause = True
            self.accept()

    def copy_reference(self):
        if not self.reviews:
            self.parent().copy_changes(self.draft)
            self.status.setText("Copied sequence including this selection")
            return
        try:
            text = self.reviews.copy_text(
                self.span, self.reference_at(self.player.position)
            )
        except (OSError, ValueError) as error:
            self.status.setText(f"Review unavailable: {error}")
            return
        QApplication.clipboard().setText(text)
        self.status.setText(
            f"Copied {self.span.label} feedback"
            if self.draft != Feedback(*original(self.span))
            else f"Copied {text}"
        )

        self.log_review("copy_reference")

    def shutdown(self):
        self.log_review("close")
        self.closed = True
        self.timer.stop()
        self.player.close_player()

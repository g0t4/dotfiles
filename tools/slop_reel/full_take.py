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
    def __init__(self, parent, directory, span, position):
        super().__init__(parent)
        self.setObjectName("fullTake")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(f"{directory.parent.name} — {span.label} — {span.title}")
        self.resize(1080, 810)
        self.span = span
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
        self.wave.used_range = span.source, span.source_at(span.end)
        self.wave.seek.connect(self.player.seek)
        self.player.loaded.connect(self.ready)
        self.status = QLabel("Opening camera…")
        self.player.failed.connect(self.status.setText)
        layout = QVBoxLayout(self)
        layout.addWidget(self.player, 1)
        row = QHBoxLayout()
        row.addWidget(self.status, 1)
        self.rate = QLabel("1×")
        self.rate.setToolTip("Playback speed · ⌘− / ⌘+ · ⌘0 to reset")
        row.addWidget(self.rate)
        layout.addLayout(row)
        layout.addWidget(self.wave)
        self.key_actions = {
            Qt.Key.Key_M: self.wave.cycle_zoom,
            Qt.Key.Key_Y: self.copy_reference,
        }
        for label, key, action in [
            ("Play / pause", "Space", self.toggle),
            ("Prev frame", "Left", lambda: self.player.step(-1)),
            ("Next frame", "Right", lambda: self.player.step(1)),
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
        QShortcut(QKeySequence.StandardKey.Close, self).activated.connect(self.reject)
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.wave.set_position(self.player.position))
        self.timer.start(40)
        self.finished.connect(self.shutdown)
        if mic.is_file():
            parent.wave_jobs.submit(
                lambda: waveform(
                    mic, commands=parent.commands, mic_delay_ms=MIC_DELAY_MS
                ),
                self.wave_ready,
            )

    def set_speed(self, direction):
        speed = (
            self.player.change_speed(direction)
            if direction
            else self.player.reset_speed()
        )
        self.rate.setText(f"{speed:g}×")

    def keyPressEvent(self, event):
        if handle_speed_key(event, self.set_speed):
            return
        action = self.key_actions.get(event.key())
        if action and not (event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier):
            action()
            return
        super().keyPressEvent(event)

    def ready(self):
        if self.closed:
            return
        engine = self.player.engine
        duration = engine.duration or 0
        self.wave.set_data(duration, self.wave.peaks)
        self.player.seek(min(self.target, max(0, duration - 0.001)))
        has_mic = any(
            t["type"] == "audio" and t["selected"] and t["external"]
            for t in engine.track_list
        )
        self.mic_delay_ms = MIC_DELAY_MS if has_mic else None
        audio = f"Mic +{MIC_DELAY_MS} ms" if has_mic else "No external mic"
        start, end = self.wave.used_range
        self.status.setText(
            f"{audio}   ·   In edit {format_timecode(start)}–{format_timecode(end)}"
        )

    def wave_ready(self, result, error):
        if self.closed:
            return
        if error:
            self.status.setText(f"Waveform unavailable: {error}")
        else:
            self.wave.set_data(self.player.engine.duration or result[0], result[1])

    def toggle(self):
        self.player.engine.pause = not self.player.engine.pause

    def reference_at(self, position):
        start, end = self.wave.used_range
        text = f"{self.span.label} @ {format_timecode(position)}"
        if start <= position < end:
            text += f" · Edit {format_timecode(self.span.start + position - start)}"
        return text

    def copy_reference(self):
        text = self.reference_at(self.player.position)
        QApplication.clipboard().setText(text)
        self.status.setText(f"Copied {text}")

    def shutdown(self):
        self.closed = True
        self.timer.stop()
        self.player.close_player()

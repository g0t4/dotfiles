"""Slop Reel: player, source-frame inspection and explicit multimodal chat."""

import argparse
import os
import sys
import time
from bisect import bisect_left
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import (
    QImage,
    QKeySequence,
    QShortcut,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from audio_labels import LabelWaveform
from breath_detection import detect_breaths
from changes import next_change, page_changes, scan, sequence
from chat import Chat, request_content
from chat_theme import append_markdown, apply_chat_theme, trace_link
from codex_tap import CodexTap, pin_thread
from commands import Commands, apply_bundle_tool_path
from diagnostics import scan as scan_diagnostics
from full_take import FullTake, take_directory
from inspection import FrameStrip
from loudness import measure_levels
from media import Media, waveform
from player import Player, handle_speed_key
from playground import Playground
from shortcut_help import ShortcutHelp
from take_feedback import Reviews
from take_review import cached_review
from take_review import review as review_take
from timecode import copy_timecode_actions, format_timecode
from video_tools import ReviewIndex, VideoTools
from voice import Dictation
from word_alignment import align_words


class Jobs(QObject):
    done = Signal(object, object, object)

    def __init__(self, parent):
        super().__init__(parent)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.done.connect(self.deliver)

    def submit(self, function, callback):
        future = self.pool.submit(function)

        def finished(future):
            try:
                result, error = future.result(), None
            except Exception as exc:
                result, error = None, exc
            self.done.emit(callback, result, error)

        future.add_done_callback(finished)

    def deliver(self, callback, result, error):
        callback(result, error)


class FrameZoom(FrameStrip):
    """The familiar seven-neighbor strip, now with adjacent frame diffs."""


class Window(QMainWindow):
    tool_status = Signal(str)
    change_progress = Signal(int, int)
    review_closed = Signal(object)
    playlist_navigation = Signal(object, int)

    def __init__(self, path, trace_dir=None, playlist=None, playlist_index=0):
        super().__init__()
        self.path = path
        self.reviews = Reviews(path)
        self.playlist = tuple(playlist or (path,))
        self.playlist_index = playlist_index
        self.setWindowTitle(f"Slop Reel — {path.name}")
        self.resize(1400, 850)
        self.closed = False
        self.shortcut_help = None
        self.commands = Commands()
        self.media = None
        self.changes = None
        self.change_error = None
        self.change_dialog = None
        self.change_target = None
        self.pending_review = None
        self.review_busy = False
        self.busy = False
        self.chat = Chat(trace_dir)
        self.review_index = ReviewIndex()
        self.chat.video = VideoTools(
            path, Commands(), self.chat.cancelled, self.tool_status.emit, index=self.review_index
        )
        self.chat.notify = self.tool_status.emit
        self.tool_status.connect(self.show_tool_status)
        self.media_jobs, self.chat_jobs, self.wave_jobs = (
            Jobs(self),
            Jobs(self),
            Jobs(self),
        )
        self.player = Player(path)
        # Allow half-height audio review without squeezing out the controls.
        self.player.setMinimumHeight(180)
        self.player.navigation.connect(self.clear_change_target)
        self.player.navigation.connect(lambda action, fields: self.log_review(action, **fields))
        self.last_span = None
        self.player.failed.connect(lambda error: self.notice("Playback error", error))
        self.change_jobs = Jobs(self)
        self.diagnostic_jobs = Jobs(self)
        self.take_review_jobs = Jobs(self)
        self.change_progress.connect(self.change_scanning)
        self.wave = LabelWaveform(path, self.player)
        self.word_jobs = Jobs(self)
        self.words_loading = False
        self.words_loaded = False
        self.level_jobs = Jobs(self)
        self.levels_loading = False
        self.breath_jobs = Jobs(self)
        self.breaths_loading = False
        self.breaths_loaded = False
        self.video_duration = None
        self.wave.seek.connect(self.player.seek)
        self.wave.zoom_changed.connect(lambda level: self.log_review("waveform_zoom", level=level))
        self.player.loaded.connect(self.load_chapters)
        left = QWidget()
        layout = QVBoxLayout(left)
        self.take_banner = QLabel("AI take review · transcribing…")
        self.take_banner.setWordWrap(True)
        self.take_banner.setStyleSheet(
            "padding:8px; background:#2a3644; color:#c8d2dc; font-weight:600"
        )
        layout.addWidget(self.take_banner)
        layout.addWidget(self.player, 1)
        controls = QHBoxLayout()
        for label, callback in [
            ("Play / Pause", self.toggle),
            ("◀ Frame", lambda: self.player.step(-1)),
            ("Frame ▶", lambda: self.player.step(1)),
            ("Frame zoom", self.zoom),
        ]:
            button = QPushButton(label)
            button.clicked.connect(callback)
            controls.addWidget(button)
        self.words_button = QPushButton("Words · T")
        self.words_button.setCheckable(True)
        self.words_button.setToolTip("Show WhisperX word timings on the waveform (T)")
        self.words_button.toggled.connect(self.toggle_words)
        controls.addWidget(self.words_button)
        self.breaths_button = QPushButton("Breaths · B")
        self.breaths_button.setCheckable(True)
        self.breaths_button.setToolTip("Show Respiro-en breath predictions (B)")
        self.breaths_button.toggled.connect(self.toggle_breaths)
        controls.addWidget(self.breaths_button)
        self.log_scale_button = QPushButton("Log scale · L")
        self.log_scale_button.setCheckable(True)
        self.log_scale_button.setToolTip("Toggle logarithmic waveform amplitude (L)")
        self.log_scale_button.toggled.connect(self.wave.set_log_scale)
        self.levels_button = QPushButton("Levels · A")
        self.levels_button.setCheckable(True)
        self.levels_button.setToolTip("Compare mono loudness with approved narration (A) · Shift+A jumps to the next flagged passage")
        self.levels_button.toggled.connect(self.toggle_levels)
        self.log_scale_button.toggled.connect(
            lambda enabled: self.levels_button.setChecked(False) if enabled else None
        )
        for name, button in (
            ("levels", self.levels_button),
            ("words", self.words_button),
            ("breaths", self.breaths_button),
            ("log_scale", self.log_scale_button),
        ):
            button.clicked.connect(lambda checked, name=name: self.log_review(name, enabled=checked))
        controls.addWidget(self.log_scale_button)
        controls.addWidget(self.levels_button)
        help_button = QPushButton("?")
        help_button.setFixedWidth(32)
        help_button.setToolTip("Keyboard shortcuts (?)")
        help_button.setAccessibleName("Keyboard shortcuts")
        help_button.clicked.connect(self.show_shortcuts)
        controls.addWidget(help_button)
        layout.addLayout(controls)
        playlist_controls = QHBoxLayout()
        self.previous_video_button = QPushButton("◀ Video")
        self.previous_video_button.clicked.connect(lambda: self.navigate_playlist(-1))
        self.next_video_button = QPushButton("Video ▶")
        self.next_video_button.clicked.connect(lambda: self.navigate_playlist(1))
        self.playlist_label = QLabel()
        for widget in (
            self.previous_video_button,
            self.playlist_label,
            self.next_video_button,
        ):
            playlist_controls.addWidget(widget)
        self.full_take_button = QPushButton("Full take · F")
        self.full_take_button.setToolTip("Open screen and camera at the playhead (F)")
        self.full_take_button.clicked.connect(self.open_full_take)
        self.full_take_button.hide()
        playlist_controls.addWidget(self.full_take_button)
        self.playground_button = QPushButton("Playground · C")
        self.playground_button.clicked.connect(lambda: self.open_playground())
        self.playground_button.hide()
        playlist_controls.addWidget(self.playground_button)
        self.pending_button = QPushButton()
        self.pending_button.hide()
        self.pending_button.clicked.connect(self.next_pending)
        playlist_controls.addWidget(self.pending_button)
        layout.addLayout(playlist_controls)
        self.update_playlist_controls()
        review = QHBoxLayout()
        for label, callback in [
            ("Previous change ↓", lambda: self.jump_change(-1)),
            ("Next change ↑", lambda: self.jump_change(1)),
            ("Change sequence", self.show_changes),
        ]:
            button = QPushButton(label)
            button.clicked.connect(callback)
            review.addWidget(button)
        self.height_button = QPushButton()
        self.height_button.setToolTip("Cycle waveform height (W) · compact, one third, half")
        self.height_button.clicked.connect(self.cycle_wave_height)
        review.addWidget(self.height_button)
        review.addWidget(self.wave.humps)
        self.tap_jobs = Jobs(self)
        self.codex_tap = CodexTap(self.wave, self.tap_jobs)
        review.addWidget(self.codex_tap)
        layout.addLayout(review)
        self.change_status = QLabel("Waiting for frame index…")
        layout.addWidget(self.change_status)
        QApplication.instance().installEventFilter(self)
        right = QWidget()
        chat_layout = QVBoxLayout(right)
        self.transcript = QTextBrowser()
        self.transcript.setOpenExternalLinks(True)
        self.input = QPlainTextEdit()
        self.input.setMaximumHeight(110)
        self.input.setPlaceholderText(
            "Chat, /frame question, or /frames question\nCtrl+Return to send"
        )
        self.status = QLabel()
        self.timecode_actions = copy_timecode_actions(
            self, lambda: self.player.position, self.status.setText
        )
        for action in self.timecode_actions:
            action.triggered.connect(
                lambda checked, action=action: self.log_review("copy_timecode", action=action.text())
            )
        self.status.setOpenExternalLinks(False)
        self.status.linkActivated.connect(self.copy_trace_path)
        trace_link(self.status, self.chat.session.path)
        apply_chat_theme(self.transcript, self.input, self.status, right)
        right.setAutoFillBackground(True)
        self.send_button = QPushButton("Send")
        self.send_button.clicked.connect(self.send)
        self.cancel_button = QPushButton("Cancel request")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel)
        self.diagnostics_label = QLabel("Diagnostics · waiting for video scan…")
        self.diagnostics_panel = QWidget()
        self.diagnostics_layout = QVBoxLayout(self.diagnostics_panel)
        self.diagnostics_layout.setContentsMargins(0, 0, 0, 0)
        chat_layout.addWidget(self.diagnostics_label)
        chat_layout.addWidget(self.diagnostics_panel)
        chat_layout.addWidget(self.transcript, 1)
        chat_layout.addWidget(self.status)
        chat_layout.addWidget(self.input)
        row = QHBoxLayout()
        self.dictation = Dictation(self)
        self.dictation_cursor = None
        self.dictation.transcript.connect(self.insert_dictation)
        self.dictation.status.connect(self.status.setText)
        self.dictation.active_changed.connect(self.dictation_active)
        self.talk_button = QPushButton("Hold to talk · F6")
        self.talk_button.setToolTip(
            "Private Whisper dictation via voiced; release to insert, then send."
        )
        self.talk_button.pressed.connect(self.start_dictation)
        self.talk_button.released.connect(self.dictation.release)
        row.addWidget(self.talk_button)
        row.addWidget(self.send_button)
        row.addWidget(self.cancel_button)
        chat_layout.addLayout(row)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([900, 500])
        workspace = QWidget()
        workspace.setLayout(self.wave.review_layout(split))
        self.wave.notice.connect(self.status.setText)
        self.wave.reload_labels()
        self.setCentralWidget(workspace)
        self.set_wave_height(0)
        for key, callback in [("F9", self.close), ("Ctrl+Return", self.send)]:
            if key == "F9" and hasattr(QApplication.instance(), "close_reviews"):
                continue  # The desktop application owns one global quit action.
            shortcut = QShortcut(QKeySequence(key), self)
            if key == "F9":
                shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
            shortcut.activated.connect(callback)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(40)
        self.media_jobs.submit(lambda: Media(path, self.commands), self.media_ready)
        self.wave_jobs.submit(
            lambda: waveform(path, commands=self.commands), self.wave_ready
        )

    def show_shortcuts(self):
        if self.shortcut_help is None:
            self.shortcut_help = ShortcutHelp(self)
            self.shortcut_help.setWindowModality(Qt.WindowModality.WindowModal)
        self.shortcut_help.show()
        self.shortcut_help.raise_()
        self.shortcut_help.activateWindow()

    def jump_one_second(self, direction):
        if not self.media:
            self.status.setText("Wait for the source frame index to finish loading.")
            return
        times = self.media.times
        target = max(times[0], min(times[-1], self.player.position + direction))
        index = bisect_left(times, target)
        candidates = range(max(0, index - 1), min(len(times), index + 1))
        frame = min(candidates, key=lambda i: abs(times[i] - target))
        self.player.engine.pause = True
        self.player.seek(times[frame])

    def jump_timeline_edge(self, end=False):
        if end and not self.media:
            self.status.setText("Wait for the source frame index to finish loading.")
            return
        self.player.engine.pause = True
        self.player.seek(self.media.times[-1] if end else 0)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.FocusIn, QEvent.Type.WindowDeactivate):
            self._g_prefix = None

        if (
            isinstance(watched, QWidget)
            and (
                isinstance(watched.window(), QInputDialog)
                or watched.window().objectName() in ("shortcutHelp", "fullTake", "playground")
            )
        ):
            return super().eventFilter(watched, event)
        if (
            not self.closed
            and isinstance(watched, QWidget)
            and (watched is self or self.isAncestorOf(watched))
        ):
            if (
                event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease)
                and event.key() == Qt.Key.Key_F6
            ):
                if not event.isAutoRepeat():
                    if event.type() == QEvent.Type.KeyPress:
                        self.start_dictation()
                    else:
                        self.dictation.release()
                return True
            if watched is self and event.type() == QEvent.Type.WindowDeactivate:
                self.dictation.release()
        if (
            event.type() == QEvent.Type.KeyPress
            and isinstance(getattr(self, "wave", None), LabelWaveform)
            and (watched is self.wave.note or self.wave.note.hasFocus())
        ):
            if event.key() == Qt.Key.Key_Escape:
                self.wave.setFocus()
                return True
            return super().eventFilter(watched, event)
        # Capture player keys before focused buttons/scroll views consume them;
        # leave all editor keys alone, including ordinary Up/Down text navigation.
        if (
            not self.closed
            and event.type() == QEvent.Type.KeyPress
            and isinstance(watched, QWidget)
            and (
                watched is self
                or self.isAncestorOf(watched)
                or watched.window().parentWidget() is self
            )
            and not self.input.hasFocus()
            and watched is not self.input
            and not self.input.isAncestorOf(watched)
        ):
            key = event.key()
            # Cocoa marks arrow/navigation keys as keypad keys, including the main arrows.
            modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
            prefix = getattr(self, "_g_prefix", None)
            self._g_prefix = None
            if isinstance(self.wave, LabelWaveform) and self.wave.handle_label_key(event):
                return True
            if key in (Qt.Key.Key_Home, Qt.Key.Key_End) and not modifiers:
                self.jump_timeline_edge(end=key == Qt.Key.Key_End)
                return True
            if key == Qt.Key.Key_G and modifiers in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier):
                if not event.isAutoRepeat():
                    if modifiers & Qt.KeyboardModifier.ShiftModifier or event.text() == "G":
                        self.jump_timeline_edge(end=True)
                    elif prefix is not None and time.monotonic() - prefix < 0.8:
                        self.jump_timeline_edge()
                    else:
                        self._g_prefix = time.monotonic()
                return True
            if handle_speed_key(event, self.set_speed):
                return True
            if modifiers & Qt.KeyboardModifier.ControlModifier and key in (
                Qt.Key.Key_Left,
                Qt.Key.Key_Right,
            ):
                self.navigate_playlist(-1 if key == Qt.Key.Key_Left else 1)
            elif modifiers & Qt.KeyboardModifier.AltModifier and key in (
                Qt.Key.Key_Left,
                Qt.Key.Key_Right,
            ):
                self.wave.scroll_playhead(-1 if key == Qt.Key.Key_Left else 1)
            elif modifiers == Qt.KeyboardModifier.ShiftModifier and key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                self.jump_one_second(-1 if key == Qt.Key.Key_Left else 1)
            elif not modifiers and key in (Qt.Key.Key_BracketLeft, Qt.Key.Key_BracketRight):
                self.wave.jump_cut(-1 if key == Qt.Key.Key_BracketLeft else 1)
            elif key == Qt.Key.Key_H and modifiers in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier):
                if not event.isAutoRepeat():
                    self.wave.jump_highlight(-1 if modifiers else 1)
            elif key == Qt.Key.Key_R and not modifiers:
                if not event.isAutoRepeat():
                    self.wave.toggle_highlights()
            elif key == Qt.Key.Key_C and not modifiers:
                if not event.isAutoRepeat():
                    self.open_playground()
            elif key == Qt.Key.Key_F and not modifiers:
                if not event.isAutoRepeat():
                    self.open_full_take()
            elif key == Qt.Key.Key_N and not modifiers and self.wave.takes:
                if not event.isAutoRepeat():
                    self.next_pending()
            elif key == Qt.Key.Key_V and not modifiers:
                if not event.isAutoRepeat():
                    self.approve_take()
            elif key == Qt.Key.Key_Y and not modifiers:
                self.copy_take_reference()
            elif key == Qt.Key.Key_T and not modifiers:
                if not event.isAutoRepeat():
                    self.words_button.click()
            elif key == Qt.Key.Key_B and not modifiers:
                if not event.isAutoRepeat():
                    self.breaths_button.click()
            elif key == Qt.Key.Key_A and modifiers == Qt.KeyboardModifier.ShiftModifier:
                if not event.isAutoRepeat():
                    self.levels_button.setChecked(True)
                    if self.wave.levels:
                        if not self.wave.jump_level_flag():
                            self.status.setText("No sustained level outliers in this clip.")
                    else:
                        self.jump_after_levels = True
            elif key == Qt.Key.Key_A and not modifiers:
                if not event.isAutoRepeat():
                    self.levels_button.click()
            elif key == Qt.Key.Key_L and modifiers in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier):
                if not event.isAutoRepeat():
                    self.log_scale_button.click()
            elif not modifiers and key in (Qt.Key.Key_Minus, Qt.Key.Key_Equal, Qt.Key.Key_0):
                self.wave.handle_zoom_key(key)
            elif key == Qt.Key.Key_W and not modifiers:
                if not event.isAutoRepeat():
                    self.height_button.click()
            elif key == Qt.Key.Key_M and not modifiers:
                if not event.isAutoRepeat():
                    self.wave.cycle_zoom()
            elif key == Qt.Key.Key_Question or event.text() == "?":
                self.show_shortcuts()
            elif key == Qt.Key.Key_Up:
                self.jump_change(1)
            elif key == Qt.Key.Key_Down:
                self.jump_change(-1)
            elif key == Qt.Key.Key_Space:
                self.toggle()
            elif key == Qt.Key.Key_Right:
                self.player.step(1)
            elif key == Qt.Key.Key_Left:
                self.player.step(-1)
            elif key == Qt.Key.Key_Z:
                if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    self.show_changes()
                else:
                    self.zoom()
            else:
                return super().eventFilter(watched, event)
            return True
        return super().eventFilter(watched, event)

    def change_scanning(self, count, total):
        if not self.closed:
            self.change_status.setText(f"Scanning frame changes: {count}/{total}…")

    def set_speed(self, direction):
        speed = self.player.reset_speed() if direction == 0 else self.player.change_speed(direction)
        self.status.setText(f"Playback speed: {speed:g}×")
        self.log_review("speed")

    def update_playlist_controls(self):
        count = len(self.playlist)
        self.previous_video_button.setEnabled(self.playlist_index > 0)
        self.next_video_button.setEnabled(self.playlist_index + 1 < count)
        duration = (
            f" · {self.video_duration:.3f}s"
            if self.video_duration is not None
            else " · loading duration…"
        )
        self.playlist_label.setText(
            f"Video {self.playlist_index + 1} of {count}{duration}"
        )
        if self.playlist_index > 0:
            previous = cached_review(self.playlist[self.playlist_index - 1])
            if previous and previous.status == "scrap":
                self.previous_video_button.setText("◀ Video · SCRAP")
        if self.playlist_index + 1 < count:
            following = cached_review(self.playlist[self.playlist_index + 1])
            if following and following.status == "scrap":
                self.next_video_button.setText("Video · SCRAP ▶")

    def navigate_playlist(self, direction):
        target = self.playlist_index + direction
        if 0 <= target < len(self.playlist):
            self.log_review("playlist", direction=direction)
            self.playlist_navigation.emit(self, target)

    def diagnostics_ready(self, diagnostics, error):
        if self.closed:
            return
        if error:
            self.diagnostics_label.setText(f"Diagnostics unavailable: {error}")
            return
        self.diagnostics_label.setText(
            f"Diagnostics · {len(diagnostics)} warning{'s' if len(diagnostics) != 1 else ''}"
            if diagnostics
            else "Diagnostics · no concerns detected"
        )
        self.wave.set_diagnostics(diagnostics)
        for diagnostic in diagnostics:
            button = QPushButton(
                f"{diagnostic.severity.upper()} · frame "
                f"{diagnostic.absolute_frame_number} · {diagnostic.message}"
            )
            button.clicked.connect(
                lambda checked=False, frame=diagnostic.absolute_frame_number: self.jump_diagnostic(frame)
            )
            self.diagnostics_layout.addWidget(button)

    def jump_diagnostic(self, frame):
        if not self.media or not 0 <= frame < len(self.media.times):
            return
        self.player.engine.pause = True
        self.player.seek(self.media.times[frame])
        self.status.setText(f"Diagnostic frame {frame} · {self.media.times[frame]:.6f}s")

    def take_review_ready(self, assessment, error):
        if self.closed:
            return
        if error:
            self.take_banner.setText(f"AI take review unavailable · {error}")
            return
        confidence = f"{assessment.confidence:.0%} confidence"
        if assessment.status == "scrap":
            self.take_banner.setText(
                f"⚠ SCRAP TAKE · AI assessment ({confidence})\n"
                f"{assessment.reason}  “{assessment.evidence}”"
            )
            self.take_banner.setStyleSheet(
                "padding:10px; background:#7a2424; color:#fff1f1; "
                "font-size:16px; font-weight:700"
            )
        else:
            self.take_banner.setText(
                f"AI take review · {assessment.status.upper()} · {confidence} · "
                f"{assessment.reason}"
            )

    def changes_ready(self, changes, error):
        if self.closed:
            return
        if error:
            self.review_index.changes.set_exception(error)
            self.change_error = str(error)
            self.change_status.setText(f"Change scan unavailable: {error}")
        else:
            self.review_index.changes.set_result(tuple(changes))
            self.changes = changes
            self.change_status.setText(
                f"{len(changes)} changed frames · Shift+Z sequence"
            )
            self.diagnostics_label.setText("Diagnostics · scanning…")
            self.diagnostic_jobs.submit(
                lambda: scan_diagnostics(
                    self.path, self.media.times, changes, self.commands
                ),
                self.diagnostics_ready,
            )

    def ready_to_review(self):
        if self.changes is None:
            if self.change_error:
                self.change_status.setText(
                    f"Change scan unavailable: {self.change_error}"
                )
            else:
                self.change_status.setText("Change index is still scanning…")
            return False
        if not self.changes:
            self.change_status.setText("No material frame changes detected.")
            return False
        return True

    def clear_change_target(self):
        self.change_target = None

    def jump_change(self, direction):
        if not self.ready_to_review():
            return
        self.player.engine.pause = True
        index = (
            self.change_target
            if self.change_target is not None
            else self.media.index_at(self.player.position)
        )
        change = next_change(self.changes, index, direction)
        if change is None:
            self.change_status.setText(
                "No later change." if direction > 0 else "No earlier change."
            )
            return
        self.player.seek(change.seconds)
        self.change_target = change.index
        self.change_status.setText(
            f"Change #{change.index} · {change.seconds:.6f}s · {change.fraction:.2%} pixels"
        )
        if self.change_dialog and self.change_dialog.isVisible():
            self.show_changes(frame_index=change.index)

    def show_changes(self, checked=False, *, frame_index=None, selection=None):
        if not self.ready_to_review():
            return
        if self.review_busy:
            self.pending_review = (frame_index, selection)
            return
        self.player.engine.pause = True
        index = (
            self.media.index_at(self.player.position)
            if frame_index is None
            else frame_index
        )
        self.log_review("inspect_changes", frame=index)
        if selection is None:
            center, selected = sequence(self.changes, index)
        else:
            selected = selection
            center = selected[min(3, len(selected) - 1)].index
        indices = [change.index for change in selected]
        self.review_busy = True
        self.change_status.setText("Loading changed frames…")

        def extract():
            nearby = self.media.frames_at(
                [i for index in indices for i in (index - 1, index)]
            )
            by_index = {frame.index: frame for frame in nearby}
            return [by_index[i] for i in indices], by_index

        def ready(result, error):
            self.review_busy = False
            if self.closed:
                return
            if self.pending_review is not None:
                frame_index, selection = self.pending_review
                self.pending_review = None
                self.show_changes(frame_index=frame_index, selection=selection)
                return
            if error:
                self.change_status.setText(f"Change sequence unavailable: {error}")
                return
            frames, predecessors = result
            old = self.change_dialog

            def page(dialog, direction):
                boundary = max(dialog.frames) if direction > 0 else min(dialog.frames)
                items = page_changes(self.changes, boundary, direction)
                if items:
                    self.show_changes(selection=items)
                else:
                    self.change_status.setText(
                        "No later changes." if direction > 0 else "No earlier changes."
                    )

            dialog = FrameStrip(
                self,
                center,
                frames,
                predecessors=predecessors,
                slots=indices,
                title="Material changes — each diff compares to its previous source frame",
                page=page,
            )
            dialog.setWindowModality(Qt.WindowModality.WindowModal)
            if old:
                dialog.diff.setChecked(old.diff.isChecked())
                old.close()
                old.deleteLater()
            self.change_dialog = dialog
            dialog.show()
            self.change_status.setText(f"Showing {len(frames)} changed frames")

        self.media_jobs.submit(extract, ready)

    def toggle(self):
        self.wave.stop_preview()
        self.clear_change_target()
        self.player.engine.pause = not self.player.engine.pause
        self.log_review("pause" if self.player.engine.pause else "play")

    def log_review(self, event, **fields):
        if not self.wave.takes:
            return
        position = self.player.position
        span = self.wave.take_at(position)
        warning = self.reviews.record(
            span, event, None, view="timeline", position_ms=round(position * 1000),
            speed=self.player.speed, paused=self.player.engine.pause, **fields,
        )
        if warning:
            self.status.setText(warning)

    def load_chapters(self):
        if self.closed:
            return
        engine = self.player.engine
        self.wave.set_chapters(engine.chapter_list or [], engine.duration or 0)
        self.wave.set_highlights(getattr(engine, "metadata", None), engine.duration or 0)
        self.full_take_button.setVisible(bool(self.wave.takes))
        self.playground_button.setVisible(bool(self.wave.takes))
        self.log_review("open", cuts=len(self.wave.takes))
        if getattr(self, "resume_review", None):
            position, playground = self.resume_review
            self.resume_review = None
            self.player.seek(position)
            if playground is not None and playground < len(self.wave.takes):
                self.open_playground(self.wave.takes[playground])
        self.refresh_feedback()

    def refresh_feedback(self):
        try:
            self.wave.markers = self.reviews.markers(self.wave.takes)
            self.wave.update()
        except (OSError, ValueError) as error:
            self.pending_button.hide()
            self.status.setText(f"Review unavailable: {error}")
            return
        self.pending = [s for s in self.wave.takes if self.wave.markers.get(s) != "✓"]
        total = len(self.wave.takes)
        count = total - len(self.pending)
        self.pending_button.setVisible(bool(total))
        self.pending_button.setEnabled(bool(self.pending))
        action = "Next pending · N" if self.pending else "All done ✓"
        self.pending_button.setText(f"{count}/{total} sufficient · {action}")
        self.pending_button.setToolTip("\n".join(
            f"{self.wave.markers.get(s, '□')} {s.label} · {format_timecode(s.start)}"
            for s in self.wave.takes
        ))

    def next_pending(self):
        if not self.pending_button.isEnabled() or self.pending_button.isHidden():
            return
        position = round(self.player.position, 3)
        target = next((s for s in self.pending if s.start > position), self.pending[0])
        self.log_review("next_pending", target_ms=round(target.start * 1000))
        self.player.seek(target.start)

    def open_full_take(self):
        position = self.player.position
        span = self.wave.take_at(position)
        if not span:
            self.status.setText("No take chapter at the playhead.")
            return
        directory = take_directory(self.path, span.number)
        if not (directory / "camera.mov").is_file():
            self.status.setText(f"Missing camera movie in {directory}")
            return
        self.player.engine.pause = True
        popup = FullTake(self, directory, span, position)
        popup.accepted.connect(lambda: self.open_playground(span, popup.draft))
        popup.finished.connect(self.refresh_feedback)
        popup.open()

    def open_playground(self, span=None, draft=None):
        takes = self.wave.takes
        if not takes:
            self.status.setText("Playground needs a chaptered take review.")
            return
        if (
            takes[0].start > 0.001
            or any(round(a.end, 3) != round(b.start, 3) for a, b in pairwise(takes))
            or abs(takes[-1].end - self.wave.duration) > 0.01
        ):
            self.status.setText("Playground requires consecutive take chapters covering the edit.")
            return
        self.player.engine.pause = True
        try:
            preview = Playground(self, span, draft)
        except ValueError as error:
            self.status.setText(str(error))
            return
        preview.open()

    def approve_take(self):
        span = self.wave.take_at(self.player.position)
        if not span:
            self.status.setText("No take chapter at the playhead.")
            return
        try:
            item = self.reviews.get(span).toggle()
            warning = self.reviews.save(
                span, item, position_ms=round(self.player.position * 1000),
                speed=self.player.speed, paused=self.player.engine.pause,
            )
            self.refresh_feedback()
            state = "Good Job ✓" if item.approved else "Approval removed"
            self.status.setText(f"{span.label} · {state}" + (f" · {warning}" if warning else ""))
        except (OSError, ValueError) as error:
            self.status.setText(f"Review unavailable: {error}")

    def copy_take_reference(self):
        position = self.player.position
        span = self.wave.take_at(position)
        if span:
            try:
                text = self.reviews.copy_text(span, span.reference(position))
            except (OSError, ValueError) as error:
                self.status.setText(f"Review unavailable: {error}")
                return
            QApplication.clipboard().setText(text)
            self.status.setText(f"Copied {span.label} feedback" if text != span.reference(position) else f"Copied {text}")

            self.log_review("copy_reference")

    def tick(self):
        position = self.player.position
        self.wave.set_position(position)
        span = self.wave.take_at(position)
        if span != self.last_span:
            self.last_span = span
            self.log_review("chapter_changed")

    def media_ready(self, media, error):
        if self.closed:
            if media:
                media.close()
            return
        if error:
            self.review_index.times.set_exception(error)
            self.notice("Frame decoding unavailable", str(error))
        else:
            self.review_index.times.set_result(tuple(media.times))
            self.media = media
            self.take_review_jobs.submit(
                lambda: review_take(self.path, self.commands), self.take_review_ready
            )
            self.change_status.setText("Scanning frame changes…")
            self.change_jobs.submit(
                lambda: scan(
                    self.path, media.times, self.commands, self.change_progress.emit
                ),
                self.changes_ready,
            )

    def wave_ready(self, result, error):
        if self.closed:
            return
        if error:
            self.status.setText(f"Waveform unavailable: {error}")
        else:
            self.wave.set_data(*result)
            self.video_duration = result[0]
            self.update_playlist_controls()

    def toggle_words(self, visible):
        self.wave.set_words_visible(visible)
        if visible and not (self.words_loading or self.words_loaded):
            self.words_loading = True
            self.words_button.setText("Aligning… · T")
            self.word_jobs.submit(
                lambda: align_words(self.path, self.commands), self.words_ready
            )

    def words_ready(self, words, error):
        if self.closed:
            return
        self.words_loading = False
        self.words_button.setText("Words · T")
        if error:
            self.words_button.setChecked(False)
            self.notice("Word alignment unavailable", str(error)[-1500:])
            return
        self.words_loaded = True
        self.wave.set_words(words)
        if not words and self.wave.words_visible:
            self.status.setText("WhisperX found no aligned words.")

    def set_wave_height(self, index):
        # Stretch only the top pane in compact mode, then split 2:1 or 1:1.
        layout = self.centralWidget().layout()
        label, upper, lower = (("compact", 1, 0), ("⅓", 2, 1), ("½", 1, 1))[index]
        layout.setStretch(0, upper)
        layout.setStretch(1, lower)
        self.wave_height = index
        self.height_button.setText(f"Wave {label} · W")

    def cycle_wave_height(self):
        self.set_wave_height((self.wave_height + 1) % 3)

    def toggle_levels(self, visible):
        if visible:
            self.log_scale_button.setChecked(False)
        self.jump_after_levels = False
        self.wave.set_levels_visible(visible)
        if visible and self.wave.levels is None and not self.levels_loading:
            self.levels_loading = True
            self.level_jobs.submit(
                lambda: measure_levels(self.path, self.commands), self.levels_ready
            )

    def levels_ready(self, result, error):
        if self.closed:
            return
        self.levels_loading = False
        if error:
            if self.levels_button.isChecked():
                self.levels_button.setChecked(False)
                self.status.setText(f"Levels unavailable: {str(error)[-250:]}")
            return
        self.wave.set_levels(result)
        if self.jump_after_levels and not self.wave.jump_level_flag():
            self.status.setText("No sustained level outliers in this clip.")
        self.jump_after_levels = False

    def toggle_breaths(self, visible):
        self.wave.set_breaths_visible(visible)
        if visible and not (self.breaths_loading or self.breaths_loaded):
            self.breaths_loading = True
            self.breaths_button.setText("Detecting… · B")
            self.breath_jobs.submit(
                lambda: detect_breaths(self.path, self.commands), self.breaths_ready
            )

    def breaths_ready(self, breaths, error):
        if self.closed:
            return
        self.breaths_loading = False
        self.breaths_button.setText("Breaths · B")
        if error:
            self.breaths_button.setChecked(False)
            self.notice("Breath detection unavailable", str(error)[-1500:])
            return
        self.breaths_loaded = True
        self.wave.set_breaths(breaths)
        if breaths:
            self.breaths_button.setToolTip(
                f"Respiro-en · {len(breaths)} predicted breaths (B)"
            )
        else:
            self.breaths_button.setToolTip("Respiro-en found no breaths (B)")

    def notice(self, title, text):
        QMessageBox.warning(self, title, text)

    def zoom(self):
        if not self.media:
            self.status.setText("Frame index is not ready yet.")
            return
        self.player.engine.pause = True
        position = self.player.position
        self.log_review("inspect_frame")

        def ready(result, error):
            if self.closed:
                return
            if error:
                self.notice("Frame extraction failed", str(error))
            else:
                center, frames, predecessors = result
                dialog = FrameZoom(self, center, frames, predecessors=predecessors)
                dialog.exec()
                dialog.deleteLater()

        self.media_jobs.submit(lambda: self.media.inspection(position), ready)

    def append_text(self, title, text):
        append_markdown(self.transcript, title, text)

    def copy_trace_path(self, link=None):
        QApplication.clipboard().setText(str(self.chat.session.path.resolve()))
        trace_link(self.status, self.chat.session.path, copied=True)

    def show_tool_status(self, text):
        if not self.closed:
            self.status.setText(text)
            self.append_text("Inspection", text)

    def start_dictation(self):
        if not self.dictation.active:
            self.dictation_cursor = self.input.textCursor()
            self.dictation.press()

    def dictation_active(self, active):
        self.send_button.setEnabled(not active and not self.busy)
        self.input.setReadOnly(active)

    def insert_dictation(self, text):
        cursor = self.dictation_cursor or self.input.textCursor()
        before = self.input.toPlainText()[: cursor.selectionStart()]
        after = self.input.toPlainText()[cursor.selectionEnd() :]
        cursor.insertText(
            (" " if before and not before[-1].isspace() else "")
            + text
            + (" " if after and not after[0].isspace() else "")
        )
        self.input.setTextCursor(cursor)
        self.input.setFocus()

    def send(self):
        text = self.input.toPlainText().strip()
        if not text or self.busy or self.dictation.active:
            return
        command = text.partition(" ")[0]
        if command.startswith("/") and command not in ("/frame", "/frames"):
            self.status.setText("Use /frame [question] or /frames [question].")
            return
        if command in ("/frame", "/frames") and not self.media:
            self.status.setText("Wait for the source frame index to finish loading.")
            return
        position = self.player.position
        self.busy = True
        self.send_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.input.clear()
        self.append_text("You", text)
        self.status.setText(
            "Extracting frames…" if command.startswith("/") else "Thinking…"
        )

        def prepared(result, error):
            if self.closed:
                return
            if error:
                self.answered(None, error)
                return
            if self.chat.cancelled.is_set():
                self.answered(None, None)
                return
            center, frames = result
            if frames:
                from PySide6.QtCore import QUrl
                from PySide6.QtGui import QTextImageFormat

                cursor = self.transcript.textCursor()
                cursor.movePosition(QTextCursor.MoveOperation.End)
                for frame in frames:
                    name = QUrl(f"frame:{self.chat.session.turn + 1}/{frame.index}")
                    self.transcript.document().addResource(
                        2, name, QImage.fromData(frame.jpeg)
                    )
                    fmt = QTextImageFormat()
                    fmt.setName(name.toString())
                    fmt.setWidth(160)
                    fmt.setHeight(
                        160
                        * QImage.fromData(frame.jpeg).height()
                        / QImage.fromData(frame.jpeg).width()
                    )
                    cursor.insertImage(fmt)
                    cursor.insertText(f" #{frame.index} {frame.seconds:.6f}s\n")
                self.transcript.setTextCursor(cursor)
            try:
                content = request_content(text, frames, center)
            except Exception as exc:
                self.answered(None, exc)
                return
            metadata = {
                "path": str(self.path),
                "playhead_seconds": position,
                "frames": [{"index": f.index, "seconds": f.seconds} for f in frames],
            }
            self.status.setText("Thinking…")
            self.chat_jobs.submit(
                lambda: self.chat.ask(content, metadata), self.answered
            )

        self.chat.cancelled.clear()
        if command in ("/frame", "/frames"):
            radius = 0 if command == "/frame" else 3
            self.media_jobs.submit(
                lambda: self.media.frames(position, radius), prepared
            )
        else:
            prepared((None, []), None)

    def cancel(self):
        self.chat.cancelled.set()
        self.chat.video.commands.stop()
        self.status.setText("Cancelling…")

    def answered(self, answer, error):
        if self.closed:
            return
        self.busy = False
        self.send_button.setEnabled(not self.dictation.active)
        self.cancel_button.setEnabled(False)
        if error:
            self.append_text("Error", str(error))
        elif answer is not None:
            self.append_text("Sloppy", answer)
        else:
            self.append_text("Status", "Request cancelled.")
        trace_link(self.status, self.chat.session.path)

    def closeEvent(self, event):
        if not self.closed and getattr(self, "remember_review", None):
            active = next((p.index for p in self.findChildren(Playground) if p.isVisible()), None)
            self.remember_review(self, active)
        self.closed = True
        QApplication.instance().removeEventFilter(self)
        for popup in self.findChildren(FullTake):
            if not popup.closed:
                popup.reject()
        for preview in self.findChildren(Playground):
            if not preview.closed:
                preview.reject()
        self.log_review("close")
        self.dictation.close()
        self.chat.video.commands.stop()
        self.commands.stop()
        self.timer.stop()
        self.chat.cancelled.set()
        self.wave.shutdown()
        self.player.close_player()
        if self.media:
            self.media_jobs.pool.submit(self.media.close)
        self.chat_jobs.pool.submit(self.chat.close)
        for jobs in (
            self.tap_jobs,
            self.media_jobs,
            self.wave_jobs,
            self.chat_jobs,
            self.change_jobs,
            self.word_jobs,
            self.level_jobs,
            self.breath_jobs,
            self.diagnostic_jobs,
            self.take_review_jobs,
        ):
            jobs.pool.shutdown(wait=False)
        event.accept()
        self.review_closed.emit(self)


def main():
    import view_client

    apply_bundle_tool_path()
    parser = argparse.ArgumentParser(
        description="Video inspection with local multimodal chat",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "videos",
        type=Path,
        nargs="*",
        help="Videos to open as one review playlist",
    )
    parser.add_argument("--restore-session", type=Path, help=argparse.SUPPRESS)
    parser.add_argument(
        "--pin-codex", nargs="?", const=os.getenv("CODEX_THREAD_ID", ""), metavar="UUID",
        help="Route explicit taps to this Codex thread (defaults to CODEX_THREAD_ID) and exit",
    )
    view_client.add_view_options(parser)
    parser.epilog += "\n\nPair from a Codex shell\n  slop-reel --pin-codex"
    args = parser.parse_args()
    if args.pin_codex is not None:
        if args.videos or args.restore_session or args.state or args.snapshot or args.full_ui or args.pid:
            parser.error("Use --pin-codex on its own")
        try:
            print(f"Slop Reel taps pinned to {pin_thread(args.pin_codex)}")
        except (ValueError, OSError) as error:
            parser.error(str(error))
        return
    if args.state or args.snapshot or args.full_ui:
        if args.videos or args.restore_session:
            parser.error("Inspect an existing review without opening another video")
        return view_client.run(args)
    if args.pid is not None:
        parser.error("--pid requires --state, --snapshot or --full-ui")
    for video in args.videos:
        if not video.expanduser().is_file():
            parser.error(f"Video does not exist: {video}")
    from macos_app import Application

    app = Application(sys.argv[:1])
    if args.restore_session:
        app.restart_controller.restore(args.restore_session)
    else:
        app.start(args.videos)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

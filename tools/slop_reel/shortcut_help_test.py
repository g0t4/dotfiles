"""Deliver real Qt key events to the review's shortcut handler and chat editor."""

import os
import subprocess
import sys


def test_question_help_preserves_chat_typing_and_modal_keys():
    script = r"""
from types import SimpleNamespace
from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QKeyEvent, QAction, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMainWindow, QWidget, QVBoxLayout, QPlainTextEdit, QPushButton, QLabel
from app import Window, Reviews
from pathlib import Path
import tempfile
folder = tempfile.TemporaryDirectory()
from take_chapters import TakeSpan
from macos_app import Application

class Review(Window):
    def __init__(self):
        QMainWindow.__init__(self)
        self.closed = False
        self.reviews = Reviews(Path(folder.name) / "demo.mp4")
        self.shortcut_help = None
        self.dictation = SimpleNamespace(release=lambda: None)
        self.seconds = []
        self.jump_one_second = self.seconds.append
        self.edges = []
        self.jump_timeline_edge = lambda end=False: self.edges.append(end)
        self.jumps = []
        self.zooms = []
        self.height_button = QPushButton()
        self.height_button.clicked.connect(lambda: self.zooms.append("height"))
        self.scrolls = []
        self.speeds = []
        self.playlist_moves = []
        self.word_toggles = 0
        self.wave = SimpleNamespace(cycle_zoom=lambda: self.zooms.append('cycle'), scroll_playhead=self.scrolls.append)
        self.opened = []
        self.open_full_take = lambda: self.opened.append(True)
        self.cuts = []
        self.wave.jump_cut = self.cuts.append
        self.wave.take_at = lambda pos: TakeSpan(10, 1, 5, 2, "Opening")
        self.player = SimpleNamespace(position=1.5, speed=1, engine=SimpleNamespace(pause=True))
        self.status = QLabel()
        self.words_button = SimpleNamespace(click=self.toggle_words)
        self.levels_button = QPushButton('Levels · A')
        self.levels_button.setCheckable(True)
        self.log_scale_button = QPushButton('Log scale · L')
        self.log_scale_button.setCheckable(True)
        self.breaths_button = QPushButton('Breaths · B')
        self.breaths_button.setCheckable(True)
        self.jump_change = self.jumps.append
        self.set_speed = self.speeds.append
        self.navigate_playlist = self.playlist_moves.append
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        self.input = QPlainTextEdit()
        self.button = QPushButton('?')
        self.button.clicked.connect(self.show_shortcuts)
        layout.addWidget(self.input)
        layout.addWidget(self.button)
        layout.addWidget(self.log_scale_button)
        layout.addWidget(self.breaths_button)
    def toggle_words(self):
        self.word_toggles += 1
    def closeEvent(self, event):
        event.accept()

seeks = []
edge_target = SimpleNamespace(media=SimpleNamespace(times=[0.067, 95.533]), player=SimpleNamespace(engine=SimpleNamespace(pause=False), seek=seeks.append))
Window.jump_timeline_edge(edge_target)
Window.jump_timeline_edge(edge_target, end=True)
assert seeks == [0, 95.533] and edge_target.player.engine.pause
for fps in (24, 30, 60):
    seeks.clear()
    edge_target.media.times = [i / fps for i in range(fps * 4)]
    edge_target.player.position = 1.5
    Window.jump_one_second(edge_target, 1)
    Window.jump_one_second(edge_target, -1)
    assert seeks == [2.5, .5]
seeks.clear()
edge_target.player.position = 0
Window.jump_one_second(edge_target, -1)
assert seeks == [0]
edge_target.player.position = 99
Window.jump_one_second(edge_target, 1)
assert seeks[-1] == edge_target.media.times[-1]

app = Application([])
window = Review()
app.installEventFilter(window)
window.show()
window.activateWindow()
app.processEvents()
window.input.setFocus()
QTest.keyClicks(window.input, '?tlb')
assert window.input.toPlainText() == '?tlb'
QTest.keyClicks(window.input, 'ggG')
QTest.keyClick(window.input, Qt.Key.Key_Home)
QTest.keyClick(window.input, Qt.Key.Key_End)
assert window.input.toPlainText() == '?tlbggG'
assert window.edges == []
QTest.keyClicks(window.input, '[]yf')
assert window.input.toPlainText().endswith('[]yf')
assert not window.cuts and not window.status.text() and not window.opened
QTest.keyClick(window.input, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
assert window.seconds == []
assert window.word_toggles == 0
assert not window.log_scale_button.isChecked()
assert not window.breaths_button.isChecked()
assert window.shortcut_help is None
window.button.setFocus()
app.processEvents()
QTest.keyClick(window.button, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
QTest.keyClick(window.button, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
assert window.seconds == [-1, 1]
QTest.keyClick(window.button, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.KeypadModifier)
assert window.seconds == [-1, 1, 1]
QTest.keyClick(window.button, Qt.Key.Key_Home)
QTest.keyClick(window.button, Qt.Key.Key_End)
QTest.keyClicks(window.button, 'gg')
QTest.keyClicks(window.button, 'G')
assert window.edges == [False, True, False, True]
QTest.keyClicks(window.button, 'g')
window.input.setFocus()
app.processEvents()
window.button.setFocus()
app.processEvents()
QTest.keyClicks(window.button, 'g')
assert window.edges == [False, True, False, True]
QTest.keyClick(window.button, Qt.Key.Key_Equal, Qt.KeyboardModifier.ControlModifier)
QTest.keyClick(window.button, Qt.Key.Key_Plus, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
QTest.keyClick(window.button, Qt.Key.Key_Minus, Qt.KeyboardModifier.ControlModifier)
QTest.keyClick(window.button, Qt.Key.Key_0, Qt.KeyboardModifier.ControlModifier)
QTest.keyClick(window.button, Qt.Key.Key_Right, Qt.KeyboardModifier.ControlModifier)
QTest.keyClick(window.button, Qt.Key.Key_Left, Qt.KeyboardModifier.ControlModifier)
QTest.keyClick(window.button, Qt.Key.Key_W)
assert window.zooms.pop() == "height"
QTest.keyClick(window.button, Qt.Key.Key_M)
QTest.keyClick(window.button, Qt.Key.Key_Right, Qt.KeyboardModifier.AltModifier)
QTest.keyClick(window.button, Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
QTest.keyClick(window.button, Qt.Key.Key_T)
assert window.speeds == [1, 1, -1, 0]
assert window.playlist_moves == [1, -1]
window.wave.takes = [window.wave.take_at(0)]
highlights = []
window.wave.jump_highlight = highlights.append
window.wave.toggle_highlights = lambda: highlights.append('toggle')
QTest.keyClick(window.button, Qt.Key.Key_H)
QTest.keyClick(window.button, Qt.Key.Key_H, Qt.KeyboardModifier.ShiftModifier)
QTest.keyClick(window.button, Qt.Key.Key_R)
assert highlights == [1,-1,'toggle']
QTest.keyClicks(window.button, '[]yf')
assert window.cuts == [-1, 1] and window.opened == [True]
assert app.clipboard().text() == 'Take 010 @ 00:02.500 · Edit 00:01.500'
window.pending_button = QPushButton(window)
window.wave.takes = [window.wave.take_at(0)]
window.wave.update = lambda: None
QTest.keyClicks(window.button, 'vy')
assert 'Good Job' in app.clipboard().text()
assert window.wave.markers == {window.wave.takes[0]: '✓'}
assert '1/1' in window.pending_button.text() and not window.pending_button.isEnabled()
window.wave.takes.append(TakeSpan(10, 5, 8, 0, "Repeat"))
window.refresh_feedback()
assert '1/2' in window.pending_button.text()
seeks = []
window.player.seek = seeks.append
QTest.keyClicks(window.button, 'n')
assert seeks == [5]
QTest.keyClicks(window.button, 'v')
assert not window.wave.markers
window.player.position = 6
QTest.keyClicks(window.button, 'n')
assert seeks == [5, 1]
window.player.position = 1.5
assert window.zooms == ['cycle']
assert window.scrolls == [1, -1]
assert window.word_toggles == 1
QTest.keyClick(window.button, Qt.Key.Key_A)
assert window.levels_button.isChecked()
QTest.keyClick(window.button, Qt.Key.Key_L)
assert window.log_scale_button.isChecked()
QTest.keyClick(window.button, Qt.Key.Key_L, Qt.KeyboardModifier.ShiftModifier)
assert not window.log_scale_button.isChecked()
QTest.keyClick(window.button, Qt.Key.Key_L)
QTest.keyClick(window.button, Qt.Key.Key_L)
assert not window.log_scale_button.isChecked()
QTest.keyClick(window.button, Qt.Key.Key_B)
assert window.breaths_button.isChecked()
QTest.keyClick(window.button, Qt.Key.Key_B)
assert not window.breaths_button.isChecked()
QTest.keyClicks(window.button, '?')
app.processEvents()
dialog = window.shortcut_help
assert dialog is not None and dialog.isVisible()
def visible_actions():
    return {action.text() for _, action, _ in dialog.entries if not action.isHidden()}
def key_event(kind, key, modifiers=Qt.KeyboardModifier.NoModifier):
    app.sendEvent(dialog, QKeyEvent(kind, key, modifiers))
shift = Qt.KeyboardModifier.ShiftModifier
alt = Qt.KeyboardModifier.AltModifier
key_event(QEvent.Type.KeyPress, Qt.Key.Key_Shift, shift)
assert 'Changed-frame sequence' in visible_actions()
assert 'Frame zoom' not in visible_actions()
key_event(QEvent.Type.KeyPress, Qt.Key.Key_C, shift)
assert visible_actions() == {'Copy timecode · [hh:]mm:ss.mmm', 'Copy seconds · 95.533s'}
key_event(QEvent.Type.KeyPress, Qt.Key.Key_Alt, shift | alt)
assert visible_actions() == {'Copy seconds · 95.533s'}
key_event(QEvent.Type.KeyRelease, Qt.Key.Key_C, shift | alt)
assert visible_actions() == {'Copy seconds · 95.533s'}
key_event(QEvent.Type.KeyRelease, Qt.Key.Key_Alt, shift)
assert 'Changed-frame sequence' in visible_actions()
key_event(QEvent.Type.KeyRelease, Qt.Key.Key_Shift)
assert len(visible_actions()) == len(dialog.entries)
key_event(QEvent.Type.KeyPress, Qt.Key.Key_X)
assert any("unsure" in name for name in visible_actions())
key_event(QEvent.Type.KeyRelease, Qt.Key.Key_X)
key_event(QEvent.Type.KeyPress, Qt.Key.Key_F8)
assert dialog.no_matches.isVisible()
app.sendEvent(dialog, QEvent(QEvent.Type.WindowDeactivate))
assert len(visible_actions()) == len(dialog.entries)
triggered = []
action = QAction(window)
action.setShortcut(QKeySequence('Ctrl+Shift+C'))
action.triggered.connect(lambda: triggered.append(True))
window.addAction(action)
QTest.keyClick(dialog, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier | shift)
assert not triggered
QTest.keyClick(dialog, Qt.Key.Key_F9)
assert dialog.isVisible() and window.isVisible()
labels = [item.text() for item in dialog.findChildren(QLabel)]
assert 'Previous / next material change' in labels
assert 'Toggle logarithmic waveform amplitude' in labels
assert 'Toggle Respiro-en breath predictions' in labels
assert 'F6 (hold)' in labels
assert 'Send message' in labels
QTest.keyClick(dialog, Qt.Key.Key_Up)
QTest.keyClick(dialog, Qt.Key.Key_Down)
assert not window.jumps  # Reading help must not navigate the underlying video.
QTest.keyClick(dialog, Qt.Key.Key_Escape)
assert not dialog.isVisible()
window.button.click()
assert window.shortcut_help is dialog and dialog.isVisible()
QTest.keyClick(dialog, Qt.Key.Key_Escape)
app.removeEventFilter(window)
window.close()
app.processEvents()
print('Shortcut help, Escape, and editor isolation passed')
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=os.path.dirname(__file__),
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr

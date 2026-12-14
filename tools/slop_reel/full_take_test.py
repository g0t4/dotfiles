"""Slop Recorder folder lookup and full-take playback controls."""

import os
import subprocess
import sys
from pathlib import Path

from full_take import take_directory


def test_find_camera_in_sibling_project_or_beside_review(tmp_path):
    project = tmp_path / "M1-01"
    project.mkdir()
    expected = project / "take-028"
    assert take_directory(tmp_path / "M1-01-takes.mp4", 28) == expected
    assert take_directory(project / "other.mp4", 28) == expected


def test_open_at_source_and_return_without_moving_review(tmp_path):
    script = """
import sys
from pathlib import Path
from types import SimpleNamespace
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtTest import QTest
import full_take
from app import Window
from take_chapters import TakeSpan

class Player(QWidget):
    failed = Signal(str)
    loaded = Signal()
    def __init__(self, path, parent):
        super().__init__(parent)
        self.path = path
        self.engine = SimpleNamespace(track_list=[], duration=30, pause=True, speed=1)
        self.closed = False
    def seek(self, seconds):
        self.position = seconds
    def step(self, direction):
        self.position += direction / 30
    speed = full_take.Player.speed
    change_speed = full_take.Player.change_speed
    reset_speed = full_take.Player.reset_speed
    def close_player(self):
        self.closed = True

full_take.Player = Player
app = QApplication([])
parent = QWidget()
parent.path = Path(sys.argv[1]) / 'M1-01-takes.mp4'
parent.player = SimpleNamespace(position=14, engine=SimpleNamespace(pause=False))
parent.status = full_take.QLabel()
parent.wave = SimpleNamespace(take_at=lambda _: TakeSpan(28, 11, 21, 2, 'Demo'))
jobs = []
parent.wave_jobs = SimpleNamespace(submit=lambda fn, done: jobs.append(done))
Window.open_full_take(parent)
assert 'Missing camera' in parent.status.text() and not parent.player.engine.pause
folder = parent.path.parent / 'M1-01' / 'take-028'
folder.mkdir(parents=True)
(folder / 'camera.mov').touch()
(folder / 'nocursor.mov').touch()
Window.open_full_take(parent)
popup = parent.findChild(full_take.FullTake)
assert parent.player.engine.pause and popup.player.path == folder / 'camera.mov'
assert popup.player.engine.audio_files == [str(folder / 'nocursor.mov')]
assert popup.player.engine.audio_delay == 0.09
assert popup.player.engine.lavfi_complex == full_take.DUAL_PREVIEW
assert not popup.player.engine.rebase_start_time
popup.player.loaded.emit()
assert popup.player.position == 5 and popup.wave.used_range == (2, 12)
QTest.keyClick(popup.wave, Qt.Key.Key_Space)
assert not popup.player.engine.pause
ctrl = Qt.KeyboardModifier.ControlModifier
QTest.keyClick(popup.wave, Qt.Key.Key_Equal, ctrl)
assert popup.rate.text() == '1.5×'
QTest.keyClick(popup.player, Qt.Key.Key_Plus, ctrl | Qt.KeyboardModifier.ShiftModifier)
assert popup.player.speed == 2
QTest.keyClick(popup.wave, Qt.Key.Key_Minus, ctrl)
assert popup.player.speed == 1.5
QTest.keyClick(popup.player, Qt.Key.Key_0, ctrl)
assert popup.player.speed == 1 and popup.rate.text() == '1×'
assert not popup.player.engine.pause and parent.player.engine.pause
QTest.keyClick(popup.wave, Qt.Key.Key_Y)
assert app.clipboard().text() == 'Take 028 @ 00:05.000 · Edit 00:14.000'
popup.wave.seek.emit(15)
QTest.keyClick(popup.wave, Qt.Key.Key_Y)
assert app.clipboard().text() == 'Take 028 @ 00:15.000'
QTest.keyClick(popup.wave, Qt.Key.Key_Escape)
assert popup.player.closed and parent.player.position == 14
app.processEvents()
(folder / 'nocursor.mov').unlink()
camera_only = full_take.FullTake(parent, folder, popup.span, 14)
assert not hasattr(camera_only.player.engine, 'lavfi_complex')
camera_only.reject()
jobs[0]((30, []), None)  # A late waveform after Escape must be harmless.
"""
    subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        cwd=Path(__file__).parent,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=15,
        check=True,
    )

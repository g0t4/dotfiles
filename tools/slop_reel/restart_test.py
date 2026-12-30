"""Exercise restart snapshots and readiness with real Qt review windows."""

import os
import subprocess
import sys


def test_restart_preserves_reviews_and_waits_for_ready():
    script = r"""
import json, tempfile, os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QMainWindow, QWidget, QVBoxLayout, QPlainTextEdit, QSplitter, QPushButton
from macos_app import Application

class Review(QMainWindow):
    review_closed = Signal(object)
    playlist_navigation = Signal(object, int)
    def __init__(self, path, playlist=None, playlist_index=0):
        super().__init__()
        self.path, self.playlist, self.playlist_index = path, playlist, playlist_index
        self.closed = False
        self.levels_button = QPushButton(self)
        self.levels_button.setCheckable(True)
        self.seeks = []
        self.player = SimpleNamespace(position=95.533, engine=SimpleNamespace(width=1920, pause=True), seek=self.seeks.append)
        split = QSplitter(self)
        split.addWidget(QWidget())
        self.input = QPlainTextEdit()
        split.addWidget(self.input)
        self.setCentralWidget(split)
        self.resize(900,600)
        self.wave_height = 0
    def set_wave_height(self, index):
        self.wave_height = index
    def closeEvent(self, event):
        self.closed = True
        self.review_closed.emit(self)
        event.accept()

import app as review_module
with tempfile.TemporaryDirectory() as directory, patch('pathlib.Path.home', return_value=Path(directory)):
    app = Application([], window_factory=Review)
    controller = app.restart_controller
    controller.timer.stop()
    app.create_review((Path('/fixture/first.mp4'),Path('/fixture/second.mp4')),1)
    app.windows[0].input.setPlainText('unsent draft')
    app.windows[0].levels_button.setChecked(True)
    app.windows[0].set_wave_height(2)
    child = SimpleNamespace(pid=12345, poll=lambda: None)
    with patch('restart.subprocess.Popen', return_value=child):
        controller.restart()
    snapshot = json.loads(controller.snapshot.read_text())
    assert snapshot['windows'][0]['position'] == 95.533
    assert snapshot['windows'][0]['index'] == 1
    assert snapshot['windows'][0]['draft'] == 'unsent draft'
    original = app.windows[0]
    with patch.object(app, 'quit') as quit_app:
        controller.poll()
        quit_app.assert_not_called()
        assert not original.closed
        # Restore through the actual application create_review and menu path.
        with patch('app.Window', Review):
            controller.restore(controller.snapshot)
        restored = app.windows[-1]
        assert restored.input.toPlainText() == 'unsent draft'
        assert restored.levels_button.isChecked()
        assert restored.wave_height == 2
        assert restored.playlist_index == 1 and restored.playlist == original.playlist
        controller.restore_timer.timeout.emit()
        assert restored.seeks == [95.533]
        assert restored.player.engine.pause
        controller.poll()
        quit_app.assert_called_once()
        assert not controller.snapshot.exists()
    controller.child = SimpleNamespace(poll=lambda: 1)
    controller.snapshot = Path(directory)/'failed.json'
    controller.snapshot.touch()
    controller.ready = controller.snapshot.with_suffix('.ready')
    with patch.object(controller, 'warn') as warning, patch.object(app, 'quit') as quit_app:
        controller.poll()
        warning.assert_called_once()
        quit_app.assert_not_called()
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QDialog
    assert 'quit' in json.loads(controller.context.read_text())['capabilities']
    dialog = QDialog(original)
    dialog.open()
    assert app.activeModalWidget() is dialog
    def request(pid):
        controller.request.write_text(json.dumps(dict(version=1, pid=pid, command='quit')))
        controller.poll()
    with patch.object(app, 'exit') as exit_app:
        request(os.getpid()+1)
        exit_app.assert_not_called()
    QTimer.singleShot(0, lambda: request(os.getpid()))
    QTimer.singleShot(2000, lambda: app.exit(1))
    assert app.exec() == 0
    assert original.closed and restored.closed and not app.windows
    assert not controller.context.exists()
print('Restart readiness, restoration, failure retention, and cleanup passed')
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

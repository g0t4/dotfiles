"""Request metadata and actual image bytes across the desktop app's local socket."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path


def test_active_review_api():
    script = r"""
import json, os, socket, subprocess, sys
from pathlib import Path
from types import SimpleNamespace
from PySide6.QtCore import Signal
from PySide6.QtGui import QImage, QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMainWindow
from macos_app import Application
from timeline import Waveform

class Review(QMainWindow):
    review_closed = Signal(object)
    playlist_navigation = Signal(object, int)
    def __init__(self, path, **kwargs):
        super().__init__()
        self.closed = False
        self.path = path
        self.player = SimpleNamespace(
            path=str(path), engine=SimpleNamespace(width=160, pause=True, duration=12),
            position=5, speed=1, grabFramebuffer=self.frame)
        self.wave = Waveform()
        self.wave.set_chapters([{'time':0, 'title':'Take 012 @ 00:04.500 · Opening'}],12)
        self.wave.set_position(5)
        self.media = SimpleNamespace(index_at=lambda time: round(time*30))
        self.secret = "draft that must stay private"
        self.grabs = 0
    def frame(self):
        self.grabs += 1
        image = QImage(160, 90, QImage.Format.Format_RGB32)
        image.fill(QColor('#abc123'))
        return image
    def closeEvent(self, event):
        self.closed = True
        self.review_closed.emit(self)
        event.accept()

import review_view
os.environ["HOME"] = sys.argv[1]
app = Application([], window_factory=Review)
app.setQuitOnLastWindowClosed(False)
endpoint = Path(app.view_server.fullServerName())
assert endpoint.is_socket() and endpoint.stat().st_mode & 0o077 == 0
root = Path.home()
def run(*args, ok=True):
    proc = subprocess.Popen(['./slop-reel', *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    for _ in range(600):
        if proc.poll() is not None:
            break
        QTest.qWait(10)
    out, err = proc.communicate(timeout=1)
    assert (proc.returncode == 0) == ok, (out, err)
    return json.loads(out) if ok else err

assert b'No open review' in run('--state', ok=False)
app.create_review([root / 'One.mp4'], 0)
app.create_review([root / 'Two.mp4'], 0)
first, second = app.windows
app.processEvents()
state = run('--state')
assert state['media'] == str(second.path) and state['png_bytes']==0 and not second.grabs
assert state['frame_index'] == 150 and state['take']['source_time']==9.5
assert second.secret not in json.dumps(state)
app.present(first)
app.processEvents()
target=root / 'try this.png'
state=run('--snapshot', str(target), '--pid', str(os.getpid()))
assert state['review']==str(first.path) and first.grabs==1 and not second.grabs
assert state['png_bytes']==target.stat().st_size and target.stat().st_mode & 0o077 == 0
image=QImage(str(target))
assert image.pixelColor(image.width()//2, 20).name()=='#abc123'
assert image.height()>90 and first.player.position==5 and first.player.engine.pause
ui=root / 'all.png'
assert run('--full-ui', str(ui))['full_ui']
assert not QImage(str(ui)).isNull()
target.write_bytes(b'keep')
run('--snapshot', str(target), ok=False)
assert target.read_bytes()==b'keep'
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
    client.connect(str(endpoint))
    client.sendall(b'play\n')
    QTest.qWait(60)
    assert 'error' in json.loads(client.recv(512))
assert first.player.engine.pause
first.close()
assert run('--state')['review']==str(second.path)
app.close_reviews()
app.view_server.close()
app.restart_controller.close()
assert not endpoint.exists()
"""
    # Keep the Unix socket name within macOS's path length limit.
    with tempfile.TemporaryDirectory(dir="/tmp") as home:
        subprocess.run(
            [sys.executable, "-c", script, home],
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
            cwd=Path(__file__).parent,
            timeout=25,
            check=True,
        )

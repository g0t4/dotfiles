"""Exercise the native waveform with real Qt input and an isolated mpv output."""

import os
import subprocess
import sys
from pathlib import Path


def test_audio_range_review(tmp_path):
    script = r"""
from types import SimpleNamespace
import threading, wave, sys
from pathlib import Path
from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout, QPlainTextEdit, QPushButton
from app import Window
from audio_labels import LabelWaveform, Labels
from player import mpv
from app_theme import apply_app_theme

root=Path(sys.argv[1])
path=root/'sample.wav'
with wave.open(str(path),'wb') as f:
    f.setparams((1,2,48000,0,'NONE',''))
    f.writeframes(b'\x00\x00'*48000+b'\x00\x10'*48000)
original=path.read_bytes()
app=QApplication([])
apply_app_theme(app)
class TestWindow(Window):
    def __init__(self):
        QMainWindow.__init__(self)
        self.closed=False
        self.dictation=SimpleNamespace(release=lambda:None)
        self.player=SimpleNamespace(engine=SimpleNamespace(pause=False))
        self.input=QPlainTextEdit()
        self.breaths_button=QPushButton("Breaths")
        self.breaths_button.setCheckable(True)
        self.wave=LabelWaveform(path,self.player,root)
        w=QWidget()
        self.setCentralWidget(w)
        layout=QVBoxLayout(w)
        for widget in (self.input,self.breaths_button,self.wave,self.wave.bar):
            layout.addWidget(widget)
        app.installEventFilter(self)
        self.resize(1200,540)
        self.show()
        app.processEvents()
window=TestWindow()
w=window.wave
w.set_data(2,[.1]*1000)
w.set_position(1.0)
w.zoom(2)
app.processEvents()
seeks=[]
w.seek.connect(seeks.append)
def pt(ms):
    return QPoint(w.x_at(ms/1000),90)
left=Qt.MouseButton.LeftButton
def drag(a,b):
    QTest.mousePress(w,left,pos=pt(a))
    QTest.mouseMove(w,pt(b))
    QTest.mouseRelease(w,left,pos=pt(b))
    app.processEvents()
def key(k):
    QTest.keyClick(w,k)
QTest.mouseClick(w,left,pos=pt(500))
assert seeks==[.5] and w.selection is None
drag(1200,800)
assert w.selection==(800,1200) and w.bar.isVisible() and window.player.engine.pause
assert seeks==[.5] and not w.save_button.isEnabled()
key(Qt.Key.Key_B)
key(Qt.Key.Key_T)
assert w.tags()==['breath','typing'] and not window.breaths_button.isChecked()
drag(800,900)
assert w.selection==(900,1200) and w.tags()==['breath','typing']
window.input.setFocus()
QTest.keyClicks(window.input,'iqxbt')
assert window.input.toPlainText()=='iqxbt' and w.tags()==['breath','typing']
w.setFocus()
recorded=[]
w.preview=SimpleNamespace(loadfile=lambda name,**kwargs:recorded.append(kwargs),stop=lambda:None)
key(Qt.Key.Key_Space)
key(Qt.Key.Key_R)
assert recorded==[dict(start='0.900',end='1.200'),dict(start='0.300',end='1.800')]
# Actual audio-only mpv playback goes to a WAV file. Verify sample count and
# the signal change 100ms into the selected 300ms.
out=root/'played.wav'
w.preview=mpv.MPV(vid="no",aid=1,audio_display="no",config=False,ao="pcm",ao_pcm_file=str(out),audio_format="s16")
done=threading.Event()
w.preview.event_callback('end-file')(lambda event:done.set())
key(Qt.Key.Key_Space)
assert done.wait(5)
w.shutdown()
with wave.open(str(out),'rb') as f:
    assert f.getnframes()==14400 and f.getframerate()==48000
    assert f.readframes(4800)==bytes(9600)
    assert f.readframes(9600)==b'\x00\x10'*9600
key(Qt.Key.Key_Return)
assert w.selection is None and not w.bar.isVisible()
assert Labels(path,root).read()=={(900,1200):['breath','typing']}
key(Qt.Key.Key_B)
assert window.breaths_button.isChecked()
QTest.mouseClick(w,left,pos=QPoint(w.x_at(1.1),w.strip_y))
assert w.tags()==['breath','typing']
key(Qt.Key.Key_Q)
assert w.tags()==['quiet']
key(Qt.Key.Key_X)
assert w.tags()==['unsure']
key(Qt.Key.Key_Escape)
assert w.selection is None and w.saved=={(900,1200):['breath','typing']}
QTest.mouseClick(w,left,pos=QPoint(w.x_at(1.1),w.strip_y))
drag(1200,1100)
w.save_button.click()
assert w.saved=={(900,1100):['breath','typing']}
QTest.mouseClick(w,left,pos=QPoint(w.x_at(1),w.strip_y))
w.remove_button.click()
assert w.store.read()=={}
w.set_position(.613)
key(Qt.Key.Key_I)
QTest.mouseClick(w,left,pos=pt(950))
assert seeks[-1]==.95 and w.selection== (613,613)
w.set_position(.949)
key(Qt.Key.Key_O)
key(Qt.Key.Key_S)
key(Qt.Key.Key_Return)
assert w.store.read()=={(613,949):['speech']}
# Another instance editing the same file cannot clobber newer labels.
w.store.save(((613,949),['speech']),(613,949),['click'])
try:
    w.store.save(((613,949),['speech']),(600,800),['typing'])
    assert False
except ValueError:
    pass
assert w.store.read()=={(613,949):['click']}
w.zoom(-2)
w.set_data(120,[.1]*60000)
w.set_position(1)
w.select((80000,80400))
w.zoom(2)
w.set_position(1)
assert w.start < 80 < w.start+w.span
w.clear()
assert w.start <= 1 < w.start+w.span
assert path.read_bytes()==original
path.write_bytes(b'new version')
assert Labels(path,root).read()=={}
try:
    w.store.save(None,(200,300),['breath'])
    assert False
except ValueError:
    pass
app.removeEventFilter(window)
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        check=False,
        cwd=Path(__file__).parent,
        capture_output=True,
        text=True,
        timeout=30,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
    )
    assert result.returncode == 0, result.stdout + result.stderr

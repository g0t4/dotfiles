"""Exercise the native waveform with real Qt input and an isolated mpv output."""

import os
import subprocess
import sys
from pathlib import Path


def test_audio_range_review(tmp_path):
    script = r"""
from types import SimpleNamespace
import threading, wave, sys, sqlite3
from pathlib import Path
from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout, QPlainTextEdit, QPushButton
from app import Window
from audio_labels import Annotation, LabelWaveform, Labels
from player import mpv
from app_theme import apply_app_theme

root=Path(sys.argv[1])
# Previous releases have no note column. Keep their rows accessible.
with sqlite3.connect(root/"audio-labels.sqlite3") as db:
    db.execute("CREATE TABLE audio_labels (source TEXT, size INTEGER, mtime_ns INTEGER, start_ms INTEGER, end_ms INTEGER, labels TEXT, PRIMARY KEY(source,size,mtime_ns,start_ms,end_ms))")
    db.execute("INSERT INTO audio_labels VALUES ('old',1,2,3,4,'[]')")
path=root/'sample é,;=.wav'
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
        for widget in (self.input,self.breaths_button,self.wave,self.wave.history,self.wave.bar):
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
key(Qt.Key.Key_1)
key(Qt.Key.Key_3)
assert recorded[-2:]==[dict(start='0.300',end='0.900'),dict(start='1.200',end='1.800')]
assert w.selection==(900,1200) and w.tags()==['breath','typing'] and seeks==[.5]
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
# Both sides joined on the same clock, no selected samples in the seam.
# Straddle a unique loud tone so a stray middle sample would be audible.
from array import array
clip=root/'click é,;=.wav'
with wave.open(str(clip),'wb') as f:
    f.setparams((1,2,48000,0,'NONE',''))
    f.writeframes(array('h',[3000]*48000+[26000]*4800+[5000]*48000).tobytes())
old_store=w.store
w.store=Labels(clip,root)
w.select((1000,1100))
def listen_to_file(k):
    out=root/f'played-{int(k)}.wav'
    w.preview=mpv.MPV(vid="no",aid=1,audio_display="no",config=False,ao="pcm",ao_pcm_file=str(out),audio_format="s16")
    done.clear()
    w.preview.event_callback('end-file')(lambda event:done.set())
    key(k)
    assert done.wait(5)
    w.shutdown()
    with wave.open(str(out),'rb') as f:
        return array('h',f.readframes(f.getnframes()))
skip=listen_to_file(Qt.Key.Key_2)
assert abs(len(skip)-57600)<=1 and max(skip)<=5000
assert skip[0]==skip[28600]==3000 and skip[29000]==skip[-1]==5000
assert abs(skip[28800])<100 and max(abs(x-y) for x,y in zip(skip,skip[1:]))<100
assert w.selection==(1000,1100) and seeks==[.5]
for span,side,value in [((0,1100),'before',5000),((1000,2000),'after',3000)]:
    w.select(span)
    assert not w.auditions[side].isEnabled()
    data=listen_to_file(Qt.Key.Key_2)
    assert abs(len(data)-28800)<=1 and set(data)=={value}
w.select((0,2000))
assert not w.auditions['skip'].isEnabled()
w.store=old_store
w.select((900,1200))
key(Qt.Key.Key_B)
key(Qt.Key.Key_T)
key(Qt.Key.Key_Return)
assert w.selection is None and not w.bar.isVisible()
assert Labels(path,root).read()=={(900,1200):Annotation(['breath','typing'])}
with sqlite3.connect(w.store.db) as db:
    assert db.execute("SELECT labels,note FROM audio_labels WHERE source='old'").fetchone()==('[]','')
key(Qt.Key.Key_B)
assert window.breaths_button.isChecked()
QTest.mouseClick(w,left,pos=QPoint(w.x_at(1.1),w.strip_y))
assert w.tags()==['breath','typing']
key(Qt.Key.Key_Q)
assert w.tags()==['quiet']
key(Qt.Key.Key_X)
assert w.tags()==['unsure']
key(Qt.Key.Key_Escape)
assert w.selection is None and w.saved=={(900,1200):Annotation(['breath','typing'])}
QTest.mouseClick(w,left,pos=QPoint(w.x_at(1.1),w.strip_y))
drag(1200,1100)
w.save_button.click()
assert w.saved=={(900,1100):Annotation(['breath','typing'])}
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
assert w.store.read()=={(613,949):Annotation(['speech'])}
# Another instance editing the same file cannot clobber newer labels.
w.store.save(((613,949),Annotation(['speech'])),(613,949),Annotation(['click']))
try:
    w.store.save(((613,949),Annotation(['speech'])),(600,800),Annotation(['typing']))
    assert False
except ValueError:
    pass
assert w.store.read()=={(613,949):Annotation(['click'])}
# One click selects a hump without seeking. Notes can contain player keys.
w.set_data(2,[0.0]*400 + [0.2]*100 + [0.0]*500)
QTest.mouseClick(w,left,Qt.KeyboardModifier.ShiftModifier,pos=pt(900))
span=w.selection
assert 760<=span[0]<=810 and 990<=span[1]<=1040
assert seeks==[.5,.95]
key(Qt.Key.Key_B)
key(Qt.Key.Key_Slash)
assert w.note.hasFocus()
QTest.keyClicks(w.note,"breath + typing? / little click")
assert w.tags()==["breath"] and w.note.text()=="breath + typing? / little click"
QTest.keyClick(w.note,Qt.Key.Key_Return)
assert w.selection is None
assert w.store.read()[span]==Annotation(["breath"],"breath + typing? / little click")
key(Qt.Key.Key_U)
assert w.humps.isChecked()
QTest.mouseMove(w,pt(900))
assert w.hover_span==span
QTest.mouseClick(w,left,pos=pt(900))
assert w.editing==span and w.note.text()=="breath + typing? / little click"
key(Qt.Key.Key_B)
key(Qt.Key.Key_Slash)
w.note.setText("annotation only")
QTest.keyClick(w.note,Qt.Key.Key_Escape)
assert w.hasFocus() and w.selection==span
key(Qt.Key.Key_Return)
assert w.store.read()[span]==Annotation([],"annotation only")
QTest.mouseClick(w,left,pos=pt(100))
assert w.selection is None and seeks==[.5,.95]
key(Qt.Key.Key_U)
QTest.mouseClick(w,left,pos=pt(100))
assert seeks[-1]==.1
# Pick at the playhead, nudge and save. Navigation continues from the
# saved range even though none of these gestures moved the playhead.
w.set_data(2,[0.0]*50+[0.2]*100+[0.0]*250+[0.2]*100+[0.0]*200+[0.3]*100+[0.0]*200)
w.set_position(.2)
key(Qt.Key.Key_P)
first=w.selection
assert first[0]<200<first[1]
key(Qt.Key.Key_J)
assert w.selection==span and w.editing==span
key(Qt.Key.Key_K)
assert w.selection==first
key(Qt.Key.Key_T)
key(Qt.Key.Key_Period)
shift=Qt.KeyboardModifier.ShiftModifier
QTest.keyClick(w,Qt.Key.Key_Comma,shift)
shorter=(first[0]+5,first[1]-5)
assert w.selection==shorter and w.tags()==["typing"]
key(Qt.Key.Key_J)
assert w.selection==shorter  # protect pending label
key(Qt.Key.Key_Return)
assert w.store.read()[shorter]==Annotation(["typing"])
key(Qt.Key.Key_J)
assert w.selection==span
key(Qt.Key.Key_P)
assert w.selection==shorter and w.editing==shorter
key(Qt.Key.Key_J)
assert w.selection==span
key(Qt.Key.Key_J)
assert w.selection[0]<1500<w.selection[1] and w.editing is None
QTest.keyClick(w,Qt.Key.Key_K,shift)
assert w.history.isVisible() and w.items.count()==3 and w.items.currentRow()==2
assert w.selection==span and w.note.text()=="annotation only"
QTest.keyClick(w,Qt.Key.Key_J,shift)
assert w.selection==shorter and w.tags()==["typing"]
QTest.keyClick(w,Qt.Key.Key_Greater,shift)
assert w.selection==(shorter[0],first[1]) and w.editing==shorter
QTest.keyClick(w,Qt.Key.Key_J,shift)
assert w.editing==shorter
key(Qt.Key.Key_Return)
assert shorter not in w.saved and w.saved[shorter[0],first[1]].tags==["typing"]
app.processEvents()
def click_item(i):
    QTest.mouseClick(w.items.viewport(),left,pos=w.items.visualItemRect(w.items.item(i)).center())
click_item(1)
assert w.editing==(613,949) and w.tags()==["click"]
key(Qt.Key.Key_Slash)
QTest.keyClicks(w.note,"jkP,.")
assert w.note.text()=="jkP,." and w.selection==(613,949)
QTest.keyClick(w.note,Qt.Key.Key_Escape)
click_item(0)
assert w.note.text()=="jkP,." and w.items.currentRow()==1
key(Qt.Key.Key_Escape)
window.input.setFocus()
QTest.keyClicks(window.input,"jKp,.")
assert w.selection is None and window.input.toPlainText().endswith("jKp,.")
w.setFocus()
key(Qt.Key.Key_U)
assert not w.history.isVisible()
assert seeks==[.5,.95,.1]
w.select((0,3))
key(Qt.Key.Key_Comma)
key(Qt.Key.Key_Period)
assert w.selection==(2,3)
key(Qt.Key.Key_Escape)
w.zoom(-2)
w.set_data(120,[.1]*60000)
w.set_position(1)
w.set_data(120,[0.0]*40000+[0.3]*200+[0.0]*19800)
w.zoom(2)
key(Qt.Key.Key_J)
assert w.start < 80 < w.start+w.span and w.selection[0] < 80100 < w.selection[1]
key(Qt.Key.Key_Escape)
w.zoom(-2)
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
    w.store.save(None,(200,300),Annotation(['breath']))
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


def test_tools_hold_waveform_steady(tmp_path):
    script = """
import sys
from pathlib import Path
from types import SimpleNamespace
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMainWindow, QWidget, QSplitter, QPushButton
from app import Window
from audio_labels import LabelWaveform
from app_theme import apply_app_theme

app = QApplication([])
apply_app_theme(app)
window = Window.__new__(Window)
QMainWindow.__init__(window)
window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
window.setWindowOpacity(0)
window.height_button = QPushButton()
player = QWidget()
player.engine = SimpleNamespace(pause=True)
# Even half-height review at the video's minimum should leave the wave intact.
player.setMinimumHeight(320)
split = QSplitter()
split.addWidget(player)
root = QWidget()
wave = LabelWaveform(Path('audio_labels.py'), player, Path(sys.argv[1]))
root.setLayout(wave.review_layout(split))
window.setCentralWidget(root)
window.resize(1200, 640)
window.show()
wave.set_data(287.3, [.1]*143650)
wave.set_position(25.6)
wave.zoom(2)

def settled():
    for _ in range(3):
        app.processEvents()
    return wave.mapToGlobal(QPoint()), wave.size(), wave.start, wave.span

def place(bottom):
    area = window.screen().availableGeometry()
    pos = area.topLeft()
    if bottom:
        pos.setY(area.bottom()-window.frameGeometry().height()-2)
    window.move(pos)
    settled()

for bottom in (False, True):
    place(bottom)
    for mode in (0, 1, 2):
        window.set_wave_height(mode)
        anchor = settled()
        height, video = window.height(), player.height()
        for row in (wave.bar, wave.history):
            if row is wave.bar:
                QTest.mousePress(wave, Qt.LeftButton, pos=QPoint(580,90))
                QTest.mouseMove(wave, QPoint(630,90))
                QTest.mouseRelease(wave, Qt.LeftButton, pos=QPoint(630,90))
            else:
                wave.humps.click()
            assert settled() == anchor and row.isVisible(), (bottom,mode,anchor,settled())
            if bottom:
                assert row.geometry().bottom() < wave.y()
                assert window.height() == height
            else:
                assert row.y() > wave.geometry().bottom()
                assert player.height() == video
        wave.clear()
        assert settled() == anchor
        wave.humps.click()
        assert settled() == anchor and window.height() == height
        assert player.minimumHeight() == 320
place(False)
wave.select((25572,25682))
settled()
window.resize(window.width(), window.height()+15)
user_height = window.height()
wave.clear()
settled()
assert window.height() == user_height
"""
    subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        cwd=Path(__file__).parent,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        check=True,
        timeout=15,
    )

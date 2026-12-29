"""Drive the temporary edit surface with real Qt input and a deterministic clock."""

import os
import subprocess
import sys
from pathlib import Path


def test_playground_session(tmp_path):
    script = """
import sys
from pathlib import Path
from types import SimpleNamespace
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtCore import Signal
from PySide6.QtTest import QTest
import playground, full_take
from take_chapters import TakeSpan
from take_feedback import Feedback
from timeline import Waveform

class Player(QWidget):
    loaded = Signal()
    failed = Signal(str)
    def __init__(self,path,parent):
        super().__init__(parent)
        self.position=0
        self.speed=1
        self.path=str(path)
        def play(url):
            self.engine.path=url
            self.loaded.emit()
        self.engine=SimpleNamespace(path=self.path,pause=True,play=play,duration=8,track_list=[],eof_reached=False)
    def seek(self,t):
        self.position=t
    def change_speed(self,d):
        self.speed+=d*0.5
    def reset_speed(self):
        self.speed=1
    def close_player(self):
        pass

app=QApplication([])
playground.Player=full_take.Player=Player
parent=QWidget()
parent.path=Path(sys.argv[1])/'cut.mp4'
folder=parent.path.parent/'take-001'
folder.mkdir()
(folder/'camera.mov').touch()
(folder/'nocursor.mov').touch()
parent.commands=None
from word_alignment import Word
parent.word_jobs=SimpleNamespace(submit=lambda fn,done:done([Word("Hello",.2,.4,None)],None))
parent.wave_jobs=SimpleNamespace(submit=lambda fn,done:done((8,[]),None))
parent.player=SimpleNamespace(position=1)
parent.wave=Waveform()
parent.wave.takes=[TakeSpan(1,0,4,0,"Human speed"),TakeSpan(1,4,8,4,"AI speed")]
import json
(parent.path.parent/'session.json').write_text(json.dumps({'takes':[
    {'index':1,'label':'maybe'}, {'index':2,'label':'production','durationSec':4},
    {'index':3,'label':'trash'}, {'index':4,'label':'love'}]}))
note=parent.path.parent/'take-002-production'
note.mkdir()
(note/'camera.mov').touch()
(note/'nocursor.mov').touch()
g=playground.Playground(parent)
height=g.picture.height()
g.open()
assert g.isMaximized() and not g.isFullScreen() and g.isModal()
assert g.picture.maximumHeight()==height
g.player.engine.path="superseded"
g.player.loaded.emit()
assert not g.loaded
g.player.engine.path=g.player.path
g.player.loaded.emit()
assert g.loaded
def press(keys):
    for key in keys:
        QTest.keyClicks(g.wave,key)
assert 'Maybe' in g.rows[0][0].text() and not g.extras
assert 'Human speed' in g.rows[0][0].text()
assert 'AI speed' in g.rows[1][0].text()
stripe = 'border-left: 7px solid ' + g.take_colors[1]
assert all(stripe in label.styleSheet() and wave.take_color == g.take_colors[1]
           for label, wave in g.rows)
def pixel(wave, x):
    image = wave.draw_background().toImage()
    scale = image.devicePixelRatio()
    return image.pixelColor(round(x*scale), round(5*scale)).name()
first,second = [wave for _,wave in g.rows]
assert pixel(first,10) == pixel(second,second.width()-10) != '#193934'
assert pixel(first,first.width()-10) == pixel(second,10) != '#171b23'
assert pixel(first,10) != pixel(second,10)
from PySide6.QtCore import Qt
QApplication.processEvents()
QTest.keyClick(g.wave, Qt.Key_C, Qt.ControlModifier | Qt.AltModifier | Qt.ShiftModifier)
assert QApplication.clipboard().text() == "cut.mp4 · 01 Take 001 @ 1.000s", QApplication.clipboard().text()
before=g.pieces
press('q')
assert not g.cursor_button.isChecked() and not g.undo
from cut_sequence import cursorless_path
clean=cursorless_path(parent.path)
clean.parent.mkdir(parents=True)
clean.touch()
press('q')
assert g.cursor_button.isChecked() and g.cursor==1000 and g.piece.hide_cursor
assert str(clean) in g.player.path and 'Cursor off' in g.rows[0][0].text()
press('z')
assert g.cursor==1000 and g.pieces==before and not g.cursor_button.isChecked()
press('g')
assert g.picture.currentWidget() is g.source_player and g.source_player.engine.mute
assert g.source_player.engine.lavfi_complex==full_take.DUAL_PREVIEW
g.source_player.loaded.emit()
assert g.source_player.position==1
press('g')
assert g.picture.currentWidget() is g.player and not g.undo and g.cursor==1000
press('n')
assert list(g.extras)==[2] and not g.extras[2][1].used_range
assert g.directory(2)==note and g.total==8000
g.extras[2][0].click()
popup=g.findChild(full_take.FullTake)
popup.player.loaded.emit()
assert popup.reference_only and not popup.wave.used_range and not popup.player.engine.pause
assert ord('I') not in popup.key_actions
popup.reject()
app.processEvents()
from PySide6.QtCore import Qt
def shifted(key):
    QTest.keyClick(g.wave,key,Qt.KeyboardModifier.ShiftModifier)
press('h')
shifted(Qt.Key.Key_X)
assert list(g.extras)==[2,3,4] and 'Love' in g.extras[4][0].text()
assert g.pieces==before and not g.undo and g.total==8000
press('nh')
shifted(Qt.Key.Key_X)
assert not g.extras
press('t')
assert all(w.words_visible and abs(w.words[0].start-.29)<.001 for _,w in g.rows)
QTest.keyClick(g.wave,Qt.Key.Key_Equal,Qt.KeyboardModifier.ControlModifier)
assert "1.5×" in g.clock.text()
QTest.keyClick(g.wave,Qt.Key.Key_0,Qt.KeyboardModifier.ControlModifier)
assert "1×" in g.clock.text()
from PySide6.QtCore import Qt
def arrow(widget, key, modifier=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(widget,key,modifier | Qt.KeyboardModifier.KeypadModifier)
left,right=Qt.Key.Key_Left,Qt.Key.Key_Right
shift,alt=Qt.KeyboardModifier.ShiftModifier,Qt.KeyboardModifier.AltModifier
arrow(g.wave,right)
assert g.cursor==1033, g.cursor
arrow(g.player,left)
assert g.cursor==1000
arrow(g.wave,right,shift)
assert g.cursor==2000
peaks=([0.0]*250+[0.2]*250)*8
g.wave.set_data(8,peaks)
arrow(g.wave,right,alt)
assert 2400<=g.cursor<=2500
arrow(g.wave,left,alt)
assert 1400<=g.cursor<=1500
g.select(0,3950)
arrow(g.wave,right,shift)
assert g.index==0 and g.cursor==4950 and g.pieces==before and not g.undo
assert g.picture.currentWidget() is g.source_player and g.source_player.position==4.95
g.select(0,1000)
assert g.picture.currentWidget() is g.player
press('s')
assert len(g.rows)==3 and g.index==1
g.select(1,2500)
press('i')
assert g.total==6500
g.follow(1000)
assert g.cursor==2500 and g.index==1
press('b')
assert len(g.rows)==4 and g.index==2
press('kd')
assert g.piece.marks.in_ms==2505 and g.pieces[1].marks.in_ms==2500
press('xy')
assert '00:00.000–00:01.000 then 00:02.500–00:04.000' in app.clipboard().text()
press('z')
assert len(g.pieces)==4
shifted(Qt.Key.Key_Z)
assert len(g.pieces)==3
press('zr')
assert not g.redo
assert g.pieces==g.base
press('f')
f=g.findChild(full_take.FullTake)
f.player.loaded.emit()
f.wave.set_data(8,peaks)
f.player.seek(1)
arrow(f.wave,right,shift)
assert f.player.position==2
arrow(f.wave,left,alt)
assert 1.4<=f.player.position<=1.5
f.player.seek(2.5)
QTest.keyClicks(f.wave,'oc')
assert g.piece.marks.out_ms==2500
# Simulate ordinary navigation and continuous playback in a long stack.
g.change(g.base * 6,0)
app.processEvents()
bar=g.scroll.verticalScrollBar()
bar.setValue(0)
g.jump(1)
assert bar.value()==0
g.follow(32000)
assert bar.value()>0
previous=bar.value()
g.follow(36000)
assert 0 < bar.value()-previous < 130
after=bar.value()
g.follow(32000)
assert bar.value()==after
g.reset()
# The FFmpeg still and audio are covered by cut_sequence_test.
import cut_sequence
cut_sequence.freeze=lambda *args:parent.path
playground.QInputDialog.getInt=lambda *args:(500,True)
press('w')
assert g.total==8500
g.follow(4250)
assert g.index==0 and g.position()==4250 and 'HOLD' in g.clock.text()
g.follow(4500)
assert g.index==1
press('z')
assert g.total==8000
shifted(Qt.Key.Key_Z)
assert g.total==8500
press('zv')
assert not g.redo
g.jump(-1)
shifted(Qt.Key.Key_W)
assert g.piece.hold_next and g.total==8500
g.hold_rows[0].click()
assert g.piece.hold_next
press('w')
assert not g.piece.hold_next and g.total==8500
press('z]')
shifted(Qt.Key.Key_W)
assert 'following' in g.status.text()
press('x')
assert g.total==4000 and not g.piece.hold_next
press('z')
assert g.total==8500 and g.pieces[0].hold_next
press('x')
assert len(g.rows)==1 and 'border-left' not in g.rows[0][0].styleSheet()
assert g.rows[0][1].take_color is None
press('z')
assert all(stripe in label.styleSheet() and wave.take_color == g.take_colors[1]
           for label, wave in g.rows)
from PySide6.QtGui import QKeySequence
app.processEvents()
g.activateWindow()
g.wave.setFocus()
app.processEvents()
QTest.keySequence(g.wave, QKeySequence(QKeySequence.StandardKey.Close))
assert g.closed and not g.isVisible()
app.processEvents()
restored=playground.Playground(parent)
assert restored.pieces==restored.base
restored.reject()
assert not list(parent.path.parent.glob('*.review.*'))
"""
    subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        cwd=Path(__file__).parent,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        check=True,
        timeout=15,
    )

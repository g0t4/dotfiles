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
        self.engine=SimpleNamespace(pause=True,play=lambda _:self.loaded.emit(),duration=8,track_list=[],eof_reached=False)
    def seek(self,t):
        self.position=t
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
parent.wave_jobs=SimpleNamespace(submit=lambda fn,done:done((8,[]),None))
parent.player=SimpleNamespace(position=1)
parent.wave=Waveform()
parent.wave.takes=[TakeSpan(1,0,4,0,""),TakeSpan(1,4,8,4,"")]
import json
(parent.path.parent/'session.json').write_text(json.dumps({'takes':[
    {'index':1,'label':'maybe'}, {'index':2,'label':'production','durationSec':4},
    {'index':3,'label':'trash'}, {'index':4,'label':'love'}]}))
note=parent.path.parent/'take-002-production'
note.mkdir()
(note/'camera.mov').touch()
(note/'nocursor.mov').touch()
g=playground.Playground(parent)
g.open()
g.player.loaded.emit()
def press(keys):
    for key in keys:
        QTest.keyClicks(g.wave,key)
assert 'Maybe' in g.rows[0][0].text() and not g.extras
before=g.pieces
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
QTest.keyClicks(g.wave,'ht')
assert list(g.extras)==[2,3,4] and 'Love' in g.extras[4][0].text()
assert g.pieces==before and not g.undo and g.total==8000
press('nht')
assert not g.extras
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
press('zr')
assert g.pieces==g.base
press('f')
f=g.findChild(full_take.FullTake)
f.player.loaded.emit()
f.player.seek(2.5)
QTest.keyClicks(f.wave,'oc')
assert g.piece.marks.out_ms==2500
g.reject()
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

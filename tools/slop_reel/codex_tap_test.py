import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from codex_tap import pin_thread, queue_tap, target_thread

THREAD = "11111111-1111-4111-a111-111111111111"


def test_target_is_explicit(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CODEX_THREAD_ID", THREAD)
    monkeypatch.delenv("SLOP_REEL_CODEX_THREAD", raising=False)
    with pytest.raises(ValueError, match="Pin"):
        target_thread()
    pin = tmp_path / ".local/state/slop-reel/codex-thread"
    assert pin_thread(THREAD) == THREAD
    with pytest.raises(ValueError):
        pin_thread("")
    assert pin.read_text().strip() == THREAD
    assert target_thread() == THREAD
    monkeypatch.setenv("SLOP_REEL_CODEX_THREAD", "latest")
    with pytest.raises(ValueError, match="UUID"):
        target_thread()


def test_queue_arguments(monkeypatch):
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0, stderr="resume warning")

    monkeypatch.setattr(subprocess, "run", run)
    data = {"file": "a $(whoami)", "note": "keep 'this'\nplease"}
    assert queue_tap(THREAD, data) == "resume warning"
    (args,) = calls
    assert args[:5] == ["codex", "queue", "--thread", THREAD, "--message"]
    assert args[6:] == ["--resume"]
    assert json.loads(args[5].split("\n", 1)[1]) == data


def test_tap_in_review(tmp_path):
    script = r"""
import sys
from pathlib import Path
from types import SimpleNamespace
from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from audio_labels import LabelWaveform
from take_chapters import TakeSpan
import codex_tap
app = QApplication([])
root = Path(sys.argv[1])
path = root / "a.mov"
path.touch()
window = QWidget()
layout = QVBoxLayout(window)
player = SimpleNamespace(engine=SimpleNamespace(pause=False), position=1.25)
wave = LabelWaveform(path, player, root)
wave.set_data(2,[.1]*1000)
wave.takes = [TakeSpan(2,0,1,3,""), TakeSpan(5,1,2,4,"")]
wave.take_starts = [0,1]
jobs, sent, notices = [], [], []
wave.notice.connect(notices.append)
codex_tap.queue_tap = lambda thread,data: sent.append(data)
button = codex_tap.CodexTap(wave, SimpleNamespace(submit=lambda f,done: jobs.append((f,done))))
for w in [wave, wave.bar, button]: layout.addWidget(w)
window.show()
app.processEvents()
def tap(): QTest.keyClick(wave, Qt.Key.Key_F13)
def finish(error=None):
    f, done = jobs.pop()
    done(None if error else f(), error)
    assert button.isEnabled()
assert button.text() == "Just Tap!™ · F13"
assert not button.shortcut.autoRepeat()
tap()
assert len(jobs)==1 and not player.engine.pause
tap()
assert len(jobs)==1
player.position=1.7
finish()
assert sent[-1]["playhead_ms"]==1250 and sent[-1]["takes"]==[5]
wave.select((930,1020))
wave.buttons["B"].click()
wave.note.setText("odd cut")
assert not jobs
button.click()
wave.commit()
assert len(jobs)==1
finish()
assert sent[-1]["takes"]==[2,5] and sent[-1]["note"]=="odd cut"
assert sent[-1]["tags"]==["breath"]
tap()
finish()
assert sent[-1]["origin"]=="saved label"
wave.set_position(1.8)
tap()
finish()
assert sent[-1]["origin"]=="playhead"
wave.select((1200,1200))
tap()
assert not jobs and "Finish" in notices[-1]
wave.select((1200,1300))
tap()
finish(RuntimeError("offline"))
assert "offline" in notices[-1] and wave.selection==(1200,1300)
path.write_bytes(b"changed")
tap()
assert not jobs and "changed" in notices[-1]
"""
    subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        env={
            **os.environ,
            "QT_QPA_PLATFORM": "offscreen",
            "SLOP_REEL_CODEX_THREAD": THREAD,
        },
        cwd=Path(__file__).parent,
        check=True,
    )

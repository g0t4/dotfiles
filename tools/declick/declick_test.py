import os
from pathlib import Path

import numpy as np
import pytest

from declick import RATE, apply, read, scan


def test_clicks_in_silence_are_ignored():
    x = np.zeros(RATE, dtype="f")
    x[RATE // 2] = 0.12
    assert scan(x) == []


def test_preserve_voice_outside_repairs():
    t = np.arange(RATE) / RATE
    voice = (0.12 * np.sin(2 * np.pi * 190 * t)).astype("f")
    recording = voice.copy()
    for start in (17000, 20300, 21700):
        recording[start : start + 48] += (
            0.12 * np.hanning(48) * np.sin(2 * np.pi * 4200 * t[:48])
        )
    groups = scan(recording)
    assert [len(g) for g in groups] == [3]
    assert np.array_equal(apply(recording, []), recording)
    repaired = apply(recording, groups)
    assert np.linalg.norm(repaired - voice) < 0.2 * np.linalg.norm(recording - voice)
    assert np.count_nonzero(repaired != recording) <= 3 * 223


@pytest.mark.skipif(
    "DECLICK_TAKES" not in os.environ, reason="local, private OBS recordings"
)
def test_reviewed_take():
    root = Path(os.environ["DECLICK_TAKES"])

    def take(name):
        return read(root / f"A-take1-{name}.mkv")[0]

    original = take("fucking-click")
    approved = take("repaired-v2")
    groups = scan(original)
    np.testing.assert_allclose(
        [i / RATE for i, _, _ in groups[0]], [21.838, 21.912, 21.9385], atol=0.0005
    )
    for x, n in [(take("repaired"), 2), (approved, 0)]:
        assert sum(21.8 < i / RATE < 22 for g in scan(x) for i, _, _ in g) == n
    assert np.linalg.norm(
        apply(original, groups[:1]) - approved
    ) < 0.2 * np.linalg.norm(original - approved)


def test_raw_obs_preview_only():
    from declick import preview_delay

    tracks = [{"tags": {"title": "simple_aac_recording0"}, "start_time": "0.000000"}]
    assert preview_delay(Path("raw.mkv"), tracks, None) == 133
    assert preview_delay(Path("raw.mkv"), tracks, 0) == 0
    assert preview_delay(Path("shifted.mp4"), tracks, None) == 0
    tracks[0]["start_time"] = "0.133"
    assert preview_delay(Path("delayed.mkv"), tracks, None) == 0


def test_waveform_clicks_play_from_zoomed_position(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    import pyqtgraph as pg
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from scipy.io import wavfile

    import declick

    app = QApplication.instance() or QApplication([])
    x = np.linspace(-0.5, 0.5, 4 * RATE, dtype="f")
    groups = [[(2 * RATE, 1, np.ones(400, dtype="f"))]]
    fixed = apply(x, groups)
    played = []

    def capture(args):
        played.append(wavfile.read(args[1])[1])

    def exercise():
        app.processEvents()
        voice, removed = sorted(
            [w for w in app.allWidgets() if isinstance(w, pg.PlotWidget)],
            key=lambda w: w.y(),
        )
        voice.setXRange(2.247, 2.251, padding=0)
        app.processEvents()
        for graph, modifier, signal in [
            (voice, Qt.NoModifier, x),
            (voice, Qt.ShiftModifier, fixed),
            (removed, Qt.NoModifier, x - fixed),
        ]:
            scene = graph.getViewBox().mapViewToScene(QPointF(2.249, 0))
            point = graph.mapFromScene(scene)
            QTest.mouseClick(graph.viewport(), Qt.LeftButton, modifier, point)
            np.testing.assert_array_equal(played.pop(), signal[2 * RATE - 48 : 3 * RATE])
        voice.window().close()

    monkeypatch.setattr(declick.sp, "Popen", capture)
    monkeypatch.setattr(app, "exec", exercise)
    declick.review(Path("test.wav"), x, [], 0.25, groups, 133)

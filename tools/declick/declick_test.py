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
    from declick import CHECK_THRESHOLD, try_repair

    strong = scan(original, CHECK_THRESHOLD)
    assert len(strong) == 1
    assert not try_repair(original, strong[0], 0)["needsReview"]
    assert not scan(approved, CHECK_THRESHOLD)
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


@pytest.mark.parametrize("active", [0, 1])
def test_check_single_mic_stereo(tmp_path, active):
    from scipy.io.wavfile import write

    mono = np.linspace(-0.2, 0.2, 44100, dtype="f")
    samples = np.zeros((44100, 2), dtype="f")
    samples[:, active] = mono
    write(tmp_path / "mic.wav", 44100, mono)
    write(tmp_path / "stereo.wav", 44100, samples)
    np.testing.assert_allclose(
        read(tmp_path / "stereo.wav")[0], read(tmp_path / "mic.wav")[0], atol=1e-6
    )


def test_trial_repair_and_repeated_failures(tmp_path, capsys):
    import json
    from declick import CHECK_THRESHOLD, check, try_repair

    t = np.arange(RATE) / RATE
    x = (0.12 * np.sin(2 * np.pi * 190 * t)).astype("f")
    for start in (8000, 21000, 34000):
        x[start : start + 48] += (
            0.18 * np.hanning(48) * np.sin(2 * np.pi * 4200 * t[:48])
        )
    original = x.copy()
    groups = scan(x, CHECK_THRESHOLD)
    assert len(groups) == 3
    assert all(not try_repair(x, g, 0)["needsReview"] for g in groups)
    # Leave all three sounds intact to simulate a failed repair.
    noops = [[(i, score, x[i - 200 : i + 200]) for i, score, fix in g] for g in groups]
    check(tmp_path / "nocursor.mov", x, noops, 0.038, CHECK_THRESHOLD)
    report = json.loads((tmp_path / "nocursor.declick.json").read_text())
    assert report["warning"] and "WARN" in capsys.readouterr().out
    assert all(g["residual"] and g["needsReview"] for g in report["groups"])
    assert report["groups"][0]["times"][0] == pytest.approx(
        groups[0][0][0] / RATE + 0.038
    )
    np.testing.assert_array_equal(original, x)


def test_only_warn_about_clusters():
    from declick import warning

    def events(times, uncertain):
        return [{"times": [t], "needsReview": uncertain} for t in times]

    assert not warning(events([0, 1, 61, 62], True))
    assert warning(events([121, 61, 70], True))
    assert not warning(events(range(9), False))
    assert warning(events(range(10), False))

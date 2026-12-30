import json

import numpy as np
import pytest
from scipy.io.wavfile import write

from declick import probe
from levels import channel_levels, measure_track


def test_snap_rails_and_one_empty_channel(tmp_path):
    path = tmp_path / "take.wav"
    x = np.zeros((44100, 2), dtype=np.int16)
    x[4410, 0] = 22000
    x[8820, 0] = -32768
    write(path, 44100, x)
    _, track = probe(path)
    track["start_time"] = "0.085"
    levels = measure_track(path, track)
    json.dumps(levels, allow_nan=False)
    left, right = levels["channels"]
    assert right["peakDbfs"] is None and right["peakTimeSec"] is None
    assert left["peakTimeSec"] == pytest.approx(0.285)
    assert left["transients"][1]["timeSec"] == pytest.approx(0.185)
    assert left["pcm16Rails"]["samples"] == 1
    assert not levels["warnings"]
    x[13230:13234, 1] = 32767
    write(path, 44100, x)
    levels = measure_track(path, track)
    assert levels["channels"][1]["pcm16Rails"]["longestRun"] == 4
    assert levels["warnings"] == ["channel 2 reached full scale at 0.385s"]


def test_change_requires_adjacent_active_windows():
    loud = np.full(2000, 0.2)
    quiet = loud * 0.25
    assert channel_levels(np.r_[loud, quiet], 1000, 1, False)["levelChanges"] == [
        {"timeSec": 3, "deltaDb": -12.04}
    ]
    assert not channel_levels(np.r_[loud, quiet * 0, quiet], 1000, 1, False)[
        "levelChanges"
    ]
    single = channel_levels(np.ones(8), 44100, 0, False)
    assert single["activeRmsDbfs"] is None and single["pcm16Rails"] is None

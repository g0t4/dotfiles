from types import SimpleNamespace

import pytest

from take_navigation import burst_starts, destination


def test_ignore_click_and_bridge_short_pauses():
    quiet = [0.001] * 150
    voice = [0.03] * 50
    peaks = quiet + voice + quiet[:100] + voice + quiet + [1.0] + quiet[1:] + voice
    assert burst_starts(peaks) == [240, 1240]
    assert burst_starts(voice + quiet) == [0]
    assert burst_starts(quiet) == []


def test_skip_same_burst_when_video_position_rounds_and_reload_peaks():
    wave = SimpleNamespace(duration=2, peaks=([0] * 250 + [0.2] * 250) * 2)
    assert destination(wave, 420, "burst", 1) == 1440
    assert destination(wave, 1460, "burst", -1) == 440
    with pytest.raises(ValueError, match="earlier"):
        destination(wave, 440, "burst", -1)
    wave.peaks = [0] * 1000
    with pytest.raises(ValueError, match="later"):
        destination(wave, 0, "burst", 1)
    assert destination(wave, 0, "frame", -1) == 0
    assert destination(wave, 1500, "second", 1) == 2000

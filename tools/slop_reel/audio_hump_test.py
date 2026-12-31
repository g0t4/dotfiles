"""Click-to-select around a sound on the native 2 ms waveform."""

from audio_hump import hump_at


def test_hump_is_local_and_independent_of_gain():
    for gain in [0.5, 0.0001]:
        peaks = (
            [0.0] * 300
            + [gain] * 70
            + [0.8 * gain] * 10
            + [gain] * 70
            + [0.0] * 30
            + [gain * 2] * 110
            + [0.0] * 410
        )
        for t in [0.68, 0.75, 0.82]:
            lo, hi = hump_at(peaks, t, 2)
            assert 570 <= lo <= 610 and 890 <= hi <= 930
        lo, hi = hump_at(peaks, 1.06, 2)
        assert 930 <= lo <= 970 and 1170 <= hi <= 1210


def test_flat_regions_and_outside_audio_are_not_selectable():
    for peaks in [[], [0.0] * 500, [0.3] * 500, [0.3] * 5000]:
        assert hump_at(peaks, 0.5, 1) is None
        assert hump_at(peaks, -0.1, 1) is None
        assert hump_at(peaks, 1, 1) is None


def test_sound_at_file_edge_and_duration_clamp():
    peaks = [0.2] * 80 + [0.0] * 340 + [0.2] * 80
    assert hump_at(peaks, 0, 1)[0] == 0
    assert hump_at(peaks, 0.98, 0.997)[1] == 997

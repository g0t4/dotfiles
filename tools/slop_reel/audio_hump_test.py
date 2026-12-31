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


def test_keyboard_navigation_skips_silence_and_reverses_at_same_boundaries():
    from audio_hump import adjacent_hump

    peaks = [0.2] * 80 + [0.0] * 3900 + [0.3] * 100 + [0.0] * 840 + [0.2] * 80
    first = adjacent_hump(peaks, 0, 10, 1)
    middle = adjacent_hump(peaks, first[1] / 1000, 10, 1)
    last = adjacent_hump(peaks, middle[1] / 1000, 10, 1)
    assert first[0] == 0 and middle[0] < 8000 < middle[1] and last[1] == 10000
    assert adjacent_hump(peaks, last[1] / 1000, 10, 1) is None
    assert adjacent_hump(peaks, last[0] / 1000, 10, -1) == middle
    assert adjacent_hump(peaks, middle[0] / 1000, 10, -1) == first
    assert adjacent_hump(peaks, 0, 10, -1) is None
    assert adjacent_hump([0.1] * 8000, 14, 16, -1) is None
    assert adjacent_hump([], 0, 1, 1) is None

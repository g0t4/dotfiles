"""Capture-aligned waveform for camera take inspection."""

import struct
import wave

from media import waveform


def test_mixpre_uses_left_channel_and_adds_camera_delay(tmp_path):
    source = tmp_path / "mic.wav"
    with wave.open(str(source), "wb") as f:
        f.setparams((2, 2, 48000, 0, "NONE", ""))
        f.writeframes(struct.pack("<hh", 16384, -16384) * 4800)
    _, peaks = waveform(source, mic_delay_ms=90)
    assert list(peaks[:45]) == [0] * 45
    assert list(peaks[45:]) == [0.5] * 50

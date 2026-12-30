"""Loudness time alignment, gating and fixed reference behavior."""

import subprocess

import pytest

from commands import Commands
from loudness import measure_levels, summarize


def test_windows_centered_and_outliers_require_a_second():
    # Ten complete short-term windows with centers starting at 1.5 s.
    loud = (-16, -16, -16)
    quiet = (-31, -31, -22)
    levels = summarize([loud] * 39 + [quiet] * 10)
    assert levels.at(0) == (None, None)
    assert levels.at(0.1) == (None, None)
    assert levels.at(0.2) == (-16, None)
    assert levels.at(1.4) == (-16, None)
    assert levels.at(1.5) == (-16, -16)
    assert levels.at(4.9) == (None, None)
    assert levels.flags == ((1.5, 2.5, "Loud"), (2.5, 3.5, "Quiet"))
    assert summarize([loud] * 38).flags == ()
    assert summarize([(-22, -19, -22)] * 100).flags == ()


def test_silence_and_sparse_gaps():
    levels = summarize([(-120, -120, -70)] * 100)
    assert levels.integrated is None and levels.active_mean is None
    assert levels.flags == ()
    levels = summarize([(-60, -35, -28)] * 75 + [(-19, -28, -19)] * 12)
    assert levels.flags == ()
    assert levels.active_mean == pytest.approx(-19)


def test_mono_and_duplicated_stereo_agree(tmp_path):
    readings = []
    for channels in (1, 2):
        path = tmp_path / f"{channels} test.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=f=1000:d=5",
                "-af",
                "anull" if channels == 1 else "pan=stereo|c0=c0|c1=c0",
                str(path),
            ],
            check=True,
        )
        levels = measure_levels(path, Commands())
        assert len(levels.short) == 50
        assert levels.integrated == pytest.approx(-21.1, abs=0.2)
        assert levels.at(2)[1] == pytest.approx(levels.integrated, abs=0.1)
        readings.append(levels)
    assert readings[0] == readings[1]

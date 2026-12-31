"""Exercise the _1 padding warnings with real FFmpeg sample boundaries."""

import shutil
import subprocess
import wave
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("video-editing-1-check-audio.zsh")
pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("zsh")),
    reason="Audio checks require FFmpeg and Zsh",
)


@pytest.mark.parametrize(
    "opening_ms, pause_ms, closing_ms, expected",
    [
        (0, 570, 570, ["@start"]),  # A later pause cannot replace the opening.
        (300, 570, 570, ["@start"]),
        (499, 0, 500, ["@start"]),
        (500, 0, 499, ["@end"]),
        (501, 0, 501, []),
        (570, 570, 570, []),
        (1300, 0, 1300, []),
        (1301, 0, 1301, ["@start", "@end"]),
    ],
)
def test_padding(tmp_path, opening_ms, pause_ms, closing_ms, expected):
    clip = tmp_path / "padding check.wav"
    silence = bytes(48 * 2)  # 1 ms of 48 kHz mono PCM
    sound = b"\x00\x10" * 24 + b"\x00\xf0" * 24
    with wave.open(str(clip), "wb") as audio:
        audio.setparams((1, 2, 48000, 0, "NONE", ""))
        audio.writeframes(
            silence * opening_ms
            + sound * 350
            + silence * pause_ms
            + sound * 3000
            + silence * closing_ms
        )

    output = subprocess.check_output(
        [
            "zsh",
            "-f",
            "-c",
            """
            log_blue() { :; }
            log_error() { print -r -- "WARN $1"; }
            source "$1" || exit 1
            video_editing_1_check_audio "$2"
            """,
            "test",
            str(SCRIPT),
            str(clip),
        ],
        text=True,
    )
    assert [
        line.split()[1] for line in output.splitlines() if line.startswith("WARN ")
    ] == expected

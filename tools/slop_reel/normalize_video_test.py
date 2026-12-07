"""Verify shared trimming and zero-start timestamps through the encoder."""

import subprocess

import pytest

from normalize_video import frame_pts, normalize, probe, validate


def test_shared_trim_preserves_audio_samples(tmp_path):
    source = tmp_path / "offset.mov"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=black:s=64x64:r=10:d=1",
            "-itsoffset",
            "0.25",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=711:sample_rate=48000:d=0.7",
            "-c:v",
            "libx264",
            "-c:a",
            "pcm_s16le",
            str(source),
        ],
        check=True,
    )
    target = tmp_path / "normalized.mp4"
    before = source.read_bytes()

    origin, _ = normalize(source, target)
    assert origin == pytest.approx(0.3)
    assert frame_pts(target, "v:0") == frame_pts(target, "a:0") == 0
    assert validate(target) > 0

    def pcm(path):
        return subprocess.check_output(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-i",
                str(path),
                "-map",
                "0:a:0",
                "-f",
                "s16le",
                "pipe:1",
            ]
        )

    # Audio originally started at 0.25s, so the shared cut removes 2,400 samples.
    assert pcm(target) == pcm(source)[2400 * 2 :]
    with pytest.raises(FileExistsError):
        normalize(source, target)
    assert source.read_bytes() == before


def test_silent_video_normalizes_without_adding_audio(tmp_path):
    source = tmp_path / "silent.mkv"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=black:s=64x64:r=10:d=1",
            "-vf",
            "setpts=PTS+0.4/TB",
            "-c:v",
            "ffv1",
            str(source),
        ],
        check=True,
    )
    target = tmp_path / "normalized.mp4"
    origin, _ = normalize(source, target)
    assert origin == pytest.approx(0.4)
    assert frame_pts(target, "v:0") == 0
    assert [s["codec_type"] for s in probe(target, "-show_streams")["streams"]] == [
        "video"
    ]

import json
import subprocess

import pytest

from review_highlights import TAG, Highlight, embed, load_highlights, metadata_args
from take_chapters import write_chapters


def test_tag_roundtrip_and_validation():
    marks = [Highlight(2, 2, "B"), Highlight(1, 1.01, "A · click")]
    tag = metadata_args(marks, 3)[1].split("=", 1)[1]
    assert load_highlights({TAG: tag}, 3) == tuple(reversed(marks))
    for invalid in (None, [], "{", '{"version":1,"marks":[null]}', '{"version":2}'):
        assert load_highlights({TAG: invalid}, 3) == ()
    for bad in (
        Highlight(1, 0, "x"),
        Highlight(0, 1, " "),
        Highlight(3, 3, "x"),
        Highlight(-1, 2, "x"),
        Highlight(float("nan"), 1, "x"),
    ):
        with pytest.raises(ValueError):
            metadata_args([bad], 3)


def test_marks_preserve_review(tmp_path):
    original = tmp_path / "source.mp4"
    comp = tmp_path / "comp.mp4"
    output = tmp_path / "review.mp4"
    session = tmp_path / "session.json"
    session.write_text('{"takes":[{"index":1,"label":"love","durationSec":2}]}')
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=s=160x90:r=30:d=1",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=1",
            original,
        ],
        check=True,
    )
    write_chapters(
        original, [{"start": 0, "take": 1, "source": 0.2}], comp, session=session
    )
    marks = [Highlight(0.15, 0.18, "A · onset"), Highlight(0.6, 0.6, "Cut")]
    embed(comp, output, marks)
    with pytest.raises(FileExistsError):
        embed(comp, output, marks)

    def probe(path):
        return json.loads(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_chapters",
                    "-show_format",
                    "-of",
                    "json",
                    path,
                ]
            )
        )

    before, after = probe(comp), probe(output)
    assert before["chapters"] == after["chapters"]
    tags = after["format"]["tags"]
    assert tags["slop_reel_takes"] == before["format"]["tags"]["slop_reel_takes"]
    assert load_highlights(tags, 1) == tuple(marks)

    def streams(path):
        return subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                path,
                "-map",
                "0:v",
                "-map",
                "0:a",
                "-c",
                "copy",
                "-f",
                "streamhash",
                "-",
            ]
        )

    assert streams(comp) == streams(output)

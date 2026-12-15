"""Take metadata survives the real MP4 muxer and maps back to source time."""

import json
import subprocess

import pytest

from take_chapters import TakeSpan, read_spans, write_chapters


def test_read_spans_respects_unrelated_chapters():
    chapters = [
        {"time": 0, "title": "Introduction"},
        {"time": 1.5, "title": "Take 007 @ 01:02:03.125"},
        {"time": 3, "title": "Title slide"},
        {"time": 4, "title": "Take 007 @ 00:09.000 · Back to the demo"},
    ]
    first, last = read_spans(chapters, 5)
    assert first == TakeSpan(7, 1.5, 3, 3723.125, "")
    assert first.reference(2) == "Take 007 @ 01:02:03.625 · Edit 00:02.000"
    assert last == TakeSpan(7, 4, 5, 9, "Back to the demo")
    assert read_spans([{"time": 0, "title": "Take 2"}], 1) == []


@pytest.fixture
def video(tmp_path):
    path = tmp_path / "original.mp4"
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
            "sine=d=1",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            path,
        ],
        check=True,
    )
    return path


def test_remux_repeated_take_and_keep_media(video, tmp_path):
    dest = tmp_path / "review.mp4"
    title = "Café #1; a=b"
    cuts = [
        {"start": 0, "take": 3, "source": 1.5, "title": title},
        {"start": 14 / 30, "take": 3, "source": 25 / 30},
    ]
    write_chapters(video, cuts, dest)
    info = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_chapters", "-of", "json", dest]
        )
    )
    chapters = [
        {"time": float(c["start_time"]), "title": c["tags"]["title"]}
        for c in info["chapters"]
    ]
    assert read_spans(chapters, 1) == [
        TakeSpan(3, 0, 0.467, 1.5, title),
        TakeSpan(3, 0.467, 1, 0.833, ""),
    ]

    def hashes(path):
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

    assert hashes(video) == hashes(dest)
    with pytest.raises(FileExistsError):
        write_chapters(video, cuts, dest)


def test_reject_bad_cut_map_before_writing(video, tmp_path):
    dest = tmp_path / "review.mp4"
    cut = {"take": 1, "source": 0, "start": 0}
    for invalid in (
        [],
        [cut, cut],
        [dict(cut, start=1)],
        [dict(cut, source=-0.1)],
        [dict(cut, take=0)],
    ):
        with pytest.raises(ValueError):
            write_chapters(video, invalid, dest)
        assert not dest.exists()


def test_private_catalog_keeps_packets_chapters_and_minimal_labels(video, tmp_path):
    from take_catalog import TAG, embed, load_catalog

    session = tmp_path / "session.json"
    session.write_text(
        json.dumps(
            {
                "takes": [
                    {
                        "index": 1,
                        "label": "love",
                        "durationSec": 3.1,
                        "dir": "private-path",
                        "startedAt": "private-date",
                    },
                    {"index": 2, "label": "production", "durationSec": 5},
                ]
            }
        )
    )
    direct = tmp_path / "direct.mp4"
    cuts = [{"start": 0, "take": 1, "source": 0.5}]
    write_chapters(video, cuts, direct, session=session)
    copy = tmp_path / "copy.mp4"
    embed(direct, session, copy)

    def inspect(path):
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

    def hashes(path):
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

    session.unlink()
    for path in (direct, copy):
        info = inspect(path)
        assert hashes(path) == hashes(video)
        assert len(info["chapters"]) == 1
        assert info["chapters"] == inspect(direct)["chapters"]
        tags = info["format"]["tags"]
        assert "private" not in tags[TAG]
        catalog = load_catalog(tags, tmp_path)
        assert catalog[1].label == "Love" and catalog[2].label == "Notes"
    with pytest.raises(FileExistsError):
        embed(direct, session, copy)

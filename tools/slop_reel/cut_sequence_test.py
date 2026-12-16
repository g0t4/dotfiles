from dataclasses import replace

import pytest

from cut_sequence import Piece, handoff, playlist
from take_chapters import TakeSpan
from take_feedback import Feedback


def test_repeated_take_and_copy_only_changes(tmp_path):
    a = TakeSpan(28, 0, 10, 1, "First")
    b = TakeSpan(28, 10, 20, 14, "Second")
    left, right = Piece.from_span(b).split(18000)
    right = replace(right, marks=Feedback(19000, 24000))
    pieces = (Piece.from_span(a), left, right, right)
    changes = handoff("v04.mp4", (a, b), pieces)
    assert "edit 00:00.000" not in changes
    assert "edit 00:10.000" in changes
    assert (
        "00:14.000–00:18.000 then 00:19.000–00:24.000 then 00:19.000–00:24.000"
        in changes
    )
    assert "→ remove" in handoff("v04.mp4", (a, b), pieces[:1])
    path = tmp_path / "café; edit, one.mp4"
    edl, raw = playlist(path, pieces, None, 90)
    assert not raw
    assert edl.count(f"%{len(str(path).encode())}%{path}") == 4
    assert edl.endswith(",15.000,5.000")
    with pytest.raises(ValueError):
        left.split(18000)


def test_extended_range_requires_source_and_offsets_mic(tmp_path):
    piece = Piece(TakeSpan(8, 0, 5, 1, ""), Feedback(300, 5800))
    src = tmp_path / "nocursor.mov"
    with pytest.raises(ValueError):
        playlist("comp.mp4", [piece], lambda n: src, 90)
    src.touch()
    edl, raw = playlist("comp.mp4", [piece], lambda n: src, 90)
    assert raw and ",0.300,0.700;" in edl
    assert "comp.mp4,0.000,4.800;!new_stream;" in edl
    assert edl.endswith(",0.210,5.500")


def test_frame_overlap_only_and_handle_disjoint_extensions(tmp_path):
    raw = tmp_path / "screen.mov"
    raw.touch()
    span = TakeSpan(15, 3, 7, 6.2, "")
    for marks, expected in [
        (Feedback(6100, 10300), ["6.100,0.100", "3.000,4.000", "10.200,0.100"]),
        (Feedback(1000, 2000), ["1.000,1.000"]),
        (Feedback(11000, 13000), ["11.000,2.000"]),
    ]:
        edl, extended = playlist("edit.mp4", [Piece(span, marks)], lambda n: raw, 90)
        video, audio = edl.split(";!new_stream;")
        assert extended and ";" not in audio
        assert [
            entry.split(".mp4," if ".mp4," in entry else ".mov,")[1]
            for entry in video.split(";")
        ] == expected


def test_hold_last_frame_with_rounded_out_and_silent_stereo(tmp_path):
    import subprocess

    path = tmp_path / "edit.mp4"
    # Frame 8 starts at 266.667ms. A 267ms chapter mark belongs to frame 7
    # on the outgoing side of the cut.
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=black:s=160x90:r=30:d=1,drawbox=color=white:t=fill:enable='gte(n,8)'",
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
    span = TakeSpan(1, 0, 0.267, 1, "")
    piece = replace(Piece.from_span(span), hold_ms=500)
    edl, raw = playlist(path, [piece], None, 90, tmp_path)
    assert not raw and edl.endswith(",0.000,0.500")
    pause = next(tmp_path.glob("*-500.mp4"))

    def decode(*args):
        return subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", pause, *args, "-"]
        )

    frames = decode("-pix_fmt", "gray", "-f", "rawvideo")
    assert len(frames) >= 160 * 90 * 15 and max(frames) < 5
    audio = decode("-f", "s16le")
    assert len(audio) >= 44100 * 2 and not any(audio)
    assert "silent freeze 500 ms" in handoff("demo", [span], [piece])
    left, right = piece.split(1100)
    assert left.hold_ms == 0 and right.hold_ms == 500

    # Same rounded boundary and duration, but now the incoming white frame.
    reverse = replace(piece, hold_next=True)
    incoming = Piece.from_span(TakeSpan(2, 0.267, 1, 5, ""))
    edl, raw = playlist(path, [reverse, incoming], None, 90, tmp_path)
    assert not raw
    pause = next(p for p in tmp_path.glob("*-500.mp4") if str(p) in edl)
    frames = decode("-pix_fmt", "gray", "-f", "rawvideo")
    assert len(frames) >= 160 * 90 * 15 and min(frames) > 250
    assert not any(decode("-f", "s16le"))
    assert "first frame of next selection" in handoff(
        "demo", [span], [reverse, incoming]
    )
    left, right = reverse.split(1100)
    assert not left.hold_next and right.hold_next
    with pytest.raises(ValueError, match="following"):
        playlist(path, [reverse], None, 90, tmp_path)


def test_reverse_hold_tracks_following_trim_and_raw_extension(tmp_path, monkeypatch):
    path = tmp_path / "edit.mp4"
    raw = tmp_path / "take-002.mov"
    raw.touch()
    calls = []

    def freeze(directory, source, boundary, duration, incoming):
        calls.append((source, boundary, incoming))
        return tmp_path / "hold.mp4"

    monkeypatch.setattr("cut_sequence.freeze", freeze)
    first = replace(
        Piece.from_span(TakeSpan(1, 0, 1, 0, "")), hold_ms=400, hold_next=True
    )
    second = Piece(TakeSpan(2, 1, 3, 5, ""), Feedback(5300, 6900))
    for row in [second, replace(second, marks=Feedback(4500, 6900))]:
        playlist(path, [first, row], lambda n: raw, 90, tmp_path)
    assert calls == [(path, 1300, True), (raw, 4500, True)]


def test_split_can_hide_pointer_on_one_range_including_reverse_hold(
    tmp_path, monkeypatch
):
    from cut_sequence import cursorless_path

    path = tmp_path / "framed.mp4"
    span = TakeSpan(2, 0, 5, 3, "")
    hidden = replace(Piece.from_span(span), hide_cursor=True)
    left, right = hidden.split(5000)
    assert left.hide_cursor and right.hide_cursor
    left = replace(left, hide_cursor=False, hold_ms=300, hold_next=True)
    pieces = (left, right)
    with pytest.raises(ValueError, match="cursor-free"):
        playlist(path, pieces, None, 90, tmp_path)
    clean = cursorless_path(path)
    clean.parent.mkdir(parents=True)
    clean.touch()

    def freeze(directory, source, boundary, duration, incoming):
        assert source == clean and boundary == 2000
        return tmp_path / "pause.mp4"

    monkeypatch.setattr("cut_sequence.freeze", freeze)
    edl, raw = playlist(path, pieces, None, 90, tmp_path)
    assert not raw and f"{path},0.000,2.000" in edl and f"{clean},2.000,3.000" in edl
    text = handoff("demo", [span], pieces)
    assert text.count("[hide cursor]") == 1 and text.endswith("00:08.000 [hide cursor]")


def test_rendered_reverse_hold_keeps_click_separate_from_silence(tmp_path):
    from take_chapters import read_spans

    title = "Take 030 @ 00:15.495 · Click [hold-next=1000ms]"
    chapters = [
        {"time": 147.411, "title": title},
        {"time": 148.716, "title": "Take 030 @ 00:29.033"},
    ]
    spans = read_spans(chapters, 155.283)
    assert spans[0].chapter_title() == title
    click, result = map(Piece.from_span, spans)
    assert click.marks == Feedback(15495, 15800)
    assert click.hold_next and click.hold_ms == 1000
    assert "→" not in handoff("v11.mp4", spans, (click, result))
    edl, raw = playlist(tmp_path / "v11.mp4", (click, result), None, 90)
    assert not raw and ",147.716,1.000" in edl
    assert not read_spans(chapters[:1], 148.716)[0].hold_next_ms


def test_approval_only_copies_one_range():
    span = TakeSpan(7, 0, 10, 1, "Publish")
    approved = Piece(span, Feedback(1000, 11000, True))
    text = handoff("v05.mp4", [span], [approved])
    assert text.endswith(" · 00:01.000–00:11.000 · as is ✓")
    assert "→" not in text
    for edit in (
        replace(approved, hide_cursor=True),
        replace(approved, hold_ms=600),
        replace(approved, marks=Feedback(1100, 11000, True)),
    ):
        text = handoff("v05.mp4", [span], [edit])
        assert "→" in text and "as is" not in text

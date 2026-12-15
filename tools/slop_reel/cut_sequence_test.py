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
    assert raw and ",0.300,5.500;!new_stream;" in edl
    assert edl.endswith(",0.210,5.500")

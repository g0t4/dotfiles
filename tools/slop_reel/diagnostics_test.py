from types import SimpleNamespace

from changes import Change
from diagnostics import (
    Diagnostic,
    cache_path,
    edge_silence_diagnostics,
    parse_black_frames,
    parse_silences,
    scan,
    silence_diagnostics,
)


def test_parse_black_frames():
    output = """[Parsed_blackframe_0] frame:42 pblack:99 pts:1
[Parsed_blackframe_0] frame:  77 pblack:100 pts:2
"""
    assert parse_black_frames(output) == [
        Diagnostic("warning", 42, "Black frame (99% black)"),
        Diagnostic("warning", 77, "Black frame (100% black)"),
    ]


def test_scan_is_cached_by_file_identity(tmp_path):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")

    class Commands:
        calls = 0

        def spawn(self, command, **kwargs):
            self.calls += 1
            return SimpleNamespace(
                communicate=lambda: (None, "frame:1 pblack:100"),
                returncode=0,
                poll=lambda: 0,
            )

        def release(self, process):
            pass

    commands = Commands()
    assert (
        scan(video, [0.0, 0.1], [], commands, tmp_path / "cache")[
            0
        ].absolute_frame_number
        == 1
    )
    assert (
        scan(video, [0.0, 0.1], [], commands, tmp_path / "cache")[
            0
        ].absolute_frame_number
        == 1
    )
    assert commands.calls == 1
    old = cache_path(video, tmp_path / "cache")
    video.write_bytes(b"changed")
    assert cache_path(video, tmp_path / "cache") != old


def test_long_silence_requires_minimal_picture_movement():
    output = "silence_start: 1.0\nsilence_end: 4.5 | silence_duration: 3.5"
    times = [index / 10 for index in range(60)]
    assert parse_silences(output, times[-1]) == [(1.0, 4.5)]
    warning = silence_diagnostics(output, times, [])
    assert warning == [
        Diagnostic(
            "warning",
            10,
            "Silence with minimal picture movement (3.5s)",
            detector="silence-minimal-movement",
            start=1.0,
            end=4.5,
        )
    ]
    movement = [Change(index, index / 10, 0.1, 0.1) for index in range(10, 46)]
    assert silence_diagnostics(output, times, movement) == []


def test_two_seconds_is_not_concerning_and_eof_silence_is_closed():
    assert silence_diagnostics(
        "silence_start: 1\nsilence_end: 3", [0, 1, 2, 3, 4], []
    ) == []
    assert parse_silences("silence_start: 1.5", 5.0) == [(1.5, 5.0)]


def test_edge_silence_caps_allow_half_to_one_point_two_seconds():
    times = [index / 10 for index in range(100)]
    acceptable = """silence_start: 0
silence_end: 0.5
silence_start: 8.8
silence_end: 10.0
"""
    assert edge_silence_diagnostics(acceptable, times) == []


def test_edge_silence_caps_flag_short_and_long_edges():
    times = [index / 10 for index in range(100)]
    output = """silence_start: 0
silence_end: 0.4
silence_start: 8.7
silence_end: 10.0
"""
    warnings = edge_silence_diagnostics(output, times)
    assert [item.detector for item in warnings] == [
        "opening-silence-cap",
        "closing-silence-cap",
    ]
    assert "too short (0.40s" in warnings[0].message
    assert "too long (1.30s" in warnings[1].message


def test_missing_edge_silence_is_a_zero_length_warning():
    warnings = edge_silence_diagnostics("", [0.0, 0.1, 0.2])
    assert len(warnings) == 2
    assert all("too short (0.00s" in warning.message for warning in warnings)

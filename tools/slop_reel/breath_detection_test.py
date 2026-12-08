from breath_detection import Breath, breath_intervals, detect_breaths


def test_intervals_use_timeline_clock_and_clip_last_frame():
    scores = [0.0] * 4 + [0.5] * 5 + [0.0] + [0.3] * 4 + [0.0] + [0.8] * 5

    assert list(breath_intervals(scores, 0.195)) == [
        Breath(0.04, 0.09, 0.5),
        Breath(0.15, 0.195, 0.8),
    ]


def test_detection_caches_intervals_for_the_same_source(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    video = tmp_path / "clip.mp4"
    video.touch()

    class Commands:
        def __init__(self):
            self.calls = []

        def output(self, command, **kwargs):
            self.calls.append(command[0])
            return {
                "ffprobe": b"1\n",
                "ffmpeg": b"",
                "uv": b"[[0.1, 0.4, 0.8]]",
            }[command[0]]

    commands = Commands()
    expected = (Breath(0.1, 0.4, 0.8),)
    assert detect_breaths(video, commands) == expected
    assert detect_breaths(video, commands) == expected
    assert commands.calls == ["ffprobe", "ffmpeg", "uv"]
    video.write_bytes(b"changed")
    assert detect_breaths(video, commands) == expected
    assert commands.calls == ["ffprobe", "ffmpeg", "uv"] * 2

import json
from pathlib import Path

import pytest

from word_alignment import align_words


@pytest.mark.parametrize("failure", [None, "disconnect", "bad-json", "local"])
def test_gpu_and_cpu_share_word_cache(tmp_path, monkeypatch, failure):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setenv("SLOP_REEL_WHISPERX_LOCAL", "1" if failure == "local" else "0")
    monkeypatch.setenv("SLOP_REEL_WHISPERX_MODEL", "small.en")
    client = tmp_path / ".local/bin/whisperx-gpu"
    client.parent.mkdir(parents=True)
    client.touch()
    video = tmp_path / "take.mov"
    video.touch()
    calls = []
    data = json.dumps(
        {"segments": [], "word_segments": [{"word": "test", "start": 0, "end": 1}]}
    )

    class Commands:
        stopped = False

        def output(self, cmd, **kwargs):
            calls.append(Path(cmd[0]).name)
            if cmd[0] == "ffmpeg":
                Path(cmd[-1]).touch()
            elif cmd[0] == "uvx":
                Path(cmd[4]).with_suffix(".json").write_text(data)
            elif failure == "disconnect":
                raise RuntimeError("offline")
            else:
                return b"{}" if failure else data.encode()

    assert align_words(video, Commands())[0].text == "test"
    assert align_words(video, Commands())[0].end == 1
    assert calls.count("ffmpeg") == 1
    assert ("uvx" in calls) == bool(failure)
    assert ("whisperx-gpu" in calls) == (failure != "local")
    monkeypatch.setenv("SLOP_REEL_WHISPERX_MODEL", "large-v3")
    align_words(video, Commands())
    assert calls.count("ffmpeg") == 2

import json

import pytest

from playlist import consume


def test_consumes_versioned_playlist_and_removes_envelope(tmp_path):
    videos = [tmp_path / "one.mp4", tmp_path / 'two "take".mov']
    manifest = tmp_path / "batch.slop-reel-playlist"
    manifest.write_text(json.dumps({"version": 1, "paths": list(map(str, videos))}))
    assert consume(manifest) == videos
    assert not manifest.exists()


def test_invalid_playlist_is_preserved_for_diagnosis(tmp_path):
    manifest = tmp_path / "bad.slop-reel-playlist"
    manifest.write_text(json.dumps({"version": 99, "paths": ["video.mp4"]}))
    with pytest.raises(ValueError, match="version"):
        consume(manifest)
    assert manifest.exists()

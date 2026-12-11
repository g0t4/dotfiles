import json

from media_metadata import source_key, take_review


def test_reads_shared_take_review_and_ignores_changed_source(tmp_path):
    video = tmp_path / "take.mp4"
    video.write_bytes(b"one")
    root = tmp_path / "metadata"
    record = root / source_key(video) / "take-review-v1.json"
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({"status": "scrap", "confidence": 0.9}))
    assert take_review(video, root)["status"] == "scrap"
    video.write_bytes(b"changed")
    assert take_review(video, root) is None

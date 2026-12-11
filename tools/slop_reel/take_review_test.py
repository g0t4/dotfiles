import json

from take_review import TakeReview, cache_path, classify, review


def test_classifier_is_conservative_and_structured():
    calls = []

    def requester(base_url, route, payload=None):
        calls.append((route, payload))
        if route == "models":
            return {"data": [{"id": "fixture-model"}]}
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "status": "scrap",
                                "confidence": 0.94,
                                "reason": "The speaker explicitly rejects the take.",
                                "evidence": "nuke this take",
                            }
                        )
                    }
                }
            ]
        }

    result = classify("[1–2s] nuke this take", requester)
    assert result == TakeReview(
        "scrap",
        0.94,
        "The speaker explicitly rejects the take.",
        "nuke this take",
        "fixture-model",
    )
    assert "Complaints, mistakes, restarts" in calls[-1][1]["messages"][0]["content"]


def test_review_uses_its_separate_cache(monkeypatch, tmp_path):
    video = tmp_path / "take.mp4"
    video.write_bytes(b"video")
    transcript = tmp_path / "words.json"
    transcript.write_text(
        json.dumps({"segments": [{"start": 0, "end": 1, "text": "scrap it"}]})
    )
    monkeypatch.setattr("take_review.aligned_transcript", lambda path, commands: transcript)
    monkeypatch.setattr(
        "take_review.classify",
        lambda text, requester: TakeReview("scrap", 1, "Explicit.", "scrap it", "m"),
    )
    first = review(video, object(), tmp_path / "take-cache")
    monkeypatch.setattr("take_review.classify", lambda *args: (_ for _ in ()).throw(AssertionError()))
    assert review(video, object(), tmp_path / "take-cache") == first
    assert cache_path(video, tmp_path / "take-cache").is_file()

import json

import pytest

from take_chapters import TakeSpan
from take_feedback import Feedback, Reviews


def test_nudge_limits_and_approval():
    item = Feedback(0, 10, True)
    assert item.nudge("in", -10, 0.01) == item
    assert item.nudge("out", 10, 0.01) == item
    assert item.nudge("in", 10, 1) == Feedback(9, 10)
    assert item.nudge("out", -10, 1) == Feedback(0, 1)


def test_repeat_occurrences_and_reset(tmp_path):
    video = tmp_path / "demo.mp4"
    first = TakeSpan(2, 0, 1, 1, "")
    second = TakeSpan(2, 2, 3, 1, "")
    reviews = Reviews(video)
    reviews.save(first, reviews.get(first).toggle())
    reviews.save(second, reviews.get(second).nudge("out", 10, 5))
    assert Reviews(video).markers([first, second]) == {first: "✓", second: "✎"}
    reviews.save(second, Feedback(1000, 2000))
    assert reviews.markers([first, second]) == {first: "✓"}
    reviews.path.write_text("{")
    with pytest.raises(ValueError):
        reviews.save(first, Feedback(1000, 2000))
    assert reviews.path.read_text() == "{"


def test_accept_as_proposed_then_revoke(tmp_path):
    video = tmp_path / "demo.mp4"
    span = TakeSpan(4, 1, 3, 5, "")
    reviews = Reviews(video)
    reviews.save(span, reviews.get(span).toggle())
    first = reviews.history.read_bytes()
    event = json.loads(first)
    assert event["event"] == "approve"
    assert event["proposal"] == event["previous"]
    assert event["current"] == {**event["proposal"], "approved": True}
    Reviews(video).save(span, reviews.get(span).toggle())
    assert reviews.history.read_bytes().startswith(first)
    assert (
        json.loads(reviews.history.read_text().splitlines()[1])["event"] == "unapprove"
    )
    assert not reviews.markers([span])


def test_history_failure_does_not_lose_approval(tmp_path):
    reviews = Reviews(tmp_path / "demo.mp4")
    reviews.history.mkdir()
    span = TakeSpan(1, 0, 1, 0, "")
    assert "History unavailable" in reviews.save(span, reviews.get(span).toggle())
    assert reviews.get(span).approved


def test_frame_step_preserves_fine_offset_and_has_no_drift():
    initial = item = Feedback(105, 3000)
    for i in range(30):
        item = item.step("in", 1, 5, fine=False)
        assert item.in_ms == 105 + round((i + 1) * 1000 / 30)
    for _ in range(30):
        item = item.step("in", -1, 5, fine=False)
    assert item == initial


def test_marks_clear_approval_only_on_change():
    item = Feedback(1000, 2000, True)
    assert item.at_playhead("in", 1, 5) == item
    assert item.at_playhead("out", 4.123, 5) == Feedback(1000, 4123)
    with pytest.raises(ValueError):
        item.at_playhead("in", 2, 5)

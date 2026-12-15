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

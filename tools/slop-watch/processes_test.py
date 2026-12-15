import pytest
from processes import Processes, parse_ps, SELF


def test_macos_ps():
    assert parse_ps(""" 374 Sat Dec 12 10:51:14 2026     3653:37.83  37024 fseventsd
 123 Tue Dec 15 11:42:50 2026       2:19.91 231280 Pip Rot""") == {
        (374, "Sat Dec 12 10:51:14 2026", "fseventsd"): (
            3653 * 60 + 37.83,
            37024 / 1024,
        ),
        (123, "Tue Dec 15 11:42:50 2026", "Pip Rot"): (139.91, 231280 / 1024),
    }


@pytest.mark.parametrize(
    "name,pid,rate,duration",
    [
        ("fseventsd", 374, 50, 120),
        ("Pip Rot", 12, 6, 600),
        ("Pip Rot", 12, 150, 180),
        ("python", SELF, 3, 120),
        ("renderer", 17, 99, 180),
    ],
)
def test_sustained(name, pid, rate, duration):
    p = Processes()
    key = pid, "one", name
    for t in range(0, duration + 1, 20):
        alerts, details = p.measure({key: (t * rate / 100, 300)}, t)
        assert bool(alerts) == (t == duration)
    if name == "Pip Rot":
        assert "Watch Rot" in next(iter(alerts.values()))
        assert details["recent"][-1]["watch_rot"]["Pip Rot [12]"] == rate
    assert len(details["recent"]) <= 15
    assert not p.measure({key: (duration * rate / 100, 300)}, duration + 20)[0]


def test_pid_reuse_and_sleep():
    p = Processes()
    for t in range(0, 240, 20):
        assert not p.measure({(123, t // 120, "job"): (2 * t, 300)}, t)[0]
    assert not p.measure({(123, 1, "job"): (9000, 300)}, 3000)[0]


def test_memory_trend_not_one_jump():
    p = Processes()
    for t in range(0, 1801, 20):
        alerts, _ = p.measure(
            {(12, 0, "growth"): (0, t), (13, 0, "step"): (0, 2000 if t > 600 else 0)}, t
        )
    assert len(alerts) == 1 and "growth" in next(iter(alerts.values()))
    assert not p.measure({}, 1820)[0]
    assert not p.memory

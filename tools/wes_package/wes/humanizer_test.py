from datetime import datetime

from wes.humanizer import clock_time, compact_duration


def test_compact_duration_changes_units_as_time_grows():
    assert compact_duration(2.34) == "2.3s"
    assert compact_duration(63) == "1m 03s"
    assert compact_duration(3720) == "1h 02m"


def test_clock_time_uses_local_24_hour_clock():
    assert clock_time(datetime(2026, 1, 10, 18, 2, 9).timestamp()) == "18:02:09"

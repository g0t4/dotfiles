"""Small, display-oriented formatters for status output."""
from datetime import datetime


def clock_time(timestamp: float) -> str:
    """Format an epoch timestamp in the viewer's local time."""
    return datetime.fromtimestamp(timestamp).strftime("%H:%M:%S")


def compact_duration(seconds: float) -> str:
    """Format seconds for a narrow status line."""
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m {seconds:02d}s"

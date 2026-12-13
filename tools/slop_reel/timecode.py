"""Copy the current playback position in human or machine notation."""

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QApplication


def format_timecode(seconds, *, raw=False):
    milliseconds = max(0, round(seconds * 1000))
    if raw:
        return f"{milliseconds // 1000}.{milliseconds % 1000:03d}s"
    total_seconds, fraction = divmod(milliseconds, 1000)
    minutes, second = divmod(total_seconds, 60)
    hour, minute = divmod(minutes, 60)
    prefix = f"{hour:02d}:" if hour else ""
    return f"{prefix}{minute:02d}:{second:02d}.{fraction:03d}"


def copy_timecode_actions(window, position, notify):
    actions = []
    for title, shortcut, raw in (
        ("Copy Timecode", "Ctrl+Shift+C", False),
        ("Copy Timecode in Seconds", "Ctrl+Alt+Shift+C", True),
    ):
        action = QAction(title, window)
        action.setShortcut(QKeySequence(shortcut))

        def copy(checked=False, raw=raw):
            text = format_timecode(position(), raw=raw)
            QApplication.clipboard().setText(text)
            notify(f"Copied {text}")

        action.triggered.connect(copy)
        window.addAction(action)
        actions.append(action)
    return actions

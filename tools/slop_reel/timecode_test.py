import pytest

from timecode import format_timecode


@pytest.mark.parametrize(
    "seconds,human,raw",
    [
        (95.533, "01:35.533", "95.533s"),
        (0, "00:00.000", "0.000s"),
        (3599.9996, "01:00:00.000", "3600.000s"),
        (3661.123, "01:01:01.123", "3661.123s"),
        (59.9996, "01:00.000", "60.000s"),
    ],
)
def test_copy_formats_and_rounding(seconds, human, raw):
    assert format_timecode(seconds) == human
    assert format_timecode(seconds, raw=True) == raw


def test_shortcuts_copy_playhead_even_with_editor_focus():
    import os
    import subprocess
    import sys

    script = """
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMainWindow, QPlainTextEdit
from timecode import copy_timecode_actions
app = QApplication([])
window = QMainWindow()
editor = QPlainTextEdit()
window.setCentralWidget(editor)
copy_timecode_actions(window, lambda: 95.533, lambda text: None)
window.show()
window.activateWindow()
editor.setFocus()
app.processEvents()
modifiers = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
QTest.keyClick(editor, Qt.Key.Key_C, modifiers)
assert app.clipboard().text() == '01:35.533'
QTest.keyClick(editor, Qt.Key.Key_C, modifiers | Qt.KeyboardModifier.AltModifier)
assert app.clipboard().text() == '95.533s'
assert editor.toPlainText() == ''
window.close()
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr

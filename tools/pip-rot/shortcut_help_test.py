"""Validate held-key discovery without executing file actions."""

import os
import subprocess
import sys


def test_tree_help_filters_and_preserves_text_editing():
    script = r"""
import tempfile
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pip_rot import Browser
app = QApplication([])
with tempfile.TemporaryDirectory() as directory, patch('action_context.Path.home', return_value=Path(directory)):
    window = Browser([directory])
    window.show()
    window.activateWindow()
    app.processEvents()
    window.focus_location()
    QTest.keyClicks(window.location, '?')
    assert '?' in window.location.text()
    assert window.shortcut_help is None
    tree = window.current().tree
    tree.setFocus()
    app.processEvents()
    QTest.keyClicks(tree, '?')
    app.processEvents()
    dialog = window.shortcut_help
    assert dialog and dialog.isVisible()
    def event(kind, key, modifiers):
        app.sendEvent(dialog, QKeyEvent(kind, key, modifiers))
    def visible():
        return {action.text() for _, action, _ in dialog.entries if not action.isHidden()}
    shift, alt = Qt.KeyboardModifier.ShiftModifier, Qt.KeyboardModifier.AltModifier
    event(QEvent.Type.KeyPress, Qt.Key.Key_Shift, shift)
    event(QEvent.Type.KeyPress, Qt.Key.Key_C, shift)
    assert {'Copy Path', 'Copy File Contents'} <= visible()
    assert 'Rename…' not in visible()
    event(QEvent.Type.KeyPress, Qt.Key.Key_Alt, shift | alt)
    assert 'Copy File Contents' in visible() and 'Copy Path' not in visible()
    app.clipboard().setText('do not replace')
    QTest.keyClick(dialog, Qt.Key.Key_C, shift | Qt.KeyboardModifier.ControlModifier)
    assert app.clipboard().text() == 'do not replace'
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert not dialog.isVisible()
    window.close()
    app.processEvents()
print('Pip Rot shortcut filtering and editor isolation passed')
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=os.path.dirname(__file__),
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr

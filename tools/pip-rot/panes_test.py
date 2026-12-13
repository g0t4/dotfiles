"""Focus-scoped actions, actual cross-pane moves, pane lifecycle, and session restore."""
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from action_context import context_path
from pip_rot import Browser
from restart import snapshot, restore


def pump():
    loop = QEventLoop()
    QTimer.singleShot(40, loop.quit)
    loop.exec()


def until(predicate):
    for _ in range(150):
        pump()
        if predicate():
            return
    raise AssertionError('Pane state did not settle')


def chord(window, key):
    tree = window.current().tree
    QTest.keyClick(tree, Qt.Key.Key_W, control)
    QTest.keyClick(tree, key)
    pump()


app = QApplication([])
control = Qt.KeyboardModifier.MetaModifier if sys.platform == 'darwin' else Qt.KeyboardModifier.ControlModifier
with tempfile.TemporaryDirectory() as directory, patch('pip_rot.QMessageBox.warning') as warning:
    root = Path(directory)
    left, right, extra_left, extra_right = [root / name for name in ('left', 'right', 'extra-left', 'extra-right')]
    for path in (left, right, extra_left, extra_right):
        path.mkdir()
    source = left / 'take $ café.mp4'
    source.write_bytes(b'preserve this payload')
    with patch('action_context.Path.home', return_value=root):
        window = Browser([left])
        window.show()
        window.activateWindow()
        until(lambda: window.current().model.index(str(source)).isValid())
        left_tab = window.current()
        left_tab.tree.setFocus()
        chord(window, Qt.Key.Key_V)
        assert len(window.panes.groups) == 2
        assert window.current() is not left_tab and window.current().root == left
        right_tab = window.current()
        right_tab.navigate(right)
        window.update_location()
        alt = Qt.KeyboardModifier.AltModifier
        window.location.setFocus()
        QTest.keyClick(window.location, Qt.Key.Key_Left, alt)
        assert window.location.hasFocus() and window.current() is right_tab
        right_tab.tree.setFocus()
        QTest.keyClick(right_tab.tree, Qt.Key.Key_Left, alt)
        assert window.current() is left_tab and left_tab.tree.hasFocus()
        QTest.keyClick(left_tab.tree, Qt.Key.Key_Right, alt)
        assert window.current() is right_tab and right_tab.tree.hasFocus()
        chord(window, Qt.Key.Key_H)
        assert window.current() is left_tab
        left_tab.tree.setCurrentIndex(left_tab.model.index(str(source)))
        QTest.keyClick(left_tab.tree, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        chord(window, Qt.Key.Key_L)
        assert window.current() is right_tab
        assert window.location.text() == str(right)
        assert json.loads(context_path().read_text())['directory'] == str(right)
        right_tab.tree.clearSelection()
        QTest.keyClick(right_tab.tree, Qt.Key.Key_V,
                       Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
        until(lambda: not window.transfers.busy)
        until(lambda: all(tab.refresh_state is None for tab in window.all_tabs()))
        assert not source.exists() and (right / source.name).read_bytes() == b'preserve this payload'
        assert window.current() is right_tab and right_tab.tree.hasFocus()
        assert not warning.called
        # Mouse focus and context menus must change the same active context.
        QTest.mouseClick(left_tab.tree.viewport(), Qt.MouseButton.LeftButton,
                         pos=left_tab.tree.viewport().rect().bottomRight())
        pump()
        assert window.current() is left_tab and window.location.text() == str(left)
        with patch('pip_rot.QMenu'):
            window.context_menu(right_tab, right_tab.tree.viewport().rect().bottomRight())
        assert window.current() is right_tab
        right_tab.tree.setFocus()
        pump()
        QTest.keyClick(right_tab.tree, Qt.Key.Key_T, control)
        assert window.tabs.count() == 2 and window.current().root == right
        QTest.keyClick(window.current().tree, Qt.Key.Key_F8)
        assert window.current() is right_tab
        window.panes.focus_pane(0)
        window.add_tab(extra_left)
        window.panes.focus_pane(1)
        window.add_tab(extra_right)
        assert [pane.count() for pane in window.panes.groups] == [2, 2]
        QTest.keyClick(window.current().tree, Qt.Key.Key_Tab, control)
        assert window.tabs is window.panes.groups[1] and window.tabs.currentIndex() == 0
        QTest.keyClick(window.current().tree, Qt.Key.Key_PageDown, control)
        assert window.tabs is window.panes.groups[1] and window.tabs.currentIndex() == 1
        window.panes.groups[1].setCurrentIndex(0)
        right_tab.tree.setCurrentIndex(right_tab.model.index(str(right / source.name)))
        window.panes.setSizes([350, 800])
        pump()
        state = snapshot(window)
        assert state['panes']['counts'] == [2, 2] and state['panes']['active'] == 1
        replacement = Browser([entry['directory'] for entry in state['tabs']])
        restore(replacement, state)
        replacement.show()
        replacement.activateWindow()
        pump()
        assert [pane.count() for pane in replacement.panes.groups] == [2, 2]
        assert replacement.tabs is replacement.panes.groups[1]
        assert replacement.current().root == right
        until(lambda: replacement.current().selected() == right / source.name)
        saved_ratio = state['panes']['sizes'][0] / sum(state['panes']['sizes'])
        actual_ratio = replacement.panes.sizes()[0] / sum(replacement.panes.sizes())
        assert abs(saved_ratio - actual_ratio) < 0.03
        assert [tab.root for tab in replacement.all_tabs()] == [left, extra_left, right, extra_right]
        replacement.close()
        window.activateWindow()
        window.current().tree.setFocus()
        pump()
        before = set(window.all_tabs())
        chord(window, Qt.Key.Key_O)
        assert len(window.panes.groups) == 1 and set(window.all_tabs()) == before, (len(window.panes.groups), [str(tab.root) for tab in window.all_tabs()])
        assert window.current() is right_tab
        # Split again and close the last tab of one pane; keep the other pane/window.
        chord(window, Qt.Key.Key_V)
        assert len(window.panes.groups) == 2
        QTest.keyClick(window.current().tree, Qt.Key.Key_F8)
        assert len(window.panes.groups) == 1 and window.isVisible()
        assert set(window.all_tabs()) == before
        window.tabs.setCurrentIndex(0)
        state = snapshot(window)
        single = Browser([entry['directory'] for entry in state['tabs']])
        restore(single, state)
        assert single.tabs.currentIndex() == 0
        single.close()
        window.close()
app.clipboard().clear()
print('PASS: split/focus chords, active selection/context, real cross-pane move, background refresh focus, tabs, unsplit, pane close, restart state')

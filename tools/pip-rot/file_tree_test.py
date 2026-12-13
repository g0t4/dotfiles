"""Always-hidden metadata stays out of the tree without hiding ordinary dotfiles."""
from pathlib import Path
import tempfile
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pip_rot import Browser


def pump():
    loop = QEventLoop()
    QTimer.singleShot(80, loop.quit)
    loop.exec()


def until(predicate):
    for _ in range(60):
        pump()
        if predicate():
            return
    raise AssertionError('Filesystem view did not settle')


app = QApplication([])
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    nested = root / 'nested'
    nested.mkdir()
    for parent in (root, nested):
        for name in ('.DS_Store', '.keep', 'visible.txt'):
            (parent / name).write_text('preserve')
    with patch('action_context.Path.home', return_value=root):
        window = Browser([root])
        window.show()
        window.activateWindow()
        window.hidden_action.setChecked(True)
        window.toggle_hidden()
        tab = window.current()

        def hidden(path):
            index = tab.model.index(str(path))
            return index.isValid() and tab.tree.isRowHidden(index.row(), index.parent())

        until(lambda: hidden(root / '.DS_Store'))
        tab.tree.expand(tab.model.index(str(nested)))
        until(lambda: hidden(nested / '.DS_Store'))
        for parent in (root, nested):
            for name in ('.keep', 'visible.txt'):
                index = tab.model.index(str(parent / name))
                assert index.isValid() and not tab.tree.isRowHidden(index.row(), index.parent())
        tab.tree.setFocus()
        QTest.keyClick(tab.tree, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        assert all(path.name != '.DS_Store' for path in window.selected_paths())
        tab.tree.sortByColumn(0, Qt.SortOrder.DescendingOrder)
        until(lambda: hidden(root / '.DS_Store') and hidden(nested / '.DS_Store'))
        (root / '.DS_Store').unlink()
        pump()
        (root / '.DS_Store').write_text('recreated')
        until(lambda: hidden(root / '.DS_Store'))
        tab.refresh()
        until(lambda: tab.refresh_state is None and hidden(root / '.DS_Store'))
        assert all(path.name != '.DS_Store' for path in window.selected_paths())
        assert (root / '.DS_Store').read_text() == 'recreated'
        assert (nested / '.DS_Store').read_text() == 'preserve'
        window.close()
print('PASS: root/nested metadata hidden, other dotfiles visible, select-all, sorting, recreation, refresh; files untouched')

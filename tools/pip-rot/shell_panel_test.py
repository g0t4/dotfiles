"""Real Qt keys, libghostty, a controlling PTY, and the installed Xonsh config."""

from pathlib import Path
import tempfile
from unittest.mock import patch

from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pip_rot import Browser
from shell_panel import selection


def until(predicate):
    for _ in range(250):
        QTest.qWait(25)
        if predicate():
            return
    raise AssertionError(screen.term.contents() if screen.term else "shell exited")


app = QApplication([])
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    file = root / "one take.txt"
    file.write_text("FIRST PAYLOAD")
    assert selection(root, []) == [str(root), []]
    assert selection(root, [file, root / "sub/b"]) == [
        str(root),
        [str(file), str(root / "sub/b")],
    ]
    with patch("action_context.Path.home", return_value=root):
        browser = Browser([root])
        browser.show()
        browser.activateWindow()
        tab = browser.current()
        tree = tab.tree
        tree.setFocus()
        until(lambda: tab.model.index(str(file)).isValid())
        tree.setCurrentIndex(tab.model.index(str(file)))
        QTest.keyClick(tree, Qt.Key.Key_Colon, Qt.KeyboardModifier.ShiftModifier)
        screen = browser.shell_panel.screen
        try:
            child = screen.child
            QTest.keyClicks(screen, "cat")
            QTest.keyClick(screen, Qt.Key.Key_Return)
            until(lambda: screen.ready and "FIRST PAYLOAD" in screen.term.contents())
            assert screen.hasFocus()
            QTest.keyClick(screen, Qt.Key.Key_Escape)
            assert tree.hasFocus()
            nested = root / "second dir"
            nested.mkdir()
            second = nested / "two $HOME's.md"
            second.write_text("SECOND PAYLOAD")
            third = nested / "three.md"
            third.write_text("THIRD PAYLOAD")
            browser.split_pane()
            tab = browser.current()
            tab.navigate(nested)
            tree = tab.tree
            until(
                lambda: tab.model.index(str(second)).isValid()
                and tab.model.index(str(third)).isValid()
            )
            tree.setCurrentIndex(tab.model.index(str(second)))
            tree.selectionModel().select(
                tab.model.index(str(third)),
                QItemSelectionModel.SelectionFlag.Select
                | QItemSelectionModel.SelectionFlag.Rows,
            )
            QTest.keyClick(tree, Qt.Key.Key_Colon)
            assert screen.child is child
            until(lambda: screen.ready and "three.md" in screen.term.text())
            assert "second dir" in screen.term.text(), screen.term.text()
            QTest.keyClicks(screen, "cat")
            QTest.keyClick(screen, Qt.Key.Key_Return)
            until(
                lambda: "SECOND PAYLOAD" in screen.term.contents()
                and "THIRD PAYLOAD" in screen.term.contents()
            )
            QTest.keyClicks(screen, "sleep 10")
            QTest.keyClick(screen, Qt.Key.Key_Return)
            until(browser.shell_busy)
            assert not browser.close()
            browser.restart_app()
            assert not browser.restart_controller.child
            QTest.keyClick(screen, Qt.Key.Key_Escape)
            QTest.keyClick(tree, Qt.Key.Key_Colon)
            QTest.keyClick(screen, Qt.Key.Key_C, Qt.KeyboardModifier.MetaModifier)
            until(lambda: screen.ready)
            assert screen.term.contents().count("three.md") == 1
            QTest.keyClick(screen, Qt.Key.Key_Escape)
            tree.clearSelection()
            QTest.keyClick(tree, Qt.Key.Key_Colon)
            QTest.keyClicks(screen, "echo EMPTY")
            QTest.keyClick(screen, Qt.Key.Key_Return)
            until(lambda: screen.ready and "EMPTY" in screen.term.contents())
            assert "echo EMPTY\nEMPTY" in screen.term.contents()
            QTest.keyClicks(screen, "exit")
            QTest.keyClick(screen, Qt.Key.Key_Return)
            until(lambda: screen.child is None)
            assert browser.focusWidget() is tree
            QTest.keyClick(tree, Qt.Key.Key_Colon)
            until(lambda: screen.ready)
            child = screen.child
        finally:
            browser.close()
        assert child.poll() is not None

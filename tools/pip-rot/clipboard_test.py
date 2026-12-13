"""Real keyboard clipboard transfers, with native file URL payloads and safe failures."""
from pathlib import Path
import tempfile
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QItemSelectionModel, QModelIndex, QMimeData, QPoint, Qt, QTimer, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pip_rot import Browser


def pump():
    loop = QEventLoop()
    QTimer.singleShot(30, loop.quit)
    loop.exec()


def wait_for(predicate):
    for _ in range(200):
        pump()
        if predicate():
            return
    raise AssertionError('Timed out')


app = QApplication([])
with tempfile.TemporaryDirectory() as directory, patch('pip_rot.QMessageBox.warning') as warning:
    root = Path(directory)
    source, copies, moves = [root / name for name in ('source', 'copies', 'moves')]
    for path in (source, copies, moves):
        path.mkdir()
    files = [source / 'one $ café.mp4', source / 'two "take".mp4']
    for path in files:
        path.write_bytes(path.name.encode())
    folder = source / 'folder'
    folder.mkdir()
    (folder / 'contents').write_text('nested')
    files.append(folder)
    with patch('action_context.Path.home', return_value=root):
        window = Browser([source])
        window.show()
        window.activateWindow()
        tab = window.current()
        wait_for(lambda: all(tab.model.index(str(path)).isValid() for path in files))
        flags = QItemSelectionModel.SelectionFlag
        for path in files:
            tab.tree.selectionModel().select(tab.model.index(str(path)), flags.Select | flags.Rows)
        tab.tree.setFocus()
        pump()
        QTest.keyClick(tab.tree, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        assert {url.toLocalFile() for url in app.clipboard().mimeData().urls()} == set(map(str, files))
        window.add_tab(copies)
        tree = window.current().tree
        pump()
        QTest.keyClick(tree, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
        wait_for(lambda: not window.transfers.busy)
        assert all(path.exists() and (copies / path.name).exists() for path in files)
        assert (copies / folder.name / 'contents').read_text() == 'nested'
        wait_for(lambda: window.current().refresh_state is None)
        tree.setCurrentIndex(QModelIndex())
        tree.setFocus()
        # Collision preflight prevents the whole batch, preserving originals and copies.
        QTest.keyClick(tree, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
        wait_for(lambda: not window.transfers.busy)
        assert warning.call_count == 1
        assert all(path.exists() for path in files)
        window.add_tab(moves)
        pump()
        QTest.keyClick(window.current().tree, Qt.Key.Key_V,
                       Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
        wait_for(lambda: not window.transfers.busy)
        assert all(not path.exists() and (moves / path.name).exists() for path in files)
        # Text/remote URLs never become paths to transfer; missing sources report failure.
        with patch.object(window, 'transfer_files') as transfer:
            app.clipboard().setText(str(moves))
            window.paste_files()
            transfer.assert_not_called()
            mime = QMimeData()
            mime.setUrls([QUrl.fromLocalFile(str(moves)), QUrl('https://example.com/a')])
            app.clipboard().setMimeData(mime)
            window.paste_files(move=True)
            transfer.assert_not_called()
            window.copy_files()  # No selection must not copy the root implicitly.
            transfer.assert_not_called()
        # Destination is the selected folder, or the current file's parent.
        destination_folder = moves / folder.name
        wait_for(lambda: window.current().model.index(str(destination_folder)).isValid())
        window.current().tree.setCurrentIndex(window.current().model.index(str(destination_folder)))
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(copies / files[0].name))])
        app.clipboard().setMimeData(mime)
        with patch.object(window, 'transfer_files') as transfer:
            window.paste_files()
            transfer.assert_called_once_with([copies / files[0].name], destination_folder, copy=True)
        # Clicking blank space deselects but Qt retains a current index.
        tree = window.current().tree
        blank = tree.viewport().rect().bottomRight() - QPoint(8, 8)
        assert not tree.indexAt(blank).isValid()
        QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, pos=blank)
        assert not tree.selectionModel().selectedRows(0)
        assert tree.currentIndex().isValid(), 'exercise the stale current-row case'
        with patch.object(window, 'transfer_files') as transfer:
            QTest.keyClick(tree, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
            transfer.assert_called_once_with([copies / files[0].name], moves, copy=True)
            transfer.reset_mock()
            QTest.keyClick(tree, Qt.Key.Key_V,
                           Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
            transfer.assert_called_once_with([copies / files[0].name], moves, copy=False)
        selected_file = moves / files[0].name
        wait_for(lambda: window.current().model.index(str(selected_file)).isValid())
        window.current().tree.setCurrentIndex(window.current().model.index(str(selected_file)))
        with patch.object(window, 'transfer_files') as transfer:
            window.paste_files()
            transfer.assert_called_once_with([copies / files[0].name], moves, copy=True)
        with patch.object(window.transfers, 'pending', 1), patch.object(window, 'transfer_files') as transfer:
            window.paste_files(move=True)
            transfer.assert_not_called()
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(source / 'missing.mp4'))])
        app.clipboard().setMimeData(mime)
        window.paste_files()
        wait_for(lambda: not window.transfers.busy)
        assert warning.call_count == 2
        # Native text shortcuts must win when focus is outside the tree.
        window.location.setText('original')
        window.location.setFocus()
        window.location.selectAll()
        QTest.keyClick(window.location, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        assert app.clipboard().text() == 'original'
        app.clipboard().setText('replacement')
        QTest.keyClick(window.location, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
        assert window.location.text() == 'replacement'
        window.close()
app.clipboard().clear()
print('PASS: keyboard multi-file/directory copy and move, collisions, bad clipboard, missing sources, text focus')

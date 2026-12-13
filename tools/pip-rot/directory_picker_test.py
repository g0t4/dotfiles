"""Shared z adapter, asynchronous loading/recording, fuzzy picker and navigation."""
import sys
from pathlib import Path
from types import SimpleNamespace
import tempfile
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from directory_picker import DirectoryHistory, DirectoryPicker, fuzzy_score
from pip_rot import Browser


def pump():
    loop = QEventLoop()
    QTimer.singleShot(100, loop.quit)
    loop.exec()


class Backend:
    def __init__(self, paths):
        self.paths = paths
        self.records = []
        self.queries = []

    def entries(self, *, recent=False):
        self.queries.append(recent)
        return [SimpleNamespace(path=p, frecency=i if recent else -i) for i, p in enumerate(self.paths)]

    def record(self, path):
        self.records.append(path)
        return True


app = QApplication([])
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    one, two = root/'course-alert-fatigue', root/'dotfiles'
    one.mkdir()
    two.mkdir()
    backend = Backend([one, two])
    history = DirectoryHistory(backend=backend)
    history.record(one)
    picker = DirectoryPicker(history)
    for _ in range(30):
        pump()
        if picker.results.count():
            break
    assert backend.records == [one]
    assert backend.queries == [True]
    assert picker.entries == [two, one]
    picker.query.setText('crs fat')
    assert picker.results.count() == 1
    picker.choose(True)
    assert picker.destination == one and picker.new_tab
    assert fuzzy_score(one, 'zzzz') is None
    assert fuzzy_score(two, 'dot') is not None
    picker.order.setCurrentIndex(1)
    for _ in range(30):
        pump()
        if len(backend.queries) == 2 and picker.entries:
            break
    assert backend.queries[-1] is False
    picker.close()
    with patch('action_context.Path.home', return_value=root), patch('pip_rot.DirectoryHistory', return_value=history):
        window = Browser([str(root)], record_history=True)
        pump()
        with patch('pip_rot.DirectoryPicker') as fake:
            fake.return_value.exec.return_value = True
            fake.return_value.destination = one
            fake.return_value.new_tab = False
            window.jump_directory()
            assert window.current().root == one and window.tabs.count() == 1
            window.move_history(-1)
            assert window.current().root == root
            fake.return_value.destination = two
            fake.return_value.new_tab = True
            window.jump_directory()
            assert window.current().root == two and window.tabs.count() == 2
        pump()
        assert backend.records[-4:] == [root, one, root, two]
        window.close()
print('PASS: async shared backend, recent/frecency ordering, fuzzy filtering, new-tab intent, current-tab history, shared visit recording')

# Semantic results keep server ranking and do not undergo literal fuzzy filtering.
class Semantic:
    async def retrieve(self, query, entries, *, limit):
        assert query == 'my configuration' and limit == 100
        return [SimpleNamespace(path=entry.path) for entry in entries]

with tempfile.TemporaryDirectory() as directory:
    target = Path(directory) / 'dotfiles'
    target.mkdir()
    history = DirectoryHistory(backend=Backend([target]))
    history.semantic_search = Semantic()
    picker = DirectoryPicker(history, standalone=True)
    pump()
    picker.toggle_semantic()
    picker.query.setText('my configuration')
    for _ in range(30):
        pump()
        if picker.results.count():
            break
    assert picker.results.count() == 1
    assert 'new tab' not in picker.message.text()
    picker.query.setText('newer query')
    assert picker.results.count() == 0 and picker.request is None
    # An older worker result must not overwrite the current query.
    picker.loaded(-1, [target], '')
    assert picker.results.count() == 0
    picker.toggle_semantic()
    picker.query.setText('dot')
    for _ in range(30):
        pump()
        if picker.results.count():
            break
    assert picker.results.count() == 1
    picker.reject()
    assert not picker.debounce.isActive()
print('PASS: semantic mode, nonliteral results, stale-result rejection, fuzzy toggle, cancellation')

class Unavailable:
    async def retrieve(self, *args, **kwargs):
        raise TimeoutError()

history = DirectoryHistory(backend=Backend([]))
history.semantic_search = Unavailable()
picker = DirectoryPicker(history, standalone=True)
pump()
picker.toggle_semantic()
picker.query.setText('offline service')
for _ in range(30):
    pump()
    if 'TimeoutError' in picker.message.text():
        break
assert 'Semantic search unavailable: TimeoutError' in picker.message.text()
picker.reject()
print('PASS: unavailable semantic backend reports a useful error')

# Exercise actual shortcut dispatch, including QLineEdit's own Return handling.
with tempfile.TemporaryDirectory() as directory:
    target = Path(directory)
    history = DirectoryHistory(backend=Backend([target]))
    for modifiers, action in [(Qt.KeyboardModifier.NoModifier, 'use'),
                              (Qt.KeyboardModifier.ControlModifier, 'open'),
                              (Qt.KeyboardModifier.AltModifier, 'copy')]:
        picker = DirectoryPicker(history, standalone=True)
        picker.show()
        for _ in range(30):
            pump()
            if picker.results.count():
                break
        assert picker.windowTitle() == 'Directory Launcher'
        picker.query.setFocus()
        QTest.keyClick(picker.query, Qt.Key.Key_Return, modifiers)
        assert picker.destination == target and picker.action == action, (action, picker.action)
        assert picker.result() == picker.DialogCode.Accepted
print('PASS: standalone Return, Command+Return, Option+Return dispatch distinct actions')


# Physical Control+T accepts the highlighted result even with focus in the query.
control = Qt.KeyboardModifier.MetaModifier if sys.platform == 'darwin' else Qt.KeyboardModifier.ControlModifier
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    target = root / 'target'
    target.mkdir()
    history = DirectoryHistory(backend=Backend([target]))
    for focus in ('query', 'results'):
        picker = DirectoryPicker(history)
        picker.show()
        picker.activateWindow()
        for _ in range(30):
            pump()
            if picker.results.count():
                break
        getattr(picker, focus).setFocus()
        QTest.keyClick(getattr(picker, focus), Qt.Key.Key_T, control)
        assert picker.destination == target and picker.new_tab
        assert picker.result() == picker.DialogCode.Accepted
    with patch('action_context.Path.home', return_value=root):
        window = Browser([root])
        window.show()
        window.activateWindow()
        pump()
        tree = window.current().tree
        tree.setFocus()
        QTest.keyClick(tree, Qt.Key.Key_T, control)
        assert window.tabs.count() == 2 and window.current().root == root
        if sys.platform == 'darwin':
            QTest.keyClick(window.current().tree, Qt.Key.Key_T, Qt.KeyboardModifier.ControlModifier)
            assert window.tabs.count() == 3 and window.current().root == root
        original = window.current()
        old_count = window.tabs.count()
        window.directory_history = history

        def real_picker(history, parent):
            dialog = DirectoryPicker(history, parent)
            def accept_when_loaded():
                if dialog.results.count():
                    dialog.query.setFocus()
                    QTest.keyClick(dialog.query, Qt.Key.Key_T, control)
                elif dialog.isVisible():
                    QTimer.singleShot(10, accept_when_loaded)
            QTimer.singleShot(0, accept_when_loaded)
            QTimer.singleShot(2000, dialog.reject)
            return dialog

        with patch('pip_rot.DirectoryPicker', side_effect=real_picker):
            window.jump_directory()
        assert window.tabs.count() == old_count + 1
        assert window.current().root == target and original.root == root
        pump()
        assert window.current().tree.hasFocus()
        window.close()
print('PASS: Control+T selects a new-tab destination in picker and duplicates normal tab; Command+T retained')

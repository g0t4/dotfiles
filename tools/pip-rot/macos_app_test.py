"""Folder event delivery stays in-process and queues startup requests."""
from pathlib import Path
from unittest.mock import Mock
from PySide6.QtCore import QEventLoop, QTimer, QUrl
from PySide6.QtGui import QFileOpenEvent
from macos_app import Application
from launch import encode_open

app = Application([])
app.open_paths = Mock()
app.sendEvent(app, QFileOpenEvent('/tmp/first folder'))
assert app.pending_folders == [Path('/tmp/first folder')]
assert not app.open_paths.called
paths = ['/tmp/a %?# " café', '/tmp/two']
app.sendEvent(app, QFileOpenEvent(QUrl(encode_open(paths, True))))
assert app.pending[-1] == (paths, True)
app.start_bundle()
loop = QEventLoop()
QTimer.singleShot(250, loop.quit)
loop.exec()
assert [call.args for call in app.open_paths.call_args_list] == [([Path('/tmp/first folder')], False), (paths, True)]
assert not app.pending
app.open_paths.reset_mock()
app.sendEvent(app, QFileOpenEvent('/tmp/second folder'))
app.open_paths.assert_called_once_with([Path('/tmp/second folder')], False)
app.open_paths.reset_mock()
for suffix in ('unparseable', 'null'):
    app.sendEvent(app, QFileOpenEvent(QUrl('pip-rot://open/' + suffix)))
assert not app.open_paths.called
print('PASS: startup queued, subsequent folder delivered without spawning processes')

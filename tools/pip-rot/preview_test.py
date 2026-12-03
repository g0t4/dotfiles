"""Preview dispatch, keyboard focus, switching, and helper cleanup."""
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from pip_rot import Browser
from preview import PreviewController, preview_command


def pump():
    loop = QEventLoop()
    QTimer.singleShot(120, loop.quit)
    loop.exec()


def until(predicate):
    for _ in range(40):
        pump()
        if predicate():
            return
    raise AssertionError('Preview state did not settle')


app = QApplication([])
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    first, second = root / "one $ ' file.txt", root / 'two.txt'
    first.touch()
    second.touch()
    helper = root / 'helper.py'
    log = root / 'calls.jsonl'
    helper.write_text('import json,sys,time\n'
                      f'with open({str(log)!r},"a") as f: f.write(json.dumps(sys.argv[1:])+"\\n")\n'
                      'time.sleep(60)\n')
    assert preview_command([first]) == ['/usr/bin/qlmanage', '-p', str(first)]
    with patch('action_context.Path.home', return_value=root), patch('preview.preview_command', side_effect=lambda paths: [sys.executable, str(helper), *map(str, paths)]):
        window = Browser([str(root)])
        window.show()
        window.activateWindow()
        pump()
        tab = window.current()
        tab.tree.clearSelection()
        window.preview_selected()
        assert window.preview.process is None
        tab.tree.setCurrentIndex(tab.model.index(str(first)))
        window.focus_location()
        QTest.keyClick(window.location, Qt.Key.Key_Space)
        assert window.preview.process is None
        tab.tree.setFocus()
        pump()
        QTest.keyClick(tab.tree, Qt.Key.Key_Space)
        until(lambda: log.exists())
        assert json.loads(log.read_text().splitlines()[0]) == [str(first)]
        QTest.keyClick(tab.tree, Qt.Key.Key_Space)
        until(lambda: window.preview.process is None)
        window.preview_selected()
        until(lambda: len(log.read_text().splitlines()) == 2)
        assert tab.tree.hasFocus()
        QTest.keyClick(tab.tree, Qt.Key.Key_Down)
        until(lambda: len(log.read_text().splitlines()) == 3)
        assert json.loads(log.read_text().splitlines()[-1]) == [str(second)]
        assert tab.selected() == second
        assert tab.tree.hasFocus()
        QTest.keyClick(tab.tree, Qt.Key.Key_Up)
        QTest.keyClick(tab.tree, Qt.Key.Key_Down)
        pump()
        pump()
        assert len(log.read_text().splitlines()) == 3, 'rapid navigation should settle before replacing'

        # Space closes following mode; subsequent arrows must not reopen a preview.
        QTest.keyClick(tab.tree, Qt.Key.Key_Space)
        until(lambda: window.preview.process is None)
        assert not window.preview.following
        QTest.keyClick(tab.tree, Qt.Key.Key_Up)
        pump()
        pump()
        assert len(log.read_text().splitlines()) == 3
        window.close()
        assert window.preview.process is None
    image_root = root / 'images'
    image_root.mkdir()
    for name, color in [('a red.png', Qt.GlobalColor.red), ('b blue.png', Qt.GlobalColor.blue)]:
        image = QImage(80, 40, QImage.Format.Format_ARGB32)
        image.fill(color)
        assert image.save(str(image_root / name))
    with patch('image_description.ImageDescription.request'), patch('action_context.Path.home', return_value=root):
        window = Browser([image_root])
        window.show()
        window.activateWindow()
        tab = window.current()
        until(lambda: tab.model.index(str(image_root / 'a red.png')).isValid())
        tab.tree.setCurrentIndex(tab.model.index(str(image_root / 'a red.png')))
        tab.tree.setFocus()
        pump()
        QTest.keyClick(tab.tree, Qt.Key.Key_Space)
        popup = window.preview.image_window
        assert popup is not None and popup.isVisible()
        assert window.preview.process is None
        assert popup.pixmap.width() == 80 and popup.pixmap.height() == 40
        assert popup.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
        assert popup.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        assert tab.tree.hasFocus()
        with patch.object(popup, 'regenerate_description') as regenerate:
            QTest.keyClick(tab.tree, Qt.Key.Key_I, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
            regenerate.assert_called_once()
        QTest.keyClick(tab.tree, Qt.Key.Key_Down)
        until(lambda: 'b blue.png' in popup.windowTitle())
        assert window.preview.image_window is popup, 'reuse native image window'
        assert tab.tree.hasFocus()
        popup.close()
        assert not window.preview.following
        QTest.keyClick(tab.tree, Qt.Key.Key_Space)
        assert window.preview.image_window is not None
        QTest.keyClick(tab.tree, Qt.Key.Key_Space)
        assert window.preview.image_window is None and not window.preview.following
        with patch('preview.preview_command', return_value=[sys.executable, str(helper), str(first)]):
            window.preview.toggle([image_root / 'a red.png'])
            window.preview.follow([first])
            until(lambda: window.preview.process is not None and window.preview.image_window is None)
            window.preview.follow([image_root / 'b blue.png'])
            until(lambda: window.preview.process is None and window.preview.image_window is not None)
            assert 'b blue.png' in window.preview.image_window.windowTitle()
            window.preview.close()
        bad = image_root / 'bad.png'
        bad.write_text('not an image')
        with patch('pip_rot.QMessageBox.warning') as warning:
            window.preview.toggle([bad])
            warning.assert_called_once()
            assert window.preview.image_window is None
            assert not window.preview.following
        window.close()
    video = root / 'take $ café.MOV'
    video.touch()
    with patch('preview.shutil.which', return_value='/fake/mpv') as resolver:
        command = preview_command([video, first])
        assert command[0] == '/fake/mpv'
        assert command[command.index('--') + 1:] == [str(video)]
        assert '--focus-on=never' in command and '--keep-open=yes' in command
        assert '--macos-app-activation-policy=accessory' in command
        assert '.nix-profile/bin' in resolver.call_args.kwargs['path']
    fake_folder = root / 'directory.mp4'
    fake_folder.mkdir()
    assert preview_command([fake_folder])[0] == '/usr/bin/qlmanage'
    controller = PreviewController()
    errors = []
    controller.error.connect(errors.append)
    with patch('preview.preview_command', return_value=['/nonexistent/pip-rot-preview']):
        controller.toggle([first])
        until(lambda: bool(errors))
        assert controller.process is None
    errors.clear()
    with patch('preview.shutil.which', return_value=None):
        controller.toggle([video])
        assert controller.process is None
        assert 'mpv' in errors[-1]
    errors.clear()
    crash = root / 'crash.py'
    crash.write_text('import sys; sys.stderr.write("crash details" * 1000); sys.exit(1)')
    with patch('preview.preview_command', return_value=[sys.executable, str(crash)]), patch('preview.log_refresh') as logger:
        controller.toggle([first])
        until(lambda: bool(errors) and controller.process is None)
        assert len(errors[-1]) < 200
        assert len(logger.call_args.args[2]['stderr']) > 800
print('PASS: video dispatch, missing player, bounded crash message, Quick Look default, tree-only Space, empty selection, toggle, switching, literal paths, cleanup, launch error')

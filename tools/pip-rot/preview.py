"""Native image previews, isolated mpv video playback, and Quick Look for other files."""
from pathlib import Path
import os
import shutil

from media import VIDEO_SUFFIXES
from image_preview import IMAGE_SUFFIXES, ImagePreview
from diagnostics import log_refresh
from PySide6.QtCore import QObject, QProcess, QTimer, Signal


def preview_command(paths):
    videos = [path for path in paths if Path(path).suffix.lower() in VIDEO_SUFFIXES and not Path(path).is_dir()]
    if videos:
        search = os.pathsep.join([os.environ.get('PATH', ''),
                                  str(Path.home() / '.nix-profile/bin'), '/opt/homebrew/bin', '/usr/local/bin'])
        executable = shutil.which('mpv', path=search)
        if not executable:
            raise FileNotFoundError('Video preview needs mpv (brew install mpv). Quick Look’s video helper crashes on this macOS.')
        return [executable, '--no-config', '--force-window=yes', '--keep-open=yes',
                '--focus-on=never', '--macos-app-activation-policy=accessory', '--ontop', '--autofit=80%x80%',
                '--title=Pip Rot Preview', '--', *map(str, videos)]
    return ['/usr/bin/qlmanage', '-p', *map(str, paths)]


class PreviewController(QObject):
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = None
        self.paths = ()
        self.pending = None
        self.stopping = False
        self.following = False
        self.image_window = None

    def follow(self, paths):
        paths = tuple(paths)
        if not self.following or not paths:
            return
        if self.stopping:
            self.pending = paths
        elif paths != self.paths:
            self.toggle(paths)

    def toggle(self, paths):
        paths = tuple(paths)
        if not paths:
            return
        if self.image_window is not None:
            if paths == self.paths:
                self.close()
                return
            self.start(paths)
        elif self.process:
            target = self.pending if self.stopping else self.paths
            self.pending = paths if paths != target else None
            self.following = self.pending is not None
            self.stopping = True
            self._stop_timer.start(500)
            self.process.terminate()
        else:
            self.start(paths)

    def image_closed(self):
        window, self.image_window = self.image_window, None
        if window is not None:
            window.deleteLater()
        self.following = False

    def start(self, paths):
        if paths and all(Path(path).suffix.lower() in IMAGE_SUFFIXES and not Path(path).is_dir() for path in paths):
            if self.image_window is None:
                self.image_window = ImagePreview(self.parent())
                self.image_window.closed.connect(self.image_closed)
            try:
                self.image_window.load(Path(paths[0]))
            except ValueError as error:
                self.close()
                self.error.emit(str(error))
                return
            self.paths = paths
            self.following = True
            return
        self.close_image()
        try:
            command = preview_command(paths)
        except OSError as error:
            self.following = False
            self.error.emit(str(error))
            return
        self.paths = paths
        self.following = True
        self.stopping = False
        process = QProcess(self)
        self.process = process
        # Kill only our own helper if it does not exit after termination.
        timer = QTimer(process)
        timer.setSingleShot(True)
        timer.timeout.connect(process.kill)

        def completed(code=0, _status=None):
            timer.stop()
            if process is not self.process:
                return
            if code and not self.stopping:
                message = bytes(process.readAllStandardError()).decode(errors='replace').strip()
                log_refresh('preview-failed', paths[0], {'command': command, 'exit_code': code, 'stderr': message})
                self.error.emit('Preview helper failed. Details are in ~/.local/share/devtools/pip-rot.log.'
                                if len(message) > 800 else message or 'Could not preview this selection.')
            self.process = None
            process.deleteLater()
            pending, self.pending = self.pending, None
            if pending:
                self.start(pending)
            else:
                self.following = False

        def failed(error):
            if error == QProcess.ProcessError.FailedToStart:
                self.error.emit(process.errorString())
                completed()

        process.finished.connect(completed)
        process.errorOccurred.connect(failed)
        self._stop_timer = timer
        process.start(command[0], command[1:])

    def close_image(self):
        if self.image_window is not None:
            window, self.image_window = self.image_window, None
            window.close()
            window.deleteLater()

    def close(self):
        self.close_image()
        self.following = False
        self.pending = None
        if self.process:
            process = self.process
            self.stopping = True
            process.terminate()
            if not process.waitForFinished(300):
                process.kill()
                process.waitForFinished(300)

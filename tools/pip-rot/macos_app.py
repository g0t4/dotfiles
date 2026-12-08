"""Bundle identity and Qt delivery of macOS folder-open events."""
from pathlib import Path
import sys
from PySide6.QtCore import QEvent, QTimer, Qt
from PySide6.QtWidgets import QApplication

from diagnostics import log_refresh
from launch import OPEN_URL, decode_open


def bundle_executable():
    path = Path.home() / 'Applications/Pip Rot.app/Contents/MacOS/Pip Rot'
    return path if path.is_file() else None


def launch_command(arguments):
    executable = bundle_executable()
    if executable:
        return [str(executable), *map(str, arguments)]
    return [sys.executable, str(Path(__file__).with_name('pip_rot.py')), *map(str, arguments)]


class Application(QApplication):
    def __init__(self, argv):
        self.pending = []
        self.pending_folders = []
        self.windows = []
        self.ready = False
        self.last_browser = None
        super().__init__(argv)
        log_refresh("app-start", Path.cwd(), {"argv": sys.argv, "frozen": getattr(sys, "frozen", None)})
        self.focusWindowChanged.connect(self.remember_window)

    def remember_window(self, handle):
        for window in self.windows:
            if handle is not None and window.windowHandle() == handle:
                self.last_browser = window
                window.publish_selection()
                break

    def event(self, event):
        if event.type() == QEvent.Type.FileOpen:
            log_refresh("app-file-open", Path.cwd(), {
                "file": event.file(), "url": event.url().toString(),
                "ready": self.ready, "windows": len(self.windows), "argv": sys.argv,
            })
            if event.file():
                path = Path(event.file())
                if not self.ready:
                    self.pending_folders.append(path)
                    return True
                request = ([path], False)
            elif event.url().toString().startswith(OPEN_URL):
                try:
                    request = decode_open(bytes(event.url().toEncoded()).decode('ascii'))
                except ValueError as error:
                    log_refresh("app-invalid-open", Path.cwd(), {"error": str(error)})
                    return True
            else:
                return True
            if self.ready:
                self.open_paths(*request)
            else:
                self.pending.append(request)
            return True
        return super().event(event)

    def open_paths(self, paths, reveal=False, *, session=None):
        from pip_rot import Browser
        from restart import RestartController, restore
        log_refresh("app-open-window", Path.cwd(), {
            "paths": list(map(str, paths)), "existing_windows": len(self.windows), "reveal": reveal,
        })
        window = Browser(paths, reveal, record_history=True)
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        if session:
            restore(window, session)
        window.restart_controller = RestartController(window)
        self.windows.append(window)
        self.last_browser = window
        window.show()
        window.publish_selection()
        window.raise_()
        window.activateWindow()
        return window

    def start_bundle(self):
        def start():
            self.ready = True
            requests, self.pending = self.pending, []
            if self.pending_folders:
                requests.insert(0, (self.pending_folders, False))
                self.pending_folders = []
            log_refresh("app-bundle-start", Path.cwd(), {"pending": requests, "argv": sys.argv})
            for paths, reveal in requests or [([Path.home()], False)]:
                self.open_paths(paths, reveal)
        QTimer.singleShot(150, start)

    def forget_window(self, window):
        if window not in self.windows:
            return
        self.windows.remove(window)
        if self.last_browser is window:
            self.last_browser = self.windows[-1] if self.windows else None
            if self.last_browser:
                self.last_browser.publish_selection()

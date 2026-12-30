"""Cooperative app quit and restart, with readiness before the original process quits."""

import base64
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QSplitter


class RestartController(QObject):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.directory = Path.home() / ".local/state/slop-reel"
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.context = self.directory / f"context-{os.getpid()}.json"
        self.request = self.directory / f"request-{os.getpid()}.json"
        self.request.unlink(missing_ok=True)
        self.context.write_text(
            json.dumps(
                {
                    "version": 1,
                    "kind": "app",
                    "source": "slop-reel",
                    "pid": os.getpid(),
                    "paths": [],
                    "capabilities": ["restart", "quit"],
                }
            )
        )
        self.child = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(200)
        app.aboutToQuit.connect(self.close)

    def restart(self):
        if self.child:
            return
        windows = []
        for window in self.app.windows:
            windows.append(
                {
                    "playlist": list(map(str, window.playlist)),
                    "index": window.playlist_index,
                    "levels": window.levels_button.isChecked(),
                    "wave_height": window.wave_height,
                    "position": window.player.position,
                    "paused": bool(window.player.engine.pause),
                    "geometry": base64.b64encode(bytes(window.saveGeometry())).decode(),
                    "sizes": window.findChild(QSplitter).sizes(),
                    "draft": window.input.toPlainText(),
                }
            )
        descriptor, filename = tempfile.mkstemp(
            prefix="restart-", suffix=".json", dir=self.directory
        )
        self.snapshot = Path(filename)
        self.ready = self.snapshot.with_suffix(".ready")
        with os.fdopen(descriptor, "w") as stream:
            json.dump({"version": 1, "windows": windows}, stream)
        executable = Path.home() / "Applications/Slop Reel.app/Contents/MacOS/Slop Reel"
        command = (
            [str(executable)]
            if executable.is_file()
            else [sys.executable, str(Path(__file__).with_name("app.py"))]
        )
        log_path = self.directory / "restart.log"
        try:
            with log_path.open("a") as log:
                self.child = subprocess.Popen(
                    [*command, "--restore-session", filename],
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
        except OSError as error:
            self.snapshot.unlink(missing_ok=True)
            self.warn(f"Could not restart: {error}")

    def warn(self, message):
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.warning(self.app.activeWindow(), "Restart Slop Reel", message)

    def poll(self):
        if self.child:
            if self.ready.is_file():
                self.ready.unlink()
                self.snapshot.unlink(missing_ok=True)
                self.child = None
                # The replacement owns these reviews. No user close to undo.
                for window in self.app.windows:
                    window.remember_review = None
                self.app.quit()
            elif self.child.poll() is not None:
                self.snapshot.unlink(missing_ok=True)
                self.child = None
                self.warn(
                    f"Restart failed; original reviews kept open. See {self.directory / 'restart.log'}"
                )
            return
        if self.request.is_file():
            try:
                request = json.loads(self.request.read_text())
            except (OSError, ValueError):
                request = {}
            self.request.unlink(missing_ok=True)
            if request == {"version": 1, "pid": os.getpid(), "command": "restart"}:
                self.restart()
            elif request == {"version": 1, "pid": os.getpid(), "command": "quit"}:
                # Native macOS Quit can be blocked by a modal Playground.
                # Exit on the Qt thread and let aboutToQuit close every review.
                self.app.exit(0)

    def restore(self, filename):
        state = json.loads(filename.read_text())
        if state.get("version") != 1:
            raise ValueError("Unsupported restart snapshot")
        from app import Window

        self.app.window_factory = Window
        pending = []
        for entry in state["windows"]:
            self.app.create_review(
                tuple(Path(p) for p in entry["playlist"]),
                entry["index"],
                base64.b64decode(entry["geometry"]),
                levels=entry.get("levels", False),
                wave_height=entry.get("wave_height", 0),
            )
            window = self.app.windows[-1]
            window.findChild(QSplitter).setSizes(entry["sizes"])
            window.input.setPlainText(entry["draft"])
            pending.append((window, entry))
        if not pending:
            self.app.start()
        self.app.ready = True
        self.restore_timer = QTimer(self)

        def finish():
            for window, entry in list(pending):
                if window.player.engine.width:
                    window.player.seek(entry["position"])
                    window.player.engine.pause = entry["paused"]
                    pending.remove((window, entry))
            if not pending:
                filename.with_suffix(".ready").write_text(str(os.getpid()))
                self.restore_timer.stop()

        self.restore_timer.timeout.connect(finish)
        self.restore_timer.start(50)

    def close(self):
        self.timer.stop()
        self.context.unlink(missing_ok=True)
        self.request.unlink(missing_ok=True)

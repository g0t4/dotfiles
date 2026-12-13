"""Cooperative restart requests and a small, private session snapshot."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication

from action_context import context_path
from macos_app import launch_command


def request_path():
    return context_path().with_name(f'request-{os.getpid()}.json')


def snapshot(window):
    tabs = []
    for tab in window.all_tabs():
        tabs.append({'directory': str(tab.root),
                     'expanded': tab.expanded_paths(),
                     'selected': str(tab.selected()) if tab.tree.selectionModel().selectedRows(0) else None,
                     'scroll': tab.tree.verticalScrollBar().value()})
    return {'version': 1, 'tabs': tabs, 'active_tab': window.all_tabs().index(window.current()),
            'panes': window.panes.snapshot(),
            'size': [window.width(), window.height()], 'hidden': window.hidden_action.isChecked()}


def restore(window, session):
    for tab, entry in zip(window.all_tabs(), session['tabs']):
        tab.pending_reveal = Path(entry['selected']) if entry['selected'] else None
        tab.restore_scroll = entry['scroll']
        tab.initial_selection_done = False
        tab.pending_expansions = {path for path in entry.get('expanded', [])
                                  if Path(path).is_relative_to(tab.root) and Path(path).is_dir()}
        QTimer.singleShot(0, lambda tab=tab: tab.loaded(str(tab.root)))
    window.hidden_action.setChecked(session.get('hidden', False))
    window.toggle_hidden()
    window.resize(*session.get('size', [1200, 740]))
    if 'panes' in session:
        window.panes.restore(session['panes'])
    else:
        window.tabs.setCurrentIndex(min(session.get('active_tab', 0), window.tabs.count() - 1))
    window.update_location()
    window.current().tree.setFocus()


class RestartController(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.child = None
        self.session_path = None
        self.timer = QTimer(self)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.poll)
        if not getattr(QApplication.instance(), 'windows', []):
            request_path().unlink(missing_ok=True)
        self.timer.start()

    def poll(self):
        active = getattr(QApplication.instance(), "last_browser", None) or QApplication.activeWindow()
        if not self.child and active not in (None, self.window):
            return
        self.poll_status()
        if self.child:
            ready_file = context_path().with_name(f'context-{self.child.pid}.json')
            try:
                ready = json.loads(ready_file.read_text())
            except (OSError, ValueError):
                ready = {}
            if (ready.get('pid') == self.child.pid and 'restart' in ready.get('capabilities', [])
                    and (len(self.restarting_windows) == 1 or not self.session_path.exists())
                    and self.application_windows() == self.restarting_windows
                    and not any(window.transfers.busy for window in self.restarting_windows)):
                self.child = None
                for window in self.restarting_windows:
                    window.close()
                return
            if self.child.poll() is not None or time.monotonic() - self.started > 15:
                if self.child.poll() is None:
                    self.child.terminate()
                self.child = None
                if self.session_path:
                    self.session_path.unlink(missing_ok=True)
                self.window.statusBar().showMessage(f'Restart failed; original window kept open. See {self.log_path}', 15000, warning=True)
            return
        filename = request_path()
        if not filename.exists():
            return
        try:
            request = json.loads(filename.read_text())
        except (OSError, ValueError):
            request = {}
        filename.unlink(missing_ok=True)
        if request.get('version') != 1 or request.get('pid') != os.getpid():
            return
        command = request.get('command')
        if command == 'restart':
            self.restart()
        elif command in ('new-folder-inside', 'new-folder-with-selection', 'new-path', 'edit-directory-notes'):
            # Reject stale picker contexts instead of acting on a different selection.
            if (request.get('paths') != list(map(str, self.window.selected_paths()))
                    or request.get('directory') != str(self.window.current().root)):
                self.window.statusBar().showMessage('Selection changed; reopen the action picker.', 5000, warning=True)
                return
            self.window.show()
            self.window.raise_()
            self.window.activateWindow()
            self.window.current().tree.setFocus()
            callback = {'new-folder-inside': self.window.new_directory,
                        'new-folder-with-selection': self.window.gather_selected,
                        'new-path': self.window.new_path,
                        'edit-directory-notes': self.window.edit_directory_notes}[command]
            QTimer.singleShot(100, callback)

    def poll_status(self):
        filename = context_path().with_name(f'status-{os.getpid()}.json')
        try:
            payload = json.loads(filename.read_text())
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            payload = {}
        filename.unlink(missing_ok=True)
        if (payload.get('version') == 1 and payload.get('pid') == os.getpid()
                and isinstance(payload.get('message'), str)):
            self.window.statusBar().showMessage(
                payload['message'], 15000, warning=payload.get('warning') is True,
                success=payload.get('success') is True,
            )

    def application_windows(self):
        return list(getattr(QApplication.instance(), 'windows', [self.window]))

    def restart(self):
        windows = self.application_windows()
        if any(window.shell_busy() for window in windows):
            self.window.statusBar().showMessage('Let the terminal command finish before restarting.', 5000, warning=True)
            return
        if any(window.transfers.busy for window in windows):
            self.window.statusBar().showMessage('Let the file transfer finish before restarting.', 5000, warning=True)
            return
        if self.child or any(window.restart_controller and window.restart_controller.child for window in windows):
            return
        self.restarting_windows = windows
        directory = context_path().parent
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor, filename = tempfile.mkstemp(prefix='restart-', suffix='.json', dir=directory)
        self.session_path = Path(filename)
        self.log_path = directory / f'restart-{os.getpid()}.log'
        try:
            with os.fdopen(descriptor, 'w') as stream:
                if len(windows) == 1:
                    state = snapshot(self.window)
                else:
                    ordered = [window for window in windows if window is not self.window] + [self.window]
                    state = {'version': 2, 'windows': [snapshot(window) for window in ordered]}
                json.dump(state, stream)
            with self.log_path.open('w') as log:
                self.child = subprocess.Popen(
                    launch_command(['--restore-session', filename]),
                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                )
            self.started = time.monotonic()
            self.window.statusBar().showMessage('Restarting Pip Rot…')
        except OSError as error:
            self.session_path.unlink(missing_ok=True)
            self.window.statusBar().showMessage(f'Could not restart: {error}', 10000, warning=True)

    def close(self):
        self.timer.stop()
        if len(self.application_windows()) <= 1:
            request_path().unlink(missing_ok=True)

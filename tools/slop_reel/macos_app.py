"""Desktop entry points, including queued Finder file-open events."""

import json
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app_theme import apply_app_theme
from playlist import SUFFIX as PLAYLIST_SUFFIX
from playlist import consume as consume_playlist
from recent_reviews import RecentReviews

SLOP_REEL_DIR = Path(__file__).resolve().parent
VIDEO_FILTER = "Videos (*.mp4 *.mov *.m4v *.mkv *.webm *.avi *.mpg *.mpeg *.mts *.m2ts *.ts *.ogv);;All files (*)"


class Welcome(QMainWindow):
    def __init__(self, application):
        super().__init__()
        self.setWindowTitle("Slop Reel")
        self.resize(560, 440)
        self.setAcceptDrops(True)
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(50, 35, 50, 40)
        icon = QLabel()
        icon.setPixmap(QPixmap(str(SLOP_REEL_DIR / "assets/slop-reel.png")).scaledToWidth(180))
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon)
        label = QLabel("Slop Reel")
        label.setStyleSheet("font-size:28px; font-weight:600; color:#ffcc66")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(label)
        hint = QLabel("Drop a video here to start reviewing.")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(hint)
        button = QPushButton("Open video…  ⌘O")
        button.clicked.connect(application.choose_videos)
        layout.addWidget(button)
        self.setCentralWidget(widget)
        button.setMinimumHeight(44)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(
            url.isLocalFile() for url in event.mimeData().urls()
        ):
            event.acceptProposedAction()

    def dropEvent(self, event):
        QApplication.instance().open_paths(
            [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        )
        event.acceptProposedAction()


class Application(QApplication):
    def __init__(self, argv, window_factory=None):
        self.pending = []
        self.windows = []
        self.current_review = None
        self.ready = False
        self.welcome = None
        self.window_factory = window_factory
        super().__init__(argv)
        self.setApplicationName("Slop Reel")
        self.setOrganizationDomain("g0t4.com")
        self.setWindowIcon(QIcon(str(SLOP_REEL_DIR / "assets/slop-reel.png")))
        self.setStyle("Fusion")
        apply_app_theme(self)
        from restart import RestartController
        from review_view import ViewServer

        self.restart_controller = RestartController(self)
        self.history = RecentReviews(self.restart_controller.directory)
        self.view_server = ViewServer(self, self.restart_controller.directory)
        self.aboutToQuit.connect(self.close_reviews)
        self.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.WindowActivate and watched in self.windows:
            self.current_review = watched
        if (
            event.type() in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress)
            and event.key() == Qt.Key.Key_F9
        ):
            event.accept()
            if event.type() == QEvent.Type.KeyPress:
                self.quit()
            return True
        return super().eventFilter(watched, event)

    def event(self, event):
        if event.type() == QEvent.Type.FileOpen:
            path = event.file()
            if not path and event.url().isLocalFile():
                path = event.url().toLocalFile()
            if path:
                paths = self.expand_request(path)
                if not paths:
                    return True
                if self.ready:
                    self.open_paths(paths)
                else:
                    self.pending.extend(map(str, paths))
                return True
        return super().event(event)

    def expand_request(self, path):
        path = Path(path)
        if not str(path).endswith(PLAYLIST_SUFFIX):
            return [path]
        try:
            return consume_playlist(path)
        except (OSError, ValueError, json.JSONDecodeError) as error:
            QMessageBox.warning(
                self.activeWindow(), "Cannot open playlist", str(error)
            )
            return []

    def add_menu(self, window):
        menu = window.menuBar().addMenu("File")
        action = QAction("Open Video…", window)
        action.setShortcut(QKeySequence.StandardKey.Open)
        action.triggered.connect(self.choose_videos)
        menu.addAction(action)
        reopen = menu.addAction("Reopen Last Closed")
        reopen.setShortcut(QKeySequence("Ctrl+Shift+T"))
        reopen.setAutoRepeat(False)
        reopen.triggered.connect(lambda: self.reopen_review())
        recent = menu.addMenu("Open Recent")
        recent.aboutToShow.connect(lambda: self.populate_recent(recent))
        if getattr(window, "timecode_actions", None):
            menu.addActions(window.timecode_actions)
        restart = QAction("Restart App", window)
        restart.setShortcut(QKeySequence("Ctrl+Shift+R"))
        restart.triggered.connect(self.restart_controller.restart)
        menu.addAction(restart)
        close = QAction("Close Window", window)
        close.setShortcut(QKeySequence.StandardKey.Close)
        close.triggered.connect(window.close)
        menu.addAction(close)
        quit_action = QAction("Quit Slop Reel", window)
        quit_action.setMenuRole(QAction.MenuRole.QuitRole)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.quit)
        menu.addAction(quit_action)

    def populate_recent(self, menu):
        menu.clear()
        paths = self.history.recent()
        if not paths:
            menu.addAction("No recent reviews").setEnabled(False)
        for path in paths:
            label = path.name
            if sum(p.name == label for p in paths) > 1:
                label += f"  —  {path.parent}"
            action = menu.addAction(label.replace("&", "&&"))
            action.triggered.connect(lambda checked=False, p=path: self.reopen_review(p))

    def reopen_review(self, path=None):
        entry = self.history.take(path)
        if entry is None:
            self.beep()
            return
        paths, index, position, playground = entry
        for window in self.windows:
            if not window.closed and window.path == paths[index]:
                self.present(window)
                return
        self.create_review(paths, index, resume=(position, playground))

    def choose_videos(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self.activeWindow(), "Open videos for review", "", VIDEO_FILTER
        )
        self.open_paths(paths)

    def open_paths(self, paths):
        if self.window_factory is None:
            from app import Window

            self.window_factory = Window
        resolved = []
        for value in paths:
            path = Path(value).expanduser().resolve()
            if not path.is_file():
                QMessageBox.warning(
                    self.activeWindow(),
                    "Cannot open video",
                    f"File does not exist: {path}",
                )
                continue
            if path not in resolved:
                resolved.append(path)
        if not resolved:
            return
        # Repeated Finder opens focus an existing review. A batch from the CLI,
        # picker, or drop becomes one deliberately primitive playlist window.
        if len(resolved) == 1:
            window = next(
                (w for w in self.windows if not w.closed and w.path == resolved[0]),
                None,
            )
            if window is not None:
                self.present(window)
                return
        self.create_review(resolved, 0)

    def create_review(
        self, playlist, index, geometry=None, resume=None, *, levels=False, wave_height=0
    ):
        window = self.window_factory(
            playlist[index], playlist=playlist, playlist_index=index
        )
        window.resume_review = resume
        if wave_height:
            window.set_wave_height(wave_height)
        if levels:
            window.levels_button.setChecked(True)
        window.remember_review = self.history.remember
        self.windows.append(window)
        window.review_closed.connect(self.release_review)
        window.playlist_navigation.connect(self.navigate_playlist)
        self.add_menu(window)
        if geometry is not None:
            window.restoreGeometry(geometry)
        self.present(window)

    def present(self, window):
        self.current_review = window
        window.show()
        window.raise_()
        window.activateWindow()
        if self.welcome is not None:
            self.welcome.hide()

    def navigate_playlist(self, window, index):
        geometry = window.saveGeometry()
        playlist = window.playlist
        levels = window.levels_button.isChecked()
        wave_height = window.wave_height
        window.remember_review = None
        window.close()
        self.create_review(playlist, index, geometry, levels=levels, wave_height=wave_height)

    def start(self, paths=()):
        self.pending.extend(map(str, paths))

        def finish_start():
            self.ready = True
            paths, self.pending = list(dict.fromkeys(self.pending)), []
            self.open_paths(paths)
            if not any(not window.closed for window in self.windows):
                self.welcome = Welcome(self)
                self.add_menu(self.welcome)
                self.welcome.show()

        QTimer.singleShot(0, finish_start)

    def close_reviews(self):
        # QApplication.quit() does not deliver a window close event by itself.
        for window in list(self.windows):
            if not window.closed:
                window.close()

    def release_review(self, window):
        if window in self.windows:
            self.windows.remove(window)
            if self.current_review is window:
                self.current_review = self.windows[-1] if self.windows else None

"""A compact reference for Slop Reel's fixed keyboard shortcuts."""

import sys

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QLabel,
    QVBoxLayout,
)


class ShortcutHelp(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("shortcutHelp")
        self.setWindowTitle("Keyboard shortcuts")
        layout = QVBoxLayout(self)
        hint = QLabel(
            "Player shortcuts apply outside the chat editor.\nHold F6 to dictate, including while editing your message."
        )
        layout.addWidget(hint)
        grid = QGridLayout()
        grid.setHorizontalSpacing(32)
        grid.setVerticalSpacing(9)
        layout.addLayout(grid)
        command = "⌘" if sys.platform == "darwin" else "Ctrl+"
        rows = [
            ("?", "Show keyboard shortcuts"),
            ("Home / gg", "Jump to start of full timeline"),
            ("End / G", "Jump to last frame of full timeline"),
            ("Space", "Play / pause"),
            ("← / →", "Previous / next source frame"),
            ("↓ / ↑", "Previous / next material change"),
            (command + "− / +", "Decrease / increase playback speed by 0.5×"),
            (command + "0", "Reset playback speed to 1×"),
            (command + "← / →", "Previous / next video in the playlist"),
            ("M", "Cycle waveform timeline zoom"),
            (
                "⌥← / →" if sys.platform == "darwin" else "Alt+← / →",
                "Seek by a quarter of the visible timeline",
            ),
            ("T", "Toggle WhisperX word timings"),
            ("B", "Toggle Respiro-en breath predictions"),
            ("L", "Toggle logarithmic waveform amplitude"),
            ("Z", "Frame zoom"),
            ("Shift+Z", "Changed-frame sequence"),
            ("F6 (hold)", "Dictate into the chat box; release to insert"),
            (
                "⇧⌘C" if sys.platform == "darwin" else "Ctrl+Shift+C",
                "Copy timecode · [hh:]mm:ss.mmm",
            ),
            (
                "⇧⌥⌘C" if sys.platform == "darwin" else "Ctrl+Alt+Shift+C",
                "Copy seconds · 95.533s",
            ),
            (command + "Return", "Send message"),
            (command + "O", "Open video"),
            ("⇧⌘R" if sys.platform == "darwin" else "Ctrl+Shift+R", "Restart Slop Reel"),
            (command + "W", "Close review window"),
            (command + "Q / F9", "Quit Slop Reel"),
            ("Esc", "Close this reference or a frame popup"),
        ]
        for row, (keys, action) in enumerate(rows):
            grid.addWidget(QLabel(keys), row, 0)
            grid.addWidget(QLabel(action), row, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

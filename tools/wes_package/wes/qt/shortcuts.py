"""Keyboard shortcut reference with hold-to-filter discovery."""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


class ShortcutReference(QDialog):
    def __init__(self, parent, rows, hint="Hold keys to discover shortcuts."):
        super().__init__(parent)
        self.setObjectName("shortcutHelp")
        self.setWindowTitle("Keyboard shortcuts")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(hint))
        self.filter_hint = QLabel("Hold keys to filter shortcuts; release to show all.")
        layout.addWidget(self.filter_hint)
        self.held, self.modifiers, self.entries = set(), set(), []
        grid = QGridLayout()
        grid.setHorizontalSpacing(32)
        grid.setVerticalSpacing(9)
        grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        body = QWidget()
        body.setLayout(grid)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        for row, (keys, action, alternatives) in enumerate(rows):
            key_label, action_label = QLabel(keys), QLabel(action)
            grid.addWidget(key_label, row, 0)
            grid.addWidget(action_label, row, 1)
            self.entries.append((key_label, action_label, alternatives))
        self.no_matches = QLabel("No shortcuts include all held keys.")
        self.no_matches.hide()
        layout.addWidget(self.no_matches)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.resize(
            max(560, min(grid.sizeHint().width() + 48, 900)),
            min(grid.sizeHint().height() + 150, 750),
        )

    def showEvent(self, event):
        super().showEvent(event)
        self.setMinimumSize(540, 260)
        QApplication.instance().installEventFilter(self)

    def hideEvent(self, event):
        QApplication.instance().removeEventFilter(self)
        self.reset_filter()
        super().hideEvent(event)

    def reset_filter(self):
        self.held.clear()
        self.modifiers.clear()
        self.update_filter()

    def update_filter(self):
        held = self.held | self.modifiers
        count = 0
        for keys, action, alternatives in self.entries:
            visible = any(held <= binding for binding in alternatives)
            keys.setVisible(visible)
            action.setVisible(visible)
            count += visible
        self.no_matches.setVisible(not count)
        self.filter_hint.setText(
            f"{count} matching shortcuts · release keys to show all"
            if held
            else "Hold keys to filter shortcuts; release to show all."
        )

    def eventFilter(self, watched, event):
        if not isinstance(watched, QWidget) or watched.window() is not self:
            return False
        if event.type() == QEvent.Type.WindowDeactivate:
            self.reset_filter()
        if event.type() == QEvent.Type.ShortcutOverride:
            event.accept()
            return True
        if event.type() not in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            return False
        if event.isAutoRepeat():
            return True
        press = event.type() == QEvent.Type.KeyPress
        key = event.key()
        if key == Qt.Key.Key_Escape and press:
            self.reject()
            return True
        modifier_keys = {
            Qt.Key.Key_Shift: Qt.KeyboardModifier.ShiftModifier,
            Qt.Key.Key_Control: Qt.KeyboardModifier.ControlModifier,
            Qt.Key.Key_Alt: Qt.KeyboardModifier.AltModifier,
            Qt.Key.Key_Meta: Qt.KeyboardModifier.MetaModifier,
        }
        self.modifiers = {
            k for k, flag in modifier_keys.items() if event.modifiers() & flag
        }
        if key in modifier_keys:
            if press:
                self.modifiers.add(key)
            else:
                self.modifiers.discard(key)
        else:
            key, implied = physical_key(key)
            if press and implied:
                self.modifiers.add(Qt.Key.Key_Shift)
            if press:
                self.held.add(key)
            else:
                self.held.discard(key)
        self.update_filter()
        return True


def action_rows(window):
    """Read QAction shortcuts, including all keys in multi-step sequences."""
    rows, seen = [], set()
    flags = {
        Qt.KeyboardModifier.ControlModifier: Qt.Key.Key_Control,
        Qt.KeyboardModifier.ShiftModifier: Qt.Key.Key_Shift,
        Qt.KeyboardModifier.AltModifier: Qt.Key.Key_Alt,
        Qt.KeyboardModifier.MetaModifier: Qt.Key.Key_Meta,
    }
    for action in window.findChildren(QAction):
        sequences = [
            sequence for sequence in action.shortcuts() if not sequence.isEmpty()
        ]
        label = action.text().replace("&", "")
        identity = (label, tuple(sequence.toString() for sequence in sequences))
        if not sequences or identity in seen:
            continue
        seen.add(identity)
        alternatives = []
        for sequence in sequences:
            keys = set()
            for i in range(sequence.count()):
                combination = sequence[i]
                key, implied = physical_key(combination.key())
                keys.add(key)
                if implied:
                    keys.add(Qt.Key.Key_Shift)
                keys.update(
                    key
                    for flag, key in flags.items()
                    if combination.keyboardModifiers() & flag
                )
            alternatives.append(keys)
        rows.append(
            (
                " / ".join(
                    sequence.toString(QKeySequence.SequenceFormat.NativeText)
                    for sequence in sequences
                ),
                label,
                alternatives,
            )
        )
    return rows


def physical_key(key):
    physical = {
        Qt.Key.Key_Question: Qt.Key.Key_Slash,
        Qt.Key.Key_Plus: Qt.Key.Key_Equal,
        Qt.Key.Key_Colon: Qt.Key.Key_Semicolon,
        Qt.Key.Key_Less: Qt.Key.Key_Comma,
        Qt.Key.Key_Greater: Qt.Key.Key_Period,
    }
    return physical.get(key, key), key in physical

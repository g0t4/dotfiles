"""An embedded Xonsh PTY. Ghostty owns the terminal grid, Qt owns the UI."""

import json
import os
from pathlib import Path
import socket
import subprocess
import termios
import unicodedata

from PySide6.QtCore import QSize, QEvent, QSocketNotifier, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtWidgets import QApplication, QDockWidget, QWidget
from pyghostty import Terminal


ANSI = (
    "#343942",
    "#ef808c",
    "#9bd994",
    "#e8cb80",
    "#83aef4",
    "#c99de9",
    "#74d6ce",
    "#d8dce4",
    "#848c99",
    "#ff9fa2",
    "#adf3a6",
    "#ffda89",
    "#a5caff",
    "#deb4ff",
    "#85eae7",
    "#ffffff",
)
BG = QColor("#17191e")
FG = QColor("#e5e7ed")


def color(spec, default):
    if spec is None:
        return default
    kind, value = spec
    if kind == "rgb":
        return QColor(*value)
    if value < 16:
        return QColor(ANSI[value])
    if value >= 232:
        return QColor(*([8 + 10 * (value - 232)] * 3))
    ramp = (0, 95, 135, 175, 215, 255)
    return QColor(*(ramp[(value - 16) // scale % 6] for scale in (36, 6, 1)))


def selection(root, paths):
    parents = {path.parent for path in paths}
    cwd = parents.pop() if len(parents) == 1 else root
    return [str(cwd), [str(path) for path in paths]]


class ShellPanel(QDockWidget):
    def __init__(self, browser):
        super().__init__("Xonsh", browser)
        self.browser = browser
        self.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.setStyleSheet(
            "QDockWidget::title { background: #242831; color: #c4cedc; padding: 4px 10px; }"
        )
        self.screen = Screen(self)
        self.setWidget(self.screen)
        browser.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self)
        self.hide()

    def open_selection(self, context):
        self.show()
        self.screen.setFocus()
        if self.screen.child is None:
            try:
                self.screen.start(context)
            except OSError as error:
                self.screen.stop()
                self.dismiss()
                self.browser.statusBar().showMessage(str(error), 6000, warning=True)
        elif not self.screen.typing:
            self.screen.pending = context
        elif self.screen.ready:
            self.screen.fill(context)
        else:
            self.browser.statusBar().showMessage(
                "Resumed terminal · selection unchanged", 3500
            )

    def dismiss(self):
        if self.screen.child:
            self.screen.early_keys.clear()
        self.hide()
        self.browser.current().tree.setFocus()

    def closeEvent(self, event):
        self.dismiss()
        event.accept()


class Screen(QWidget):
    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.offset = 0
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        font = QFont("SauceCodePro Nerd Font Mono", 14)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        metrics = QFontMetrics(font)
        self.cw = metrics.horizontalAdvance("M")
        self.ch = metrics.height() + 2
        self.setMinimumHeight(4 * self.ch + 12)
        self.child = self.master = self.term = None
        self.channel = QLocalSocket(self)
        self.channel.readyRead.connect(self.messages)
        self.timeout = QTimer(self, interval=10000, singleShot=True)
        self.timeout.timeout.connect(self.prompt_timeout)
        self.poll = QTimer(self, interval=150)
        self.poll.timeout.connect(self.check_exit)
        self.ready = False

    @property
    def busy(self):
        return self.child is not None and self.typing and not self.ready

    def sizeHint(self):
        return QSize(700, self.ch * 10 + 12)

    def grid(self):
        return max(2, (self.width() - 20) // self.cw), max(
            2, (self.height() - 12) // self.ch
        )

    def start(self, context):
        cols, rows = self.grid()
        self.term = Terminal(cols, rows)
        self.term.on_reply(self.send)
        self.pending = context
        self.queue = bytearray()
        self.early_keys = bytearray()
        self.typing = False
        self.ready = False
        self.offset = 0
        self.panel.setWindowTitle(":  Xonsh · starting…")
        self.master, slave = os.openpty()
        try:
            termios.tcsetwinsize(slave, (rows, cols))
            os.set_blocking(self.master, False)
            env = {
                k: v
                for k, v in os.environ.items()
                if not k.startswith(
                    (
                        "ITERM_",
                        "ITERM2_",
                        "PYTHON",
                        "VIRTUAL_ENV",
                        "TERM_PROGRAM",
                        "__PYVENV_LAUNCHER__",
                        "PIP_ROT_FILE",
                    )
                )
            }
            env.update(TERM="xterm-256color", COLORTERM="truecolor", PWD=context[0])
            here = Path(__file__).resolve().parent
            parent, child = socket.socketpair()
            with parent, child:
                self.child = subprocess.Popen(
                    [
                        here / ".venv/bin/python",
                        "-IS",
                        here / "shell_child.py",
                        str(slave),
                        str(child.fileno()),
                    ],
                    pass_fds=(slave, child.fileno()),
                    cwd=context[0],
                    env=env,
                )
                self.channel.setSocketDescriptor(parent.detach())
        finally:
            os.close(slave)
        self.reader = QSocketNotifier(self.master, QSocketNotifier.Type.Read, self)
        self.reader.activated.connect(self.read)
        self.writer = QSocketNotifier(self.master, QSocketNotifier.Type.Write, self)
        self.writer.setEnabled(False)
        self.writer.activated.connect(self.flush)
        self.poll.start()
        self.timeout.start()

    def prompt_timeout(self):
        self.stop()
        self.panel.dismiss()
        self.panel.browser.statusBar().showMessage(
            "No Xonsh prompt response · check ~/.config/xonsh/rc.d/pip-rot.py",
            8000,
            warning=True,
        )

    def messages(self):
        while self.channel.canReadLine():
            msg = bytes(self.channel.readLine()).strip()
            self.ready = msg in (b"ready", b"filled", b"error")
            if self.ready and self.pending:
                self.fill(self.pending)
                continue
            self.timeout.stop()
            if msg == b"filled" and self.early_keys:
                self.send(bytes(self.early_keys))
            self.early_keys.clear()
            if msg == b"error":
                self.panel.browser.statusBar().showMessage(
                    "Could not enter directory", 5000, warning=True
                )
            self.typing = True
            self.panel.setWindowTitle(
                ":  Xonsh · Esc to tree"
                if self.ready
                else ":  Xonsh · running · Esc to hide"
            )

    def fill(self, context):
        self.offset = 0
        self.pending = None
        self.ready = self.typing = False
        self.timeout.start()
        self.channel.write(json.dumps(context).encode() + b"\n")

    def read(self):
        try:
            data = os.read(self.master, 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self.reader.setEnabled(False)
            return
        self.term.feed(data)
        self.update()

    def send(self, data):
        self.queue.extend(data)
        self.flush()

    def flush(self):
        try:
            del self.queue[: os.write(self.master, self.queue)]
        except BlockingIOError:
            pass
        except OSError:
            self.queue.clear()
        self.writer.setEnabled(bool(self.queue))

    def check_exit(self):
        if self.child and self.child.poll() is not None:
            if self.child.returncode:
                self.panel.browser.statusBar().showMessage(
                    f"Xonsh exited with status {self.child.returncode}",
                    6000,
                    warning=True,
                )
            self.stop()
            if self.panel.isVisible():
                self.panel.dismiss()

    def stop(self):
        self.timeout.stop()
        self.poll.stop()
        if self.child:
            for notifier in (self.reader, self.writer):
                notifier.setEnabled(False)
                notifier.deleteLater()
            self.channel.abort()
        if self.master is not None:
            os.close(self.master)
            self.master = None
        if self.child:
            try:
                self.child.wait(timeout=0.3)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait()
            self.child = None
        if self.term:
            self.term.close()
            self.term = None

    def resizeEvent(self, event):
        if self.child:
            cols, rows = self.grid()
            self.term.resize(cols, rows, self.cw, self.ch)
            termios.tcsetwinsize(self.master, (rows, cols))

    def event(self, event):
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and not event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            event.accept()
            return True
        if event.type() == QEvent.Type.KeyPress and event.key() in (
            Qt.Key.Key_Tab,
            Qt.Key.Key_Backtab,
        ):
            self.keyPressEvent(event)
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        key, mods = event.key(), event.modifiers()
        if (
            self.term
            and key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown)
            and mods & Qt.KeyboardModifier.ShiftModifier
        ):
            self.scroll(self.term.size[1] * (1 if key == Qt.Key.Key_PageUp else -1))
            return
        if self.offset:
            self.scroll(-self.offset)
        if key == Qt.Key.Key_Escape and not mods:
            self.panel.dismiss()
            return
        if not self.child:
            return
        if mods & Qt.KeyboardModifier.ControlModifier:
            if key == Qt.Key.Key_V and self.term.mode(2004):
                text = QApplication.clipboard().text().replace("\x1b", "")
                self.input_bytes(b"\x1b[200~" + text.encode() + b"\x1b[201~")
            return
        if mods & Qt.KeyboardModifier.MetaModifier and 64 <= key <= 95:
            self.input_bytes(bytes([key - 64]))
            return
        codes = {
            Qt.Key.Key_Escape: "\x1b",
            Qt.Key.Key_Return: "\r",
            Qt.Key.Key_Enter: "\r",
            Qt.Key.Key_Backspace: "\x7f",
            Qt.Key.Key_Tab: "\t",
            Qt.Key.Key_Backtab: "\x1b[Z",
            Qt.Key.Key_Delete: "\x1b[3~",
            Qt.Key.Key_Up: "\x1b[A",
            Qt.Key.Key_Down: "\x1b[B",
            Qt.Key.Key_Right: "\x1b[C",
            Qt.Key.Key_Left: "\x1b[D",
            Qt.Key.Key_Home: "\x1b[H",
            Qt.Key.Key_End: "\x1b[F",
            Qt.Key.Key_PageUp: "\x1b[5~",
            Qt.Key.Key_PageDown: "\x1b[6~",
        }
        text = codes.get(key, event.text())
        if text:
            self.input_bytes(text.encode())

    def input_bytes(self, data):
        if self.typing:
            self.send(data)
        else:
            # A fast :foo can arrive before the first prompt. Never write it to
            # the PTY before Xonsh has acknowledged the selected arguments.
            self.early_keys.extend(data)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta:
            self.scroll((1 if delta > 0 else -1) * max(1, abs(delta) // 40))

    def scroll(self, delta):
        if self.term:
            self.offset = max(0, self.offset + delta)
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), BG)
        if not self.term:
            return
        cols, rows = self.term.size
        ascent = self.fontMetrics().ascent()
        if self.offset:
            history = self.term.contents().split("\n")
            self.offset = min(self.offset, max(0, len(history) - rows))
            if self.offset:
                painter.setPen(FG)
                for row, line in enumerate(history[-self.offset - rows : -self.offset]):
                    painter.drawText(10, 6 + row * self.ch + ascent, line)
                return
        for row, line in enumerate(self.term.text().split("\n")):
            col = 0
            y = 6 + row * self.ch
            for char in unicodedata.normalize("NFC", line):
                if col >= cols:
                    break
                x = 10 + col * self.cw
                style = self.term.style(col, row)
                fg = color(style["fg"], FG)
                bg = color(style["bg"], BG)
                if style["inverse"]:
                    fg, bg = bg, fg
                cells = 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
                if bg != BG:
                    painter.fillRect(x, y, cells * self.cw, self.ch, bg)
                if not style["invisible"]:
                    painter.setPen(fg)
                    painter.drawText(x, y + ascent, char)
                col += cells
        if self.hasFocus() and self.term.mode(25):
            x, y = self.term.cursor
            painter.fillRect(
                10 + x * self.cw, 6 + y * self.ch, 2, self.ch, QColor("#8ce6b0")
            )

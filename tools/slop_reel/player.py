"""libmpv rendering in Qt's OpenGL context (no foreign-window embedding)."""

import ctypes.util
import locale
from pathlib import Path

# Homebrew and Nix may expose libmpv outside dyld's default search paths.
if not ctypes.util.find_library("mpv"):
    for candidate in (
        Path.home() / ".nix-profile/lib/libmpv.dylib",
        Path("/opt/homebrew/lib/libmpv.dylib"),
    ):
        if candidate.exists():
            original_find = ctypes.util.find_library
            ctypes.util.find_library = (
                lambda name, candidate=candidate, original_find=original_find: (
                    str(candidate) if name == "mpv" else original_find(name)
                )
            )
            break
try:
    import mpv
finally:
    if "original_find" in globals():
        ctypes.util.find_library = original_find
from PySide6.QtCore import Qt, Signal
from PySide6.QtOpenGLWidgets import QOpenGLWidget


def handle_speed_key(event, set_speed):
    if not event.modifiers() & Qt.KeyboardModifier.ControlModifier:
        return False
    key = event.key()
    if key == Qt.Key.Key_0:
        set_speed(0)
    elif key in (Qt.Key.Key_Equal, Qt.Key.Key_Plus, Qt.Key.Key_Minus):
        if not event.isAutoRepeat():
            set_speed(-1 if key == Qt.Key.Key_Minus else 1)
    else:
        return False
    return True


class Player(QOpenGLWidget):
    redraw = Signal()
    failed = Signal(str)
    navigation = Signal(str, dict)
    loaded = Signal()

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.path = str(path)
        # QApplication applies the user's locale after python-mpv's import-time
        # reset. libmpv requires C numeric parsing for its entire lifetime.
        locale.setlocale(locale.LC_NUMERIC, "C")
        self.engine = mpv.MPV(
            vo="libmpv",
            pause=True,
            keep_open=True,
            input_default_bindings=False,
            input_vo_keyboard=False,
            config=False,
            terminal=False,
        )
        self.engine.event_callback("file-loaded")(lambda event: self.loaded.emit())
        self.renderer = None
        self.error = None
        self.redraw.connect(self.update, Qt.ConnectionType.QueuedConnection)
        self.setMinimumSize(480, 270)

    def initializeGL(self):
        try:
            self.proc_address = mpv.MpvGlGetProcAddressFn(
                lambda _, name: self.context().getProcAddress(name.decode())
            )
            self.renderer = mpv.MpvRenderContext(
                self.engine,
                "opengl",
                opengl_init_params={"get_proc_address": self.proc_address},
            )
            self.renderer.update_cb = self.redraw.emit
            self.engine.play(self.path)
        except Exception as exc:
            self.error = str(exc)
            self.failed.emit(self.error)

    def paintGL(self):
        if self.renderer:
            ratio = self.devicePixelRatioF()
            self.renderer.render(
                flip_y=True,
                opengl_fbo={
                    "fbo": self.defaultFramebufferObject(),
                    "w": int(self.width() * ratio),
                    "h": int(self.height() * ratio),
                },
            )

    @property
    def position(self):
        return self.engine.time_pos or 0.0

    def seek(self, seconds):
        self.navigation.emit("seek", {"target_ms": round(max(0, seconds) * 1000)})
        self.engine.seek(max(0, seconds), "absolute+exact")

    def step(self, direction):
        self.navigation.emit("frame_step", {"direction": direction})
        self.engine.pause = True
        self.engine.command("frame-step" if direction > 0 else "frame-back-step")

    @property
    def speed(self):
        return float(self.engine.speed or 1.0)

    def change_speed(self, direction):
        self.engine.speed = max(0.5, round(self.speed * 2 + direction) / 2)
        return self.speed

    def reset_speed(self):
        self.engine.speed = 1.0
        return self.speed

    def close_player(self):
        if self.renderer:
            self.makeCurrent()
            # Keep the ctypes callback alive until libmpv stops the render thread.
            # Assigning update_cb replaces its Python wrapper before the native
            # setter synchronizes with an in-flight draw_frame callback.
            self.renderer.free()
            self.renderer = None
            self.doneCurrent()
        self.engine.terminate()

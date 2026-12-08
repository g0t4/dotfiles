"""Spotlight a rect on screen: colored frame plus optional label.

Handy for "click here" style attention drawing when explaining an app.
Two engines:

- ``hs``: drive Hammerspoon's ``hs.canvas`` over ``hs -c``; no resident process
- ``py``: spawn a detached PyObjC overlay that lives for ``seconds`` or until :func:`clear`
- ``auto`` (default): prefer ``hs`` when the ``hs`` CLI is on PATH, else ``py``

Example::

    from wes.spotlight import spotlight, clear

    engine = spotlight((1, 1013, 955, 48), seconds=20, label="click here")
    clear()
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import signal
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

Engine = Literal["auto", "hs", "py"]
Rect = Sequence[float] | dict[str, float]

COLORS: dict[str, tuple[int, int, int]] = {
    "red": (255, 0, 0),
    "green": (0, 200, 0),
    "blue": (0, 120, 255),
    "yellow": (255, 210, 0),
    "orange": (255, 140, 0),
    "magenta": (255, 0, 200),
    "cyan": (0, 220, 220),
    "white": (255, 255, 255),
    "black": (0, 0, 0),
}

_PIDFILE = Path("/tmp/wes_spotlight.pid")
_HS_CLEAR_LUA = (
    "if _G.wes_spotlight and _G.wes_spotlight.frame then "
    "_G.wes_spotlight.frame:delete(); _G.wes_spotlight.frame = nil end"
)


def parse_color(value: str | Sequence[int]) -> tuple[int, int, int]:
    """Accept a color name, ``#rrggbb`` hex, or an (r, g, b) 0-255 tuple."""
    if isinstance(value, str):
        text = value.strip().lower()
        if text in COLORS:
            return COLORS[text]
        if text.startswith("#") and len(text) == 7:
            return tuple(int(text[i : i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]
        raise ValueError(f"unknown color: {value!r}")
    red, green, blue = (int(channel) for channel in value)
    return (red, green, blue)


def _to_hex(color: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*color)


def _normalize_rect(rect: Rect) -> tuple[float, float, float, float]:
    if isinstance(rect, dict):
        return (rect["x"], rect["y"], rect["w"], rect["h"])
    x, y, w, h = rect
    return (float(x), float(y), float(w), float(h))


def lua_string(value: str) -> str:
    """Quote and escape a Python string as a Lua string literal."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def _lua_color(color: tuple[int, int, int]) -> str:
    red, green, blue = (channel / 255 for channel in color)
    return "{red=%.3f, green=%.3f, blue=%.3f, alpha=1}" % (red, green, blue)


def build_hs_lua(
    rect: tuple[float, float, float, float],
    color: tuple[int, int, int],
    width: float,
    label: str | None,
    label_color: tuple[int, int, int],
    seconds: float | None,
) -> str:
    """Build the ``hs -c`` Lua source that shows (and auto-clears) the frame."""
    x, y, w, h = rect
    lines = [
        "if _G.wes_spotlight and _G.wes_spotlight.frame then _G.wes_spotlight.frame:delete() end",
        f"local c = hs.canvas.new({{x={x}, y={y}, w={w}, h={h}}})",
        "c:appendElements({type=\"rectangle\", action=\"stroke\", "
        f"strokeColor={_lua_color(color)}, strokeWidth={width}}})",
    ]
    if label:
        lines.append(
            "c:appendElements({type=\"text\", text="
            + lua_string(label)
            + ", textColor="
            + _lua_color(label_color)
            + ", textFontSize=14, textAlignment=\"left\", frame={x=8, y=4, width="
            + str(w - 16)
            + ", height="
            + str(h - 8)
            + "}})"
        )
    lines.append("c:show()")
    if seconds:
        lines.append(
            "hs.timer.doAfter("
            + str(seconds)
            + ", function() if _G.wes_spotlight and _G.wes_spotlight.frame == c then c:delete() end end)"
        )
    lines.append("_G.wes_spotlight = _G.wes_spotlight or {}; _G.wes_spotlight.frame = c")
    lines.append("print(\"spotlight: hs engine\")")
    return "\n".join(lines)


def _resolve_engine(engine: Engine) -> str:
    if engine == "auto":
        return "hs" if shutil.which("hs") else "py"
    return engine


def _run_hs(lua_source: str) -> None:
    result = subprocess.run(["hs", "-c", lua_source], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"hs -c failed: {result.stderr.strip()}")


def _spawn_overlay(
    rect: tuple[float, float, float, float],
    color: tuple[int, int, int],
    width: float,
    label: str | None,
    label_color: tuple[int, int, int],
    seconds: float | None,
) -> None:
    """Start the detached PyObjC overlay; it owns its own window lifetime."""
    overlay = Path(__file__).resolve().parent / "_overlay.py"
    args = [
        str(rect[0]), str(rect[1]), str(rect[2]), str(rect[3]),
        "--color", _to_hex(color),
        "--width", str(width),
        "--label-color", _to_hex(label_color),
        "--pidfile", str(_PIDFILE),
    ]
    if label:
        args += ["--label", label]
    if seconds:
        args += ["--seconds", str(seconds)]

    if importlib.util.find_spec("AppKit") is not None:
        command = [sys.executable, str(overlay), *args]
    else:
        uv = shutil.which("uv")
        if uv is None:
            raise RuntimeError(
                "py engine needs PyObjC in the current env or uv on PATH"
            )
        command = ["uv", "run", "--no-project", "--with", "pyobjc", "python", str(overlay), *args]
    subprocess.Popen(
        command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def spotlight(
    rect: Rect,
    *,
    color: str | Sequence[int] = "red",
    width: float = 4,
    seconds: float | None = 15,
    label: str | None = None,
    label_color: str | Sequence[int] = "white",
    engine: Engine = "auto",
) -> str:
    """Draw the frame; returns which engine was used."""
    normalized = _normalize_rect(rect)
    used = _resolve_engine(engine)
    rgb = parse_color(color)
    label_rgb = parse_color(label_color)
    if used == "hs":
        _run_hs(build_hs_lua(normalized, rgb, width, label, label_rgb, seconds))
    else:
        _spawn_overlay(normalized, rgb, width, label, label_rgb, seconds)
    return used


def clear() -> None:
    """Remove spotlight frames left by either engine (idempotent)."""
    try:
        pid = int(_PIDFILE.read_text())
        _PIDFILE.unlink()
    except (OSError, ValueError):
        pid = None
    if pid is not None:
        try:
            os.kill(pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
    if shutil.which("hs"):
        subprocess.run(["hs", "-c", _HS_CLEAR_LUA], capture_output=True, text=True)

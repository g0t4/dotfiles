"""Cross-platform clipboard text helpers.

Prefer this module (``wes.clippy``) over shelling out to ``xclip``/``xsel``
directly. The strategy mirrors the ``pbcopy``/``pbpaste`` shims in
``.config/xonsh/rc.d/pbcopy-specific.xsh`` so Python tools behave the same
way the default/login xonsh shell does, locally and over SSH:

1. macOS: native ``pbcopy``/``pbpaste``.
2. Remote (``SSH_CLIENT`` set): OSC 52 escape sequences via ``osc``
   (dusters/osc). ``osc copy`` pushes text through the terminal to your
   local machine's clipboard. Note: ``osc paste`` queries the terminal,
   but most terminals do not answer OSC 52 queries, so paste over plain
   SSH generally cannot work — use ``osc copy`` for the copy direction
   (this matches the pbcopy/pbpaste shims in the xonsh config).
3. Linux: ``wl-copy``/``wl-paste``, then ``xclip``, then ``xsel``.

Example::

    from wes.clippy import copy, paste

    copy("hello")
    assert paste() == "hello"
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys

__all__ = ["copy", "paste", "detect_backend", "ClipboardError"]


class ClipboardError(RuntimeError):
    """Raised when no clipboard backend is available or a command fails."""


def _is_remote() -> bool:
    return bool(os.environ.get("SSH_CLIENT"))


def _osc_kwargs() -> dict:
    """osc writes escapes to a tty and needs TERM. When stdin is a tty we
    pass TERM through; otherwise there is no terminal to write escapes to
    and osc will fail (run interactive, e.g. over ``ssh -t``, to copy)."""
    if shutil.which("osc") is None:
        return {}
    kwargs: dict = {}
    env = os.environ.copy()
    env.setdefault("TERM", "xterm-256color")
    kwargs["env"] = env
    return kwargs


def detect_backend() -> str:
    """Return the backend command list this environment would use.

    ``"copy"`` and ``"paste"`` are detected independently since e.g.
    ``wl-copy`` and ``wl-paste`` can be missing in isolation. Raises
    :class:`ClipboardError` when nothing suitable is found.
    """
    if platform.system() == "Darwin":
        if shutil.which("pbcopy"):
            return "macos"
    if _is_remote():
        if shutil.which("osc"):
            return "osc52"
        if shutil.which("osc-copy"):
            return "osc52-copy"
    if shutil.which("wl-copy") and shutil.which("wl-paste"):
        return "wayland"
    if shutil.which("xclip"):
        return "xclip"
    if shutil.which("xsel"):
        return "xsel"
    raise ClipboardError(
        "no clipboard backend found (tried pbcopy/pbpaste, osc (SSH), "
        "wl-copy/wl-paste, xclip, xsel)"
    )


def _copy_command() -> list[str]:
    if platform.system() == "Darwin" and shutil.which("pbcopy"):
        return ["pbcopy"]
    if _is_remote():
        if shutil.which("osc"):
            return ["osc", "copy"]
        if shutil.which("osc-copy"):
            return ["osc-copy"]
    if shutil.which("wl-copy"):
        return ["wl-copy"]
    if shutil.which("xclip"):
        return ["xclip", "-selection", "clipboard"]
    if shutil.which("xsel"):
        return ["xsel", "--clipboard", "--input"]
    raise ClipboardError("no copy backend found; see wes.clippy.detect_backend")


def _paste_command() -> list[str]:
    if platform.system() == "Darwin" and shutil.which("pbpaste"):
        return ["pbpaste"]
    if _is_remote():
        if shutil.which("osc"):
            return ["osc", "paste"]
    if shutil.which("wl-paste"):
        return ["wl-paste", "--no-newline"]
    if shutil.which("xclip"):
        return ["xclip", "-selection", "clipboard", "-out"]
    if shutil.which("xsel"):
        return ["xsel", "--clipboard", "--output"]
    raise ClipboardError("no paste backend found; see wes.clippy.detect_backend")


def copy(text: str) -> None:
    """Copy ``text`` to the system clipboard. Raises ClipboardError on failure."""
    result = subprocess.run(_copy_command(), input=text, text=True, **_osc_kwargs())
    if result.returncode:
        raise ClipboardError(f"copy failed: {_copy_command()} exited {result.returncode}")


def paste() -> str:
    """Return the current clipboard text. Raises ClipboardError on failure.

    Over SSH via OSC 52, most terminals will not respond to clipboard
    queries, so this usually fails there; copy direction still works.
    """
    command = _paste_command()
    result = subprocess.run(command, capture_output=True, text=True, **_osc_kwargs())
    if result.returncode:
        detail = result.stderr.strip() if result.stderr else f"exited {result.returncode}"
        raise ClipboardError(f"paste failed: {' '.join(command)} {detail}")
    return result.stdout


def main(argv: list[str] | None = None) -> int:
    """Tiny CLI: ``python -m wes.clippy [text...]`` copies args/stdin,
    ``python -m wes.clippy --paste`` prints the clipboard."""
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if argv and argv[0] in {"--paste", "-p"}:
            print(paste(), end="")
        elif argv:
            copy(" ".join(argv))
        else:
            copy(sys.stdin.read())
    except ClipboardError as error:
        print(f"clippy: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

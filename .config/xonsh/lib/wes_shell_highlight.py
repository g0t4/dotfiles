"""Share the Wes palette and the lazy Neovim worker within a shell."""

import atexit
from functools import lru_cache
from threading import Lock


class HighlightWorker:
    def __init__(self):
        self._session = None
        self._lock = Lock()

    def session(self, environment):
        from wes.syntax.neovim_highlight import NeovimSession

        with self._lock:
            if self._session is None:
                self._session = NeovimSession(env=environment())
                atexit.register(self._session.close)
            return self._session


shell_highlight = HighlightWorker()


@lru_cache(maxsize=1)
def _load_palette(path, mtime):
    from wes.syntax import load_palette

    return load_palette(path)


def shell_palette():
    from wes.syntax import DEFAULT_PALETTE

    return _load_palette(DEFAULT_PALETTE, DEFAULT_PALETTE.stat().st_mtime_ns)


def prompt_color(role, fallback, *, bold=False):
    try:
        color = shell_palette()[role]
    except (ImportError, OSError, ValueError, KeyError):
        color = fallback
    return "{" + ("BOLD_" if bold else "") + color + "}"

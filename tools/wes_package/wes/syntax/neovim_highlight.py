"""Use the active Neovim queries and highlight groups for the terminal preview."""

from __future__ import annotations

import json
from functools import cache
from heapq import heappop, heappush
import os
from pathlib import Path
import select
import subprocess
from threading import Lock

from .span_cache import SpanCache


COMMAND = [
    "nvim", "--headless", "-i", "NONE", "-n",
    "-c", "lua dofile(vim.env.WES_HIGHLIGHT_SCRIPT)", "-c", "qa!",
]
TIMEOUT = 10


def bridge_environment(*, session=False, env=None):
    return {
        **(os.environ if env is None else env),
        "WES_HIGHLIGHT_SCRIPT": str(Path(__file__).with_suffix(".lua")),
        "WES_HIGHLIGHT_SESSION": "1" if session else "0",
    }


def inspect_source(source: str, language: str | None, colors: dict[str, str], *, filename: Path,
                   session: NeovimSession | None = None, refresh_cache: bool = False) -> dict:
    request = {"source": source, "colors": colors, "filename": str(filename)}
    if language is not None:
        request["language"] = language.lower()
    if session is None:
        return _inspect_with_cache(request, run_bridge, SpanCache(os.environ), refresh_cache)
    return _inspect_with_cache(request, session.request, session.span_cache, refresh_cache)


def _inspect_with_cache(request, run, cache, refresh):
    entry = cache.entry(request) if cache is not None else None
    if entry is None:
        return run(request)
    if not refresh and (result := cache.read(entry)) is not None:
        return result
    result = run({**request, "cache_dependencies": True})
    dependencies = result.pop("cache_dependencies", None)
    if dependencies is not None and "spans" in result:
        cache.write(entry, result, dependencies)
    return result


def inventory() -> dict:
    return run_bridge({"inventory": True})


def run_bridge(request: dict) -> dict:
    try:
        result = subprocess.run(
            COMMAND,
            input=json.dumps(request),
            env=bridge_environment(),
            capture_output=True, text=True, timeout=TIMEOUT,
        )
    except FileNotFoundError:
        return {"reason": "Neovim executable unavailable", "query_files": []}
    except subprocess.TimeoutExpired:
        return {"reason": "Neovim startup or highlighting timed out", "query_files": []}
    try:
        if result.returncode == 0:
            return json.loads(result.stdout)
    except ValueError:
        pass
    reason = result.stderr.strip() or "Neovim returned no highlight data"
    return {"reason": reason, "query_files": []}


class NeovimSession:
    """Reuse one headless Neovim process for successive source blocks."""

    def __init__(self, *, env=None, cache_spans=False):
        self._env = env
        self._process = None
        self._lock = Lock()
        self.span_cache = SpanCache(os.environ if env is None else env) if cache_spans else None

    def request(self, request: dict) -> dict:
        with self._lock:
            try:
                if self._process is not None and self._process.poll() is not None:
                    self._close()
                if self._process is None:
                    self._process = subprocess.Popen(
                        COMMAND, env=bridge_environment(session=True, env=self._env),
                        text=True, encoding="utf-8", start_new_session=True,
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    )
                process = self._process
                process.stdin.write(json.dumps(request) + "\n")
                process.stdin.flush()
                if not select.select([process.stdout], [], [], TIMEOUT)[0]:
                    raise TimeoutError("Neovim startup or highlighting timed out")
                return json.loads(process.stdout.readline())
            except FileNotFoundError:
                reason = "Neovim executable unavailable"
            except (OSError, ValueError) as error:
                reason = f"Neovim highlighting session failed: {error}"
            except KeyboardInterrupt:
                self._close()
                raise
            self._close()
            return {"reason": reason, "query_files": []}

    def _close(self):
        if (process := self._process) is None:
            return
        self._process = None
        try:
            process.stdin.close()
        except BrokenPipeError:
            pass
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        process.stdout.close()

    def close(self):
        with self._lock:
            self._close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def highlighted_spans(source: str, colors: dict[str, str], result: dict, *, grayscale: bool = False):
    from . import grayscale_color

    to_gray = cache(grayscale_color)
    raw = source.encode()
    starts = {}
    boundaries = {0, len(raw)}
    for order, (start, end, priority, capture, color, *background) in enumerate(result["spans"]):
        if start < end:
            starts.setdefault(start, []).append((-priority, -order, end, capture, color, *background))
            boundaries.update((start, end))
    active = []
    ordered = sorted(boundaries)
    for start, end in zip(ordered, ordered[1:]):
        for match in starts.get(start, ()):
            heappush(active, match)
        while active and active[0][2] <= start:
            heappop(active)
        capture, color, *background = active[0][3:] if active else ("text", colors["text"])
        if grayscale:
            color, *background = map(to_gray, (color, *background))
        style = f"{color} on {background[0]}" if background else color
        yield capture, style, raw[start:end].decode("utf-8")


def render_spans(spans, *, line_numbers: bool = False) -> str:
    @cache
    def escapes(style: str) -> tuple[str, str]:
        foreground, _, background = style.partition(" on ")

        def rgb(color: str) -> str:
            return ";".join(str(int(color[i:i + 2], 16)) for i in (1, 3, 5))

        start = f"\x1b[38;2;{rgb(foreground)}m"
        if background:
            return start + f"\x1b[48;2;{rgb(background)}m", "\x1b[39;49m"
        return start, "\x1b[39m"

    def render(style: str, value: str) -> str:
        start, reset = escapes(style)
        return "\n".join(f"{start}{part}{reset}" if part else "" for part in value.split("\n"))

    rendered = "".join(render(style, value) for _, style, value in spans)
    if line_numbers and rendered:
        lines = rendered.removesuffix("\n").split("\n")
        width = len(str(len(lines)))
        numbered = "\n".join(f"{number:{width}} {line}" for number, line in enumerate(lines, 1))
        return numbered + ("\n" if rendered.endswith("\n") else "")
    return rendered

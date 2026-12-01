"""Use the active Neovim queries and highlight groups for the terminal preview."""

import json
from functools import cache
from heapq import heappop, heappush
import os
from pathlib import Path
import subprocess

def inspect_source(source: str, language: str | None, colors: dict[str, str], *, filename: Path) -> dict:
    request = {"source": source, "colors": colors, "filename": str(filename)}
    if language is not None:
        request["language"] = language.lower()
    return run_bridge(request)


def inventory() -> dict:
    return run_bridge({"inventory": True})


def run_bridge(request: dict) -> dict:
    script = Path(__file__).with_suffix(".lua")
    try:
        result = subprocess.run(
            ["nvim", "--headless", "-i", "NONE", "-n",
             "-c", "lua dofile(vim.env.WES_HIGHLIGHT_SCRIPT)", "-c", "qa!"],
            input=json.dumps(request),
            env={**os.environ, "WES_HIGHLIGHT_SCRIPT": str(script)},
            capture_output=True, text=True, timeout=10,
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


def highlighted_spans(source: str, colors: dict[str, str], result: dict, *, grayscale: bool = False):
    from . import grayscale_color

    to_gray = cache(grayscale_color)
    raw = source.encode()
    starts = {}
    boundaries = {0, len(raw)}
    for order, (start, end, priority, capture, color) in enumerate(result["spans"]):
        if start < end:
            starts.setdefault(start, []).append((-priority, -order, end, capture, color))
            boundaries.update((start, end))
    active = []
    ordered = sorted(boundaries)
    for start, end in zip(ordered, ordered[1:]):
        for match in starts.get(start, ()):
            heappush(active, match)
        while active and active[0][2] <= start:
            heappop(active)
        capture, color = active[0][3:] if active else ("text", colors["text"])
        if grayscale:
            color = to_gray(color)
        yield capture, color, raw[start:end].decode("utf-8")


def render_spans(spans, *, line_numbers: bool = False) -> str:
    @cache
    def foreground(color: str) -> str:
        red, green, blue = (int(color[i:i + 2], 16) for i in (1, 3, 5))
        return f"\x1b[38;2;{red};{green};{blue}m"

    rendered = "".join(
        "\n".join(f"{foreground(color)}{part}\x1b[39m" if part else "" for part in value.split("\n"))
        for _, color, value in spans
    )
    if line_numbers and rendered:
        lines = rendered.removesuffix("\n").split("\n")
        width = len(str(len(lines)))
        numbered = "\n".join(f"{number:{width}} {line}" for number, line in enumerate(lines, 1))
        return numbered + ("\n" if rendered.endswith("\n") else "")
    return rendered

"""Use the active Neovim queries and highlight groups for the terminal preview."""

import json
import os
from pathlib import Path
import subprocess

from .tree_sitter_highlight import resolve_spans


def inspect_source(source: str, language: str, colors: dict[str, str]) -> dict:
    script = Path(__file__).with_suffix(".lua")
    try:
        result = subprocess.run(
            ["nvim", "--headless", "-i", "NONE", "-n",
             "-c", "lua dofile(vim.env.WES_HIGHLIGHT_SCRIPT)", "-c", "qa!"],
            input=json.dumps({"source": source, "language": language, "colors": colors}),
            env={**os.environ, "WES_HIGHLIGHT_SCRIPT": str(script)},
            capture_output=True, text=True, timeout=10, check=False,
        )
    except FileNotFoundError:
        return {"reason": "Neovim executable unavailable", "query_files": []}
    except subprocess.TimeoutExpired:
        return {"reason": "Neovim startup or highlighting timed out", "query_files": []}
    try:
        return json.loads(result.stdout)
    except ValueError:
        reason = result.stderr.strip() or "Neovim returned no highlight data"
        return {"reason": reason, "query_files": []}


def highlighted_spans(source: str, colors: dict[str, str], result: dict):
    matches = (
        (start, end, (-priority, -order), capture, color)
        for order, (start, end, priority, capture, color) in enumerate(result["spans"])
    )
    return resolve_spans(source.encode(), matches, colors["text"])

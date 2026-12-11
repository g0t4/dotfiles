"""One-document envelope for preserving playlist batch boundaries on macOS."""

import json
from pathlib import Path

SUFFIX = ".slop-reel-playlist"
VERSION = 1


def consume(path):
    path = Path(path)
    data = json.loads(path.read_text())
    if data.get("version") != VERSION:
        raise ValueError("Unsupported Slop Reel playlist version")
    values = data.get("paths")
    if not isinstance(values, list) or not values or not all(
        isinstance(value, str) for value in values
    ):
        raise ValueError("Playlist must contain a non-empty path list")
    paths = [Path(value) for value in values]
    path.unlink()
    return paths

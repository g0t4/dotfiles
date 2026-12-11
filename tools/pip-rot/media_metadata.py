"""Read tool-neutral metadata produced for immutable media files."""

import json
import os
from hashlib import sha256
from pathlib import Path

TAKE_REVIEW_VERSION = "take-review-v1"


def source_key(path):
    path = Path(path).resolve()
    info = path.stat()
    return sha256(f"{path}\0{info.st_size}\0{info.st_mtime_ns}".encode()).hexdigest()


def take_review(path, cache_root=None):
    try:
        root = Path(
            cache_root
            or Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
            / "g0t4"
            / "media-metadata"
        )
        record = root / source_key(path) / f"{TAKE_REVIEW_VERSION}.json"
        return json.loads(record.read_text()) if record.is_file() else None
    except (OSError, ValueError, json.JSONDecodeError):
        return None

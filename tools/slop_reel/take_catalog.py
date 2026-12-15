"""Small review-only take index, independent of the timed chapter table."""

import argparse
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

TAG = "slop_reel_takes"
LABELS = {"love": "Love", "maybe": "Maybe", "production": "Notes", "trash": "Trash"}


@dataclass(frozen=True)
class Recording:
    number: int
    label: str
    duration: float

    @property
    def group(self):
        return self.label if self.label in ("Trash", "Notes") else "Omitted"


def parse_catalog(data):
    if not isinstance(data, dict) or not isinstance(data.get("takes"), list):
        raise TypeError("Expected a list of takes")
    result = {}
    for row in data["takes"]:
        if not isinstance(row, dict):
            raise TypeError("Invalid take")
        n = row.get("index")
        if type(n) is not int or not 0 < n <= 999999999 or n in result:
            raise ValueError("Invalid or repeated take number")
        duration = row.get("durationSec", 0)
        if type(duration) not in (float, int) or not 0 <= duration < 86400:
            raise ValueError("Invalid duration")
        label = LABELS.get(str(row.get("label")), "")
        result[n] = Recording(n, label, duration)
    return result


def load_catalog(metadata, directory):
    """Prefer the render-time snapshot. Pre-catalog movies use local session data."""
    tag = (metadata or {}).get(TAG)
    if tag:
        try:
            data = json.loads(tag)
            if isinstance(data, dict) and data.get("version") == 1:
                return parse_catalog(data)
        except (ValueError, TypeError):
            pass
    try:
        return parse_catalog(json.loads((directory / "session.json").read_text()))
    except (OSError, ValueError, TypeError):
        return {}


def metadata_args(session):
    if not session:
        return []
    catalog = parse_catalog(json.loads(Path(session).read_text()))
    labels = {v: k for k, v in LABELS.items()}
    rows = [
        {
            "index": r.number,
            "label": labels.get(r.label),
            "durationSec": round(r.duration, 3),
        }
        for r in catalog.values()
    ]
    value = json.dumps({"version": 1, "takes": rows}, separators=(",", ":"))
    return ["-metadata", f"{TAG}={value}", "-movflags", "+use_metadata_tags"]


def embed(video, session, output):
    """Add the index to a new review file, retaining existing take chapters."""
    if output.exists():
        raise FileExistsError(output)
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-n",
            "-v",
            "error",
            "-i",
            video,
            "-map",
            "0:v",
            "-map",
            "0:a?",
            "-map",
            "0:s?",
            "-map_chapters",
            "0",
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            *metadata_args(session),
            output,
        ],
        check=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Example: python take_catalog.py comp.mp4 session.json review.mp4",
    )
    parser.add_argument("video", type=Path)
    parser.add_argument("session", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    embed(args.video, args.session, args.output)

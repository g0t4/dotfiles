"""Add labeled points and ranges to a new review MP4 without re-encoding."""

import argparse
import json
import math
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

TAG = "slop_reel_highlights"


@dataclass(frozen=True, order=True)
class Highlight:
    start: float
    end: float
    text: str


def validate(rows, duration):
    if not isinstance(rows, list) or len(rows) > 500:
        raise ValueError("Expected up to 500 highlights")
    marks = []
    for row in rows:
        if not isinstance(row, dict):
            raise TypeError("Expected a highlight object")
        start, end, text = row.get("start"), row.get("end"), row.get("text")
        if not all(type(t) in (float, int) and math.isfinite(t) for t in (start, end)):
            raise ValueError("Expected finite seconds")
        if not 0 <= start <= end <= duration or start >= duration:
            raise ValueError(f"Outside timeline or reversed: {start}–{end}")
        if not isinstance(text, str) or not text.strip() or len(text) > 500:
            raise ValueError("Expected a label of 1–500 characters")
        marks.append(Highlight(start, end, " ".join(text.split())))
    return tuple(sorted(marks))


def load_highlights(metadata, duration):
    raw = (metadata or {}).get(TAG)
    if isinstance(raw, str) and len(raw) <= 100000:
        try:
            data = json.loads(raw)
            if isinstance(data, dict) and data.get("version") == 1:
                return validate(data.get("marks"), duration)
        except (TypeError, ValueError, OverflowError, RecursionError):
            pass
    return ()


def metadata_args(marks, duration):
    checked = validate([asdict(m) for m in marks], duration)
    data = {"version": 1, "marks": [asdict(m) for m in checked]}
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if len(raw.encode()) > 100000:
        raise ValueError("Highlight metadata too large")
    return ["-metadata", f"{TAG}={raw}", "-movflags", "+use_metadata_tags"]


def embed(video, output, marks):
    if output.exists():
        raise FileExistsError(output)
    duration = float(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                video,
            ]
        )
    )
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
            "-map_metadata",
            "0",
            "-map_chapters",
            "0",
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            *metadata_args(marks, duration),
            output,
        ],
        check=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Example: python review_highlights.py clip.mp4 marked.mp4 "
        '--mark 2.1 2.3 "Listen here" --point 8 "Cut to camera"',
    )
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--mark",
        nargs=3,
        action="append",
        default=[],
        metavar=("START", "END", "TEXT"),
        help="Range in edit seconds, repeatable",
    )
    parser.add_argument(
        "--point",
        nargs=2,
        action="append",
        default=[],
        metavar=("TIME", "TEXT"),
        help="Point in edit seconds, repeatable",
    )
    args = parser.parse_args()
    if not args.mark and not args.point:
        parser.error("Add at least one --mark or --point")
    try:
        marks = [Highlight(float(a), float(b), text) for a, b, text in args.mark]
        marks.extend(Highlight(float(t), float(t), text) for t, text in args.point)
        embed(args.video, args.output, marks)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))

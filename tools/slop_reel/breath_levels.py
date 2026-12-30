#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy"]
# ///
"""Compare predicted breaths to nearby narration, without modifying media."""

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from breath_detection import HOP, SAMPLE_RATE, detect_breaths, timeline_audio
from commands import Commands


@dataclass(frozen=True)
class Level:
    start: float
    end: float
    score: float
    breath_db: float
    voice_db: float

    @property
    def relative_db(self):
        return self.breath_db - self.voice_db


def measure(audio, breaths):
    """Compare the strongest 100 ms inside each prediction with active neighbors."""
    frames = len(audio) // HOP
    if frames < 10:
        return []
    chunks = audio[: frames * HOP].reshape(-1, HOP)
    power = np.mean(chunks**2, axis=1, dtype=np.float64)
    rms_db = 10 * np.log10(np.convolve(power, np.ones(10) / 10, "valid") + 1e-12)
    # Keep every 100 ms window that touches any breath or its 50 ms guard
    # out of the voice estimate, even for short or low-confidence detections.
    voice = rms_db.copy()
    fps = SAMPLE_RATE // HOP
    spans = [(round(b.start * fps), round(b.end * fps), b) for b in breaths]
    for start, end, _ in spans:
        voice[max(0, start - 14) : end + 5] = np.nan
    levels = []
    for start, end, b in spans:
        inside = rms_db[start : end - 9] if end - start >= 10 else []
        if not len(inside) or max(inside) <= -110:
            continue
        near = voice[max(0, start - 4 * fps) : end + 4 * fps : 10]
        near = near[np.isfinite(near)]
        if not len(near):
            continue
        # Reject pauses relative to the local upper speech level. Never use
        # a noise-only neighborhood as a normalization target.
        top = np.percentile(near, 95)
        active = near[near > top - 18]
        if top >= -40 and len(active) >= 5:
            levels.append(
                Level(
                    b.start,
                    b.end,
                    b.score,
                    float(max(inside)),
                    float(np.median(active)),
                )
            )
    return sorted(levels, key=lambda x: x.relative_db, reverse=True)


def analyze(path, commands):
    breaths = detect_breaths(path, commands)
    levels = []
    if breaths:
        audio = commands.output(timeline_audio(path, "-"), timeout=600)
        levels = measure(np.frombuffer(audio, "<f4"), breaths)
    return {
        "file": str(path),
        "detected": len(breaths),
        "measured": len(levels),
        "levels": [dict(asdict(x), relative_db=x.relative_db) for x in levels],
    }


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Rank predicted breaths in one cut
  uv run --script breath_levels.py cut.mp4
Compare exports with an approved recording
  uv run --script breath_levels.py --reference approved.mp4 --margin 3 edits/*.mp4
Save all measurements for a later comparison
  uv run --script breath_levels.py --json *.mp4 > breaths.json""",
    )
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument(
        "--reference",
        type=Path,
        help="use the loudest relative breath here as a reference",
    )
    parser.add_argument(
        "--margin",
        type=float,
        default=0,
        help="dB above the reference to list (default 0)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="include all measured events, ignoring the display cutoff",
    )
    args = parser.parse_args()
    if args.margin and not args.reference:
        parser.error("--margin requires --reference")
    commands = Commands()
    cutoff = None
    ref = None
    if args.reference:
        ref = analyze(args.reference, commands)
        if not ref["levels"]:
            parser.error("No measurable reference breaths")
        cutoff = ref["levels"][0]["relative_db"] + args.margin
        if not args.json:
            print(f"Showing candidates above {cutoff:.1f} dB relative to local speech")
    reports = []
    for path in args.files:
        report = analyze(path, commands)
        reports.append(report)
        if args.json:
            continue
        print(
            f"{path}  {report['measured']} of {report['detected']} predictions measured"
        )
        for row in report["levels"]:
            if cutoff is None or row["relative_db"] > cutoff:
                print(
                    f"  {row['start']:.2f}–{row['end']:.2f}s  {row['relative_db']:+.1f} dB  score {row['score']:.2f}"
                )
    if args.json:
        print(
            json.dumps(
                {"reference": ref, "cutoff_db": cutoff, "files": reports},
                indent=2,
                allow_nan=False,
            )
        )


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Reads nocursor.mov's microphone audio track and runs ffmpeg's silencedetect
filter over it, writing silence.json (list of {start, end, duration} spans,
seconds relative to the same clock as the other activity tracks).

This is meant as an input signal for a future AI cut-decision tool, not an
auto-cutter itself -- same "detect, don't auto-act" split Wes wants for
ScreenPal's silence handling.
"""
import json
import re
import subprocess
import sys
from pathlib import Path


def main():
    workdir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    video_in = workdir / "nocursor.mov"
    out_json = workdir / "silence.json"

    if not video_in.exists():
        sys.exit(f"expected {video_in} - run ./slop-recorder first")

    noise_db = sys.argv[2] if len(sys.argv) > 2 else "-30dB"
    min_duration = sys.argv[3] if len(sys.argv) > 3 else "0.5"

    cmd = ["ffmpeg", "-i", str(video_in.name), "-af", f"silencedetect=noise={noise_db}:d={min_duration}", "-f", "null", "-"]
    result = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True, check=True)

    spans = []
    pending_start = None
    for line in result.stderr.splitlines():
        m = re.search(r"silence_start:\s*([\d.]+)", line)
        if m:
            pending_start = float(m.group(1))
            continue
        m = re.search(r"silence_end:\s*([\d.]+)\s*\|\s*silence_duration:\s*([\d.]+)", line)
        if m and pending_start is not None:
            spans.append({"start": pending_start, "end": float(m.group(1)), "duration": float(m.group(2))})
            pending_start = None

    out_json.write_text(json.dumps(spans, indent=2))
    print(f"wrote {out_json} ({len(spans)} silent span(s), noise={noise_db}, min_duration={min_duration}s)")


if __name__ == "__main__":
    main()

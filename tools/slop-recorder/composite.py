#!/usr/bin/env python3
"""
Reads nocursor.mov + cursor.json + cursors/ (produced by ./slop-recorder) and burns
the real, correctly-shaped macOS cursor back in at the recorded positions,
switching images as the cursor shape changes (arrow, I-beam, resize, etc.),
producing with_cursor.mp4.

Proves the core idea: cursor (position AND shape) is just a data track,
composited back in (or not) at render time -- not pixels baked into the
source capture.
"""
import json
import subprocess
import sys
from pathlib import Path


def main():
    workdir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    video_in = workdir / "nocursor.mov"
    cursor_json = workdir / "cursor.json"
    cursors_dir = workdir / "cursors"
    manifest_json = cursors_dir / "manifest.json"
    cmds_file = workdir / "cmds.txt"
    video_out = workdir / "with_cursor.mp4"

    if not video_in.exists() or not cursor_json.exists():
        sys.exit(f"expected {video_in} and {cursor_json} - run ./slop-recorder first")
    if not manifest_json.exists():
        sys.exit(f"expected {manifest_json} - run ./slop-recorder first")

    samples = json.loads(cursor_json.read_text())
    samples.sort(key=lambda s: s["t"])
    manifest = json.loads(manifest_json.read_text())
    cursor_ids = sorted(manifest.keys())  # stable input ordering

    if not samples or not cursor_ids:
        sys.exit("no cursor track to composite")

    OFFSCREEN = -10000

    lines = []
    prev_id = None
    for s in samples:
        cid = s["cursor"]
        hotspot_x = manifest[cid]["hotspotX"]
        hotspot_y = manifest[cid]["hotspotY"]
        x = round(s["x"] - hotspot_x)
        y = round(s["y"] - hotspot_y)
        t = f'{s["t"]:.4f}'
        cmds = [f"overlay@{cid} x '{x}'", f"overlay@{cid} y '{y}'"]
        if prev_id is not None and prev_id != cid:
            # move the previously-active shape off-screen at the switch point
            cmds.append(f"overlay@{prev_id} x '{OFFSCREEN}'")
            cmds.append(f"overlay@{prev_id} y '{OFFSCREEN}'")
        # each comma-separated command needs its own target (ffmpeg sendcmd quirk)
        lines.append(f"{t} " + ", ".join(cmds) + ";")
        prev_id = cid
    cmds_file.write_text("\n".join(lines) + "\n")

    # chain one overlay stage per distinct cursor shape encountered
    stages = []
    prev_label = "v0"
    for i, cid in enumerate(cursor_ids):
        in_label = f"{i+1}:v"
        out_label = "out" if i == len(cursor_ids) - 1 else f"v{i+1}"
        stages.append(f"[{prev_label}][{in_label}]overlay@{cid}=x={OFFSCREEN}:y={OFFSCREEN}[{out_label}]")
        prev_label = out_label
    filter_complex = f"[0:v]sendcmd=f={cmds_file.name}[v0];" + ";".join(stages)

    cmd = ["ffmpeg", "-y", "-i", str(video_in.name)]
    for cid in cursor_ids:
        cmd += ["-i", f"cursors/{cid}.png"]
    cmd += ["-filter_complex", filter_complex, "-map", "[out]", "-map", "0:a?",
            "-c:a", "aac", "-b:a", "192k", "-pix_fmt", "yuv420p", video_out.name]

    subprocess.run(cmd, cwd=workdir, check=True)
    print(f"wrote {video_out} ({len(cursor_ids)} distinct cursor shape(s): {cursor_ids})")


if __name__ == "__main__":
    main()

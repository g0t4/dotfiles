"""Make zero-start video copies for editing with FFmpeg and ffprobe."""

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path


def probe(path, *options):
    return json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", *options, "-of", "json", str(path)], text=True
        )
    )


@contextmanager
def probe_rows(path, *options):
    command = ["ffprobe", "-v", "error", *options, "-of", "csv=p=0", str(path)]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as process:

        def rows():
            for line in process.stdout:
                if line.strip():
                    yield line.strip().split(",")
            if result := process.wait():
                raise subprocess.CalledProcessError(result, command)

        try:
            yield rows()
        finally:
            if process.poll() is None:
                process.terminate()


def frame_pts(path, selector, earliest=None):
    with probe_rows(
        path,
        "-select_streams",
        selector,
        "-show_frames",
        "-show_entries",
        "frame=best_effort_timestamp",
    ) as rows:
        for row in rows:
            if row[0] == "N/A":
                continue
            pts = int(row[0])
            if earliest is None or pts >= earliest:
                return pts
    raise ValueError(f"No timestamped {selector} frame at or after the trim point")


def validate(path):
    info = probe(
        path,
        "-show_entries",
        "format=start_time,duration:stream=index,codec_type,start_pts",
    )
    tracks = {track["index"]: track for track in info["streams"]}
    if Fraction(info["format"]["start_time"]) != 0:
        raise ValueError("Output container does not start at zero")
    for track in tracks.values():
        selector = "v:0" if track["codec_type"] == "video" else "a:0"
        if track["start_pts"] != 0 or frame_pts(path, selector) != 0:
            raise ValueError(f"Output {track['codec_type']} does not start at zero")

    # Stream the packet checks so validation uses bounded memory on long videos.
    seen = set()
    with probe_rows(
        path, "-show_packets", "-show_entries", "packet=stream_index,pts,dts"
    ) as rows:
        for index_text, pts_text, dts_text, *_ in rows:
            index, pts, dts = int(index_text), int(pts_text), int(dts_text)
            if min(pts, dts) < 0 or (index not in seen and (pts or dts)):
                raise ValueError(
                    f"Output stream {index} has invalid initial or negative packet timestamps"
                )
            seen.add(index)
    if seen != tracks.keys():
        raise ValueError("Output is missing packets")
    return float(info["format"]["duration"])


def normalize(source, target):
    source, target = source.resolve(strict=True), target.absolute()
    if target.exists():
        raise FileExistsError(f"Output already exists: {target}")
    streams = probe(source, "-show_streams")["streams"]
    video = next(
        (
            s
            for s in streams
            if s["codec_type"] == "video"
            and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    if video is None:
        raise ValueError("Input has no video track")
    video_base = Fraction(video["time_base"])
    audio_origin = None
    if audio:
        audio_base = Fraction(audio["time_base"])
        audio_origin = frame_pts(source, str(audio["index"])) * audio_base
    earliest = (
        math.ceil(audio_origin / video_base) if audio_origin is not None else None
    )
    video_pts = frame_pts(source, str(video["index"]), earliest)
    origin = video_pts * video_base

    command = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-copyts",
        "-i",
        str(source),
        "-map",
        f"0:{video['index']}",
        "-map_chapters",
        "-1",
        "-vf",
        f"trim=start_pts={video_pts},setpts=PTS-STARTPTS",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "16",
        "-bf",
        "0",
        "-fps_mode",
        "passthrough",
        "-enc_time_base:v",
        str(video_base),
        "-video_track_timescale",
        str(video_base.denominator),
    ]
    if audio:
        rate = int(audio["sample_rate"])
        first_sample = math.ceil(origin * rate)
        command.extend(
            [
                "-map",
                f"0:{audio['index']}",
                "-af",
                f"asettb=1/{rate},atrim=start_pts={first_sample},asetpts=PTS-STARTPTS",
                "-c:a",
                "alac",
            ]
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        output = Path(temp) / "normalized.mp4"
        subprocess.run([*command, "-movflags", "+faststart", str(output)], check=True)
        duration = validate(output)
        os.link(output, target)
    return float(origin), duration


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Example: python3 normalize_video.py --output-dir zero-start clips/*.mp4",
    )
    parser.add_argument(
        "--output-dir", type=Path, required=True, help="directory for new MP4 files"
    )
    parser.add_argument(
        "videos", type=Path, nargs="+", help="input videos, processed in order"
    )
    args = parser.parse_args()
    targets = [args.output_dir / f"{video.stem}.mp4" for video in args.videos]
    if len(set(targets)) != len(targets):
        parser.error("input filenames must have distinct stems")
    failed = False
    for source, target in zip(args.videos, targets, strict=True):
        try:
            origin, duration = normalize(source, target)
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            failed = True
            print(f"{source}: {error}", file=sys.stderr)
        else:
            print(f"{target}  {duration:.3f}s  (trimmed at source PTS {origin:.6f}s)")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())

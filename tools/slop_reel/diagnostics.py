"""Deterministic, cached audiovisual diagnostics."""

import json
import os
import re
import subprocess
from bisect import bisect_left
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

SILENCE_SECONDS = 2.0
SILENCE_DETECT_SECONDS = 0.05
SILENCE_NOISE = "-50dB"
MINIMAL_CHANGE_FRAMES_PER_SECOND = 2.0
MINIMUM_EDGE_SILENCE = 0.5
MAXIMUM_EDGE_SILENCE = 1.2


@dataclass(frozen=True)
class Diagnostic:
    severity: str
    absolute_frame_number: int
    message: str
    detector: str = "black-frame"
    start: float = 0.0
    end: float = 0.0


BLACK_FRAME = re.compile(r"frame:\s*(\d+)\s+pblack:\s*([\d.]+)")
SILENCE_EVENT = re.compile(r"silence_(start|end):\s*([\d.]+)")
AUDIO_STREAM = re.compile(r"Stream #\S+.*Audio:")


def parse_black_frames(output, times=()):
    diagnostics = []
    for frame, percent in BLACK_FRAME.findall(output):
        frame = int(frame)
        seconds = times[frame] if frame < len(times) else 0.0
        diagnostics.append(
            Diagnostic(
                "warning",
                frame,
                f"Black frame ({float(percent):g}% black)",
                start=seconds,
                end=seconds,
            )
        )
    return diagnostics


def parse_silences(output, duration):
    """Pair silencedetect events, including silence continuing to EOF."""
    intervals = []
    start = None
    for kind, value in SILENCE_EVENT.findall(output):
        seconds = float(value)
        if kind == "start":
            start = seconds
        elif start is not None:
            intervals.append((start, seconds))
            start = None
    if start is not None:
        intervals.append((start, duration))
    return intervals


def silence_diagnostics(output, times, changes):
    """Flag long silence only when the picture has little material movement."""
    if not times:
        return []
    duration = times[-1]
    diagnostics = []
    for start, end in parse_silences(output, duration):
        length = end - start
        if length <= SILENCE_SECONDS:
            continue
        overlapping = [change for change in changes if start <= change.seconds <= end]
        if len(overlapping) / length >= MINIMAL_CHANGE_FRAMES_PER_SECOND:
            continue
        frame = min(len(times) - 1, bisect_left(times, start))
        diagnostics.append(
            Diagnostic(
                "warning",
                frame,
                f"Silence with minimal picture movement ({length:.1f}s)",
                detector="silence-minimal-movement",
                start=start,
                end=end,
            )
        )
    return diagnostics


def media_duration(times):
    if len(times) < 2:
        return times[-1] if times else 0.0
    return times[-1] + max(0.0, times[-1] - times[-2])


def edge_silence_diagnostics(output, times):
    """Check publisher-required silence padding at both ends of the soundtrack."""
    if not times:
        return []
    duration = media_duration(times)
    intervals = parse_silences(output, duration)
    frame_time = duration / len(times)
    tolerance = max(0.1, frame_time * 2)
    leading = next(
        ((start, end) for start, end in intervals if start <= tolerance),
        (0.0, 0.0),
    )
    trailing = next(
        (
            (start, end)
            for start, end in reversed(intervals)
            if end >= duration - tolerance
        ),
        (duration, duration),
    )
    diagnostics = []
    for edge, (start, end), frame in (
        ("Opening", leading, 0),
        ("Closing", trailing, min(len(times) - 1, bisect_left(times, trailing[0]))),
    ):
        length = max(0.0, end - start)
        if MINIMUM_EDGE_SILENCE <= length <= MAXIMUM_EDGE_SILENCE:
            continue
        condition = "too short" if length < MINIMUM_EDGE_SILENCE else "too long"
        diagnostics.append(
            Diagnostic(
                "warning",
                frame,
                f"{edge} silence is {condition} ({length:.2f}s; require 0.5–1.2s)",
                detector=f"{edge.lower()}-silence-cap",
                start=start,
                end=end,
            )
        )
    return diagnostics


def cache_path(path, cache_dir=None):
    path = Path(path).resolve()
    stat = path.stat()
    identity = (
        f"{path}\0{stat.st_size}\0{stat.st_mtime_ns}\0audiovisual-v3\0"
        f"{SILENCE_SECONDS}\0{SILENCE_DETECT_SECONDS}\0{SILENCE_NOISE}\0"
        f"{MINIMAL_CHANGE_FRAMES_PER_SECOND}\0{MINIMUM_EDGE_SILENCE}\0"
        f"{MAXIMUM_EDGE_SILENCE}"
    )
    root = Path(
        cache_dir
        or Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
        / "slop-reel"
        / "diagnostics"
    )
    return root / f"{sha256(identity.encode()).hexdigest()}.json"


def scan(path, times, changes, commands, cache_dir=None):
    cached = cache_path(path, cache_dir)
    if cached.exists():
        return [Diagnostic(**item) for item in json.loads(cached.read_text())]
    process = commands.spawn(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-vf",
            "blackframe=amount=98:threshold=32",
            "-af",
            (
                "asetpts=PTS-STARTPTS,"
                f"silencedetect=noise={SILENCE_NOISE}:d={SILENCE_DETECT_SECONDS}"
            ),
            "-f",
            "null",
            "-",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _, error = process.communicate()
        if process.returncode:
            raise RuntimeError(error.strip() or "Diagnostic scan failed")
        diagnostics = [
            *parse_black_frames(error, times),
            *silence_diagnostics(error, times, changes),
            *(edge_silence_diagnostics(error, times) if AUDIO_STREAM.search(error) else []),
        ]
        diagnostics.sort(key=lambda item: (item.start, item.absolute_frame_number))
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps([asdict(item) for item in diagnostics], indent=2))
        return diagnostics
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        commands.release(process)

"""Timestamp-aware source frame decoding, bounded image cache, audio peaks."""

import json
import subprocess
import sys
from array import array
from bisect import bisect_right
from collections import OrderedDict
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from commands import Commands


@dataclass(frozen=True)
class Frame:
    index: int
    seconds: float
    jpeg: bytes


class Media:
    """One worker owns this object. Never share its decoder across threads."""

    def __init__(self, path, commands=None, *, times=None):
        self.commands = commands or Commands()
        self.path = Path(path).resolve(strict=True)
        if times is None:
            probe = self.commands.output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_frames",
                    "-show_entries",
                    "frame=best_effort_timestamp_time",
                    "-of",
                    "json",
                    str(self.path),
                ],
            )
            times = [
                float(f["best_effort_timestamp_time"])
                for f in json.loads(probe)["frames"]
                if "best_effort_timestamp_time" in f
            ]
        self.times = list(times)
        if not self.times:
            self.close()
            raise ValueError("No timestamped video frames found")
        self.cache = OrderedDict()

    def index_at(self, seconds):
        return max(
            0, min(len(self.times) - 1, bisect_right(self.times, seconds + 1e-6) - 1)
        )

    def frames(self, seconds, radius=3):
        center = self.index_at(seconds)
        indices = list(
            range(max(0, center - radius), min(len(self.times), center + radius + 1))
        )
        missing = [i for i in indices if i not in self.cache]
        if missing:
            start, end = indices[0], indices[-1]
            # ffmpeg performs accurate input seeking, decoding from the preceding
            # keyframe and discarding frames before the requested presentation time.
            data = self.commands.output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-seek_timestamp",
                    "1",
                    "-ss",
                    f"{max(0, self.times[start] - 0.000001):.6f}",
                    "-i",
                    str(self.path),
                    "-map",
                    "0:v:0",
                    "-frames:v",
                    str(end - start + 1),
                    "-vf",
                    "scale=1280:1280:force_original_aspect_ratio=decrease",
                    "-fps_mode",
                    "passthrough",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "mjpeg",
                    "pipe:1",
                ],
                timeout=60,
            )
            images = [b"\xff\xd8" + piece for piece in data.split(b"\xff\xd8")[1:]]
            if len(images) != len(indices):
                raise RuntimeError("Source decoder returned an unexpected frame count")
            for index, jpeg in zip(indices, images, strict=True):
                self.cache[index] = Frame(index, self.times[index], jpeg)
            while len(self.cache) > 42:
                self.cache.popitem(last=False)
        return center, [self.cache[i] for i in indices if i in self.cache]

    def frames_at(self, indices):
        """Fetch sparse source frames without decoding all intervening spans."""
        return [
            self.frames(self.times[index], radius=0)[1][0]
            for index in sorted(set(indices))
            if 0 <= index < len(self.times)
        ]

    def inspection(self, seconds):
        center, nearby = self.frames(seconds, radius=4)
        frames = [frame for frame in nearby if abs(frame.index - center) <= 3]
        return center, frames, {frame.index: frame for frame in nearby}

    def close(self):
        pass


WAVEFORM_PEAKS_PER_SECOND = 500


def waveform(path, commands=None, *, mic_delay_ms=None):
    """Reduce native-rate PCM into fixed 2 ms peak buckets on the media timeline."""
    commands = commands or Commands()

    info = commands.output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "format=duration:stream=sample_rate",
            "-of",
            "json",
            str(path),
        ]
    )
    info = json.loads(info)
    duration = float(info["format"]["duration"])
    if not info["streams"]:
        return duration, []
    sample_rate = int(info["streams"][0]["sample_rate"])
    filters = "aresample=first_pts=0"
    if mic_delay_ms is not None:
        filters = f"pan=mono|c0=c0,{filters},adelay={mic_delay_ms}"
    boundaries = [
        tick * sample_rate // WAVEFORM_PEAKS_PER_SECOND
        for tick in range(WAVEFORM_PEAKS_PER_SECOND + 1)
    ]
    proc = commands.spawn(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-af",
            filters,
            "-f",
            "f32le",
            "pipe:1",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    peaks = array("f")
    samples = array("f")
    try:
        while data := proc.stdout.read(sample_rate * samples.itemsize):
            samples = array("f")
            samples.frombytes(data)
            if sys.byteorder != "little":
                samples.byteswap()
            for start, end in pairwise(boundaries):
                if start >= len(samples):
                    break
                bucket = samples[start:end]
                peaks.append(
                    max(abs(min(bucket, default=0)), abs(max(bucket, default=0)))
                )
        if proc.wait() != 0:
            raise RuntimeError("Audio waveform decode failed")
    finally:
        commands.release(proc)
        proc.stdout.close()
        if proc.poll() is None:
            proc.terminate()
            proc.wait()
    return duration, peaks

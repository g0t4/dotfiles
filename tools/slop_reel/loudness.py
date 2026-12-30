"""Mono EBU R128 measurements on the review clock, independent of player volume."""

import json
import math
from dataclasses import dataclass

# Middle 90% of active three-second windows in 17 approved narration exports.
BAND = (-25.3, -19.8)
MARGIN = 2.0
HZ = 10  # FFmpeg emits one measurement every 100 ms.


@dataclass(frozen=True)
class Levels:
    integrated: float | None
    active_mean: float | None
    momentary: tuple[float | None, ...]
    short: tuple[float | None, ...]
    flags: tuple[tuple[float, float, str], ...]

    def at(self, seconds):
        i = int(seconds * HZ)
        if not 0 <= i < len(self.short):
            return None, None
        return self.momentary[i], self.short[i]


def summarize(frames):
    """Center each moving measurement over the audio it describes."""
    count = len(frames)
    momentary = [None] * count
    short = [None] * count
    flags = []
    active = []
    run = None
    for i, (m, s, _) in enumerate(frames):
        if i >= 3 and m > -70:
            momentary[i - 1] = m
            if m > -40:
                active.append(10 ** (m / 10))
        if i < 29:
            continue
        # Frame i ends at (i + 1) / HZ, so the 3 s center is 15 ticks earlier.
        j = i + 1 - 15
        if s > -70:
            short[j] = s
        # 27 complete 400 ms windows fit inside 3 s. Ignore gaps dominated
        # by pauses, and require a full second of consecutive outlier readings.
        kind = None
        if sum(row[0] > -40 for row in frames[i - 26 : i + 1]) >= 18:
            if s < BAND[0] - MARGIN:
                kind = "Quiet"
            elif s > BAND[1] + MARGIN:
                kind = "Loud"
        if run and kind != run[1]:
            if j - run[0] >= HZ:
                flags.append((run[0] / HZ, j / HZ, run[1]))
            run = None
        if kind and not run:
            run = (j, kind)
    if run and count - 14 - run[0] >= HZ:
        flags.append((run[0] / HZ, (count - 14) / HZ, run[1]))
    integrated = frames[-1][2] if count >= 4 and frames[-1][2] > -70 else None
    mean = 10 * math.log10(sum(active) / len(active)) if active else None
    return Levels(integrated, mean, tuple(momentary), tuple(short), tuple(flags))


def measure_levels(path, commands):
    info = commands.output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=channels",
            "-of",
            "json",
            str(path),
        ]
    )
    streams = json.loads(info)["streams"]
    if not streams:
        raise ValueError("This video has no audio track.")
    channels = streams[0]["channels"]
    mix = "pan=mono|c0=0.5*c0+0.5*c1," if channels == 2 else ""
    if channels > 2:
        mix = "aformat=channel_layouts=mono,"
    raw = commands.output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-af",
            mix + "aresample=first_pts=0,ebur128=metadata=1,ametadata=print:file=-",
            "-f",
            "null",
            "-",
        ],
        timeout=600,
    )
    frames = []
    values = {}
    for line in raw.splitlines():
        key, _, value = line.partition(b"=")
        if key in (b"lavfi.r128.M", b"lavfi.r128.S", b"lavfi.r128.I"):
            values[key] = float(value)
            if len(values) == 3:
                frames.append(
                    (
                        values[b"lavfi.r128.M"],
                        values[b"lavfi.r128.S"],
                        values[b"lavfi.r128.I"],
                    )
                )
                values.clear()
    if not frames:
        raise ValueError("No loudness measurements available.")
    return summarize(frames)

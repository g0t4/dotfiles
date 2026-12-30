"""Per-channel checks on native samples, before the click detector resamples."""

import math
import subprocess

import numpy as np


def db(power):
    return round(10 * math.log10(power), 2) if power > 0 else None


def channel_levels(x, rate, offset, pcm16):
    peak = int(np.argmax(np.abs(x)))
    # Only count actual signed 16-bit rails on PCM16. Decoded AAC overs
    # and resampler peaks cannot tell us if the recorder hit its rails.
    rails = None
    if pcm16:
        at_limit = (x == -1) | (x == 32767 / 32768)
        starts, ends = (
            np.flatnonzero(np.diff(np.r_[False, at_limit, False])).reshape(-1, 2).T
        )
        runs = ends - starts
        rails = {
            "samples": int(at_limit.sum()),
            "longestRun": int(runs.max(initial=0)),
            "firstThreeSampleRunAtSec": next(
                (round(offset + int(i) / rate, 6) for i in starts[runs >= 3]), None
            ),
        }

    width = round(rate / 10)
    blocks = x[: len(x) // width * width].reshape(-1, width)
    power = np.mean(blocks**2, axis=1, dtype=np.float64)
    active = power >= 1e-4  # -40 dBFS. This also includes non-speech sounds.
    peaks = np.max(np.abs(blocks), axis=1)
    # Keep the strongest brief transients for inspection, never for warnings.
    indices = np.flatnonzero((peaks >= 0.1) & (peaks**2 > power * 100))
    spikes = []
    for i in sorted(indices, key=peaks.__getitem__, reverse=True)[:5]:
        pos = int(i * width + np.argmax(np.abs(blocks[i])))
        spikes.append(
            {
                "timeSec": round(offset + pos / rate, 6),
                "peakDbfs": db(float(peaks[i]) ** 2),
            }
        )

    changes = []
    last = None
    for j in range(0, len(power) - 19, 20):
        voiced = power[j : j + 20][active[j : j + 20]]
        current = db(voiced.mean()) if len(voiced) >= 10 else None
        if current is not None and last is not None and abs(current - last) >= 8:
            changes.append(
                {
                    "timeSec": round(offset + j * width / rate, 6),
                    "deltaDb": round(current - last, 2),
                }
            )
        last = current

    return {
        "peakDbfs": db(float(x[peak]) ** 2),
        "peakTimeSec": round(offset + peak / rate, 6) if x[peak] else None,
        "rmsDbfs": db(np.mean(x**2, dtype=np.float64)),
        "activeRmsDbfs": db(power[active].mean()) if active.any() else None,
        "pcm16Rails": rails,
        "transients": spikes,
        "levelChanges": changes,
    }


def measure_track(path, track):
    rate = int(track["sample_rate"])
    offset = float(track.get("start_time", 0))
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-f",
            "f32le",
            "-",
        ]
    )
    if not raw:
        raise ValueError("Empty mic track")
    samples = np.frombuffer(raw, "<f4").reshape(-1, track["channels"])
    pcm16 = track["codec_name"] in {"pcm_s16le", "pcm_s16be"}
    channels = [channel_levels(x, rate, offset, pcm16) for x in samples.T]
    warnings = []
    for n, ch in enumerate(channels, 1):
        rails = ch["pcm16Rails"]
        if rails and rails["longestRun"] >= 3:
            warnings.append(
                f"channel {n} reached full scale at {rails['firstThreeSampleRunAtSec']:.3f}s"
            )
    return {"sampleRate": rate, "channels": channels, "warnings": warnings}

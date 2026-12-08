# /// script
# requires-python = "==3.12.*"
# dependencies = ["librosa==0.11.0", "numpy<2.4", "onnxruntime==1.24.4"]
# ///
"""Run Respiro-en locally and cache the predicted breath intervals."""

import hashlib
import json
import os
import sys
import tempfile
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path
from urllib.request import urlopen

MODEL_REVISION = "c6901b7500c78b8274a140d59a0ecbecc205959b"
MODEL_SHA256 = "3ccc55d4130b2465f8a7975178a30317d45babb7de5e7b3533fae1810c9b7138"
SAMPLE_RATE = 16_000
HOP = 160
THRESHOLD = 0.064
MIN_FRAMES = 5


@dataclass(frozen=True)
class Breath:
    start: float
    end: float
    score: float


def detect_breaths(video, commands):
    video = Path(video).resolve()
    info = video.stat()
    key = hashlib.sha256(
        f"{MODEL_REVISION}:v1:{THRESHOLD}:{MIN_FRAMES}:{video}:"
        f"{info.st_size}:{info.st_mtime_ns}".encode()
    ).hexdigest()
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    cache = cache / "slop-reel" / "respiro-en"
    cache.mkdir(parents=True, exist_ok=True)
    cached = cache / f"{key}.json"
    if not cached.is_file():
        stream = commands.output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=index",
                "-of",
                "csv=p=0",
                str(video),
            ]
        )
        if not stream.strip():
            return ()
        with tempfile.TemporaryDirectory(dir=cache) as folder:
            audio = Path(folder) / "timeline.f32"
            commands.output(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-i",
                    str(video),
                    "-map",
                    "0:a:0",
                    "-ac",
                    "1",
                    "-af",
                    f"aresample={SAMPLE_RATE}:first_pts=0",
                    "-f",
                    "f32le",
                    str(audio),
                ],
                timeout=600,
            )
            result = Path(folder) / "breaths.json"
            predictions = commands.output(
                [
                    "uv",
                    "run",
                    "--no-project",
                    "--script",
                    str(Path(__file__).resolve()),
                    str(audio),
                    str(cache),
                ],
                timeout=1800,
            )
            result.write_bytes(predictions)
            breaths = read_breaths(result)
            result.replace(cached)
            return breaths
    return read_breaths(cached)


def read_breaths(path):
    return tuple(Breath(*row) for row in json.loads(path.read_text()))


def breath_intervals(scores, duration):
    for active, group in groupby(enumerate(scores), lambda frame: frame[1] > THRESHOLD):
        if not active:
            continue
        frames = list(group)
        if len(frames) >= MIN_FRAMES:
            start = frames[0][0] * HOP / SAMPLE_RATE
            end = min(duration, (frames[-1][0] + 1) * HOP / SAMPLE_RATE)
            if end > start:
                yield Breath(start, end, max(float(score) for _, score in frames))


def model_path(cache):
    model = cache / f"respiro-en-{MODEL_REVISION}.onnx"
    if not model.is_file():
        url = (
            "https://huggingface.co/pbTechLab/respiro-en-onnx/resolve/"
            f"{MODEL_REVISION}/respiro-en.onnx"
        )
        with urlopen(url, timeout=60) as response:
            weights = response.read()
        if hashlib.sha256(weights).hexdigest() != MODEL_SHA256:
            raise RuntimeError("Respiro-en model checksum mismatch")
        with tempfile.TemporaryDirectory(dir=cache) as folder:
            download = Path(folder) / model.name
            download.write_bytes(weights)
            download.replace(model)
    return model


def predict(audio_path, cache):
    import librosa
    import numpy as np
    import onnxruntime as ort

    sample_count = audio_path.stat().st_size // 4
    if sample_count < MIN_FRAMES * HOP:
        return
    audio = np.memmap(audio_path, dtype="<f4", mode="r")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    model = ort.InferenceSession(
        str(model_path(cache)), options, providers=["CPUExecutionProvider"]
    )
    frame_count = 1 + sample_count // HOP
    scores = np.empty(frame_count, dtype=np.float32)
    block_frames, context_frames = 3000, 200
    for start in range(0, frame_count, block_frames):
        end = min(start + block_frames, frame_count)
        left = max(0, start - context_frames)
        right = min(end + context_frames, frame_count)
        samples = audio[left * HOP : right * HOP]
        if len(samples) < 6 * HOP:
            # Two stride-2 convolutions need at least seven input frames.
            samples = np.pad(samples, (0, 6 * HOP - len(samples)))
        mel = librosa.feature.melspectrogram(
            y=samples, sr=SAMPLE_RATE, n_fft=400, hop_length=HOP, n_mels=128
        )
        mel = librosa.power_to_db(mel, ref=np.max)
        variance = np.broadcast_to(mel.var(axis=0, ddof=1), mel.shape)
        # Match the upstream zero-crossing feature, including zero padding.
        signs = np.sign(np.pad(samples, (200, 200)))
        windows = np.lib.stride_tricks.sliding_window_view(signs, 400)[::HOP]
        crossings = np.abs(np.diff(windows, axis=1)).sum(axis=1) / 800
        zero_crossing = np.broadcast_to(crossings, mel.shape)
        features = np.stack((mel, variance, zero_crossing))[None]
        (probabilities,) = model.run(None, {"feat": features})
        scores[start:end] = probabilities[0, start - left : end - left]
    yield from breath_intervals(scores, sample_count / SAMPLE_RATE)


if __name__ == "__main__":
    print(
        json.dumps(
            [
                (breath.start, breath.end, breath.score)
                for breath in predict(Path(sys.argv[1]), Path(sys.argv[2]))
            ]
        )
    )

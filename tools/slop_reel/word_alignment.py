"""Locally transcribe and align word timings on the playback timeline."""

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float
    score: float | None


def read_words(path):
    words = json.loads(path.read_text())["word_segments"]
    return tuple(
        sorted(
            (
                Word(word["word"], word["start"], word["end"], word.get("score"))
                for word in words
                if "start" in word and "end" in word
            ),
            key=lambda word: word.start,
        )
    )


def align_words(video, commands):
    return read_words(aligned_transcript(video, commands))


def aligned_transcript(video, commands):
    video = Path(video).resolve()
    info = video.stat()
    key = hashlib.sha256(
        f"whisperx-small.en-v1:{video}:{info.st_size}:{info.st_mtime_ns}".encode()
    ).hexdigest()
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    cache = cache / "slop-reel" / "whisperx"
    cache.mkdir(parents=True, exist_ok=True)
    cached = cache / f"{key}.json"
    if cached.is_file():
        return cached
    with tempfile.TemporaryDirectory(dir=cache) as folder:
        audio = Path(folder) / "timeline.wav"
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
                "aresample=16000:first_pts=0",
                str(audio),
            ]
        )
        # The same timestamp normalization is used when decoding waveform peaks.
        env = os.environ.copy()
        env.pop("HF_TOKEN", None)
        env.pop("HUGGING_FACE_HUB_TOKEN", None)
        env["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
        commands.output(
            [
                "uvx",
                "--python",
                "3.12",
                "whisperx",
                str(audio),
                "--model",
                "small.en",
                "--language",
                "en",
                "--device",
                "cpu",
                "--compute_type",
                "int8",
                "--vad_method",
                "silero",
                "--output_format",
                "json",
                "--output_dir",
                folder,
            ],
            timeout=1800,
            env=env,
        )
        result = audio.with_suffix(".json")
        read_words(result)
        result.replace(cached)
    return cached

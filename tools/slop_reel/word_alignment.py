"""Transcribe and align word timings on the playback timeline."""

import hashlib
import json
import logging
import os
import subprocess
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
    model = os.getenv("SLOP_REEL_WHISPERX_MODEL", "small.en")
    if model not in ("small.en", "large-v3"):
        raise ValueError(f"Unsupported WhisperX model: {model}")
    key = hashlib.sha256(
        f"whisperx-{model}-v1:{video}:{info.st_size}:{info.st_mtime_ns}".encode()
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
        result = audio.with_suffix(".json")
        if not try_gpu(audio, result, model, commands):
            local_alignment(audio, model, commands)
        read_words(result)
        result.replace(cached)
    return cached


def try_gpu(audio, result, model, commands):
    client = Path.home() / ".local/bin/whisperx-gpu"
    if os.getenv("SLOP_REEL_WHISPERX_LOCAL") == "1" or not client.is_file():
        return False
    try:
        data = commands.output(
            [str(client), "--wav", str(audio), "--model", model], timeout=940
        )
        doc = json.loads(data)
        if not isinstance(doc, dict) or not all(
            isinstance(doc.get(k), list) for k in ("segments", "word_segments")
        ):
            raise ValueError("Invalid WhisperX response")
        result.write_bytes(data)
        read_words(result)
    except (
        OSError,
        RuntimeError,
        subprocess.TimeoutExpired,
        ValueError,
        KeyError,
        TypeError,
    ) as exc:
        if commands.stopped:
            raise
        result.unlink(missing_ok=True)
        logging.getLogger(__name__).warning(
            "WhisperX GPU unavailable (%s), using local CPU", type(exc).__name__
        )
        return False
    return True


def local_alignment(audio, model, commands):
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
            model,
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
            str(audio.parent),
        ],
        timeout=1800,
        env=env,
    )

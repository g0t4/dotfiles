"""Evaluate usable-take recognition on an unedited recording's soundtrack."""

import argparse
import base64
import io
import json
import os
import re
import subprocess
import wave
from pathlib import Path
from time import perf_counter
from urllib.request import Request, urlopen

from fixtures import SYNC_ASSET_PATH

PROMPT = """You are reviewing a raw recording for publication. First, transcribe the speech
verbatim with approximate timestamps, including unfinished phrases. Then decide
which continuous time ranges could be used as-is in the finished video? Use seconds from the start of
the recording. Explain why you would leave out the other parts, citing what you
hear. Return JSON with a "transcript" string and "usable" and "excluded" arrays.
Each range entry must have numeric "start" and "end" seconds and a short "reason"."""

BYTES_PER_SECOND = 32000
EXPECTED = (10.0, 17.0)
TOLERANCE = 1.5


def request(base_url, route, payload=None):
    headers = {"Content-Type": "application/json"}
    if key := os.environ.get("SLOP_REEL_API_KEY"):
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps(payload).encode() if payload is not None else None
    with urlopen(
        Request(f"{base_url}/{route}", data, headers), timeout=120
    ) as response:
        return json.load(response)


def audio_part(pcm):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return {
        "type": "input_audio",
        "input_audio": {
            "data": base64.b64encode(buffer.getvalue()).decode(),
            "format": "wav",
        },
    }


def decode_soundtrack(video):
    return subprocess.check_output(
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
            "-ar",
            "16000",
            "-f",
            "s16le",
            "pipe:1",
        ]
    )


def soundtrack(pcm, chunk_seconds):
    if not chunk_seconds:
        return [audio_part(pcm)]
    chunk_size = chunk_seconds * BYTES_PER_SECOND
    parts = []
    for start in range(0, len(pcm), chunk_size):
        end = min(start + chunk_size, len(pcm))
        parts.extend(
            [
                {
                    "type": "text",
                    "text": f"Audio from {start / BYTES_PER_SECOND:.2f} "
                    f"to {end / BYTES_PER_SECOND:.2f} seconds:",
                },
                audio_part(pcm[start:end]),
            ]
        )
    return parts


def quiet_intervals(video, minimum_seconds=0.65):
    result = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-i",
            str(video),
            "-vn",
            "-af",
            f"silencedetect=noise=-35dB:d={minimum_seconds}",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    starts = re.findall(r"silence_start: ([-\d.]+)", result.stderr)
    ends = re.findall(r"silence_end: ([-\d.]+)", result.stderr)
    return [
        (round(float(start), 2), round(float(end), 2))
        for start, end in zip(starts, ends, strict=True)
    ]


def transcribe_spans(video, pcm, base_url, model):
    quiet = quiet_intervals(video)
    ends = [start for start, _ in quiet] + [len(pcm) / BYTES_PER_SECOND]
    starts = [0.0] + [end for _, end in quiet]
    transcript = []
    for start, end in zip(starts, ends, strict=True):
        if end - start < 0.15:
            continue
        clip = pcm[round(start * 16000) * 2 : round(end * 16000) * 2]
        response = request(
            base_url,
            "chat/completions",
            {
                "model": model,
                "temperature": 0,
                "max_tokens": 256,
                "chat_template_kwargs": {"enable_thinking": False},
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": "Transcribe verbatim. Preserve unfinished phrases.",
                            },
                            audio_part(clip),
                        ],
                    }
                ],
            },
        )
        text = response["choices"][0]["message"]["content"]
        transcript.append(f"[{start:.2f}–{end:.2f}s] {text}")
    return "\n".join(transcript)


def whisperx_transcript(path):
    segments = json.loads(path.read_text())["segments"]
    lines = []
    for segment in segments:
        words = []
        start = segment["start"]
        end = start
        for word in segment["words"]:
            if words and word.get("start", end) - end >= 0.85:
                lines.append(f"[{start:.2f}–{end:.2f}s] " + " ".join(words))
                words = []
                start = word["start"]
            words.append(word["word"])
            end = word.get("end", end)
        if words:
            lines.append(f"[{start:.2f}–{end:.2f}s] " + " ".join(words))
    return "\n".join(lines)


def score(answer):
    usable = answer.get("usable", answer.get("usable_ranges"))
    ranges = [(item["start"], item["end"]) for item in usable]
    errors = [
        [round(start - EXPECTED[0], 3), round(end - EXPECTED[1], 3)]
        for start, end in ranges
    ]
    matched = sum(all(abs(error) <= TOLERANCE for error in pair) for pair in errors)
    return {
        "expected_seconds": EXPECTED,
        "tolerance_seconds": TOLERANCE,
        "boundary_errors_seconds": errors,
        "matching_ranges": matched,
        "extra_ranges": len(errors) - matched,
        "passed": len(errors) == matched == 1,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runs", type=int, default=3, help="number of independent requests"
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--chunk-seconds",
        type=int,
        default=0,
        help="label consecutive audio chunks by timestamp (default: send one WAV)",
    )
    modes.add_argument(
        "--transcribe-spans",
        action="store_true",
        help="transcribe speech spans independently before asking for an editorial judgment",
    )
    modes.add_argument(
        "--whisperx-json",
        type=Path,
        help="review a saved WhisperX word-aligned JSON transcript",
    )
    modes.add_argument(
        "--print-source",
        action="store_true",
        help="print the source clip path and exit",
    )
    args = parser.parse_args()
    if args.chunk_seconds < 0:
        parser.error("--chunk-seconds must be nonnegative")
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    sync_dir = os.environ.get("dropbox_sync_dir")
    if not sync_dir and not args.whisperx_json:
        parser.error("set dropbox_sync_dir to your Sync directory")
    relative_video = SYNC_ASSET_PATH / "video1/A.133ms.mp4"
    video = Path(sync_dir or ".").expanduser() / relative_video
    if not args.whisperx_json and not video.is_file():
        parser.error(f"missing recording under Sync: {relative_video}")

    if args.print_source:
        print(video)
        return

    base_url = os.environ.get(
        "SLOP_REEL_BASE_URL", "http://build21.lan:8011/v1"
    ).rstrip("/")
    model = (
        os.environ.get("SLOP_REEL_MODEL")
        or request(base_url, "models")["data"][0]["id"]
    )
    prompt = PROMPT
    audio = []
    preprocessing_started = perf_counter()
    if args.whisperx_json or args.transcribe_spans:
        if args.whisperx_json:
            input_kind = "WhisperX word-aligned transcript"
            transcript = whisperx_transcript(args.whisperx_json)
        else:
            input_kind = "Gemma transcript from speech spans"
            transcript = transcribe_spans(
                video, decode_soundtrack(video), base_url, model
            )
        prompt = (
            "You are reviewing a raw recording for publication. Given this timestamped "
            "transcript, which continuous ranges could be used as-is in the finished "
            "video? Read adjacent lines together when they form one thought. "
            "Keep self-contained speech and explain why you would leave out the other "
            'parts, citing the speech. Return JSON with "usable" and "excluded" arrays. Each entry must have numeric '
            "start and end seconds and a short reason.\n\n" + transcript
        )
    else:
        input_kind = "mono 16 kHz PCM WAV"
        audio = soundtrack(decode_soundtrack(video), args.chunk_seconds)
    preprocessing_seconds = round(perf_counter() - preprocessing_started, 3)
    settings = {
        "temperature": 0.2,
        "max_tokens": 1024,
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {"type": "json_object"},
    }
    print(
        json.dumps(
            {
                "video_relative_to_sync": str(relative_video),
                "input": input_kind,
                "preprocessing_seconds": preprocessing_seconds,
                "chunk_seconds": args.chunk_seconds,
                "model": model,
                "base_url": base_url,
                "prompt": prompt,
                "settings": settings,
            }
        ),
        flush=True,
    )
    passed = 0
    for seed in range(args.runs):
        started = perf_counter()
        response = request(
            base_url,
            "chat/completions",
            {
                "model": model,
                **settings,
                "seed": seed,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            *audio,
                        ],
                    }
                ],
            },
        )
        elapsed = round(perf_counter() - started, 3)
        choice = response["choices"][0]
        reply = choice["message"]["content"]
        result = {
            "seed": seed,
            "elapsed_seconds": elapsed,
            "finish_reason": choice["finish_reason"],
            "usage": response.get("usage"),
            "reply": reply,
        }
        try:
            result["score"] = score(json.loads(reply))
        except (ValueError, KeyError, TypeError) as exc:
            result["parse_error"] = str(exc)
        else:
            passed += result["score"]["passed"]
        print(json.dumps(result), flush=True)
    print(json.dumps({"passed": passed, "runs": args.runs}))


if __name__ == "__main__":
    main()

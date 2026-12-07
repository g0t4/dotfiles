"""Test whether Gemma hears a clipped consonant in an A-to-B audio splice."""

import argparse
import base64
import json
import os
import tempfile
from pathlib import Path

from fixtures import SYNC_ASSET_PATH
from usable_take_experiment import (
    BYTES_PER_SECOND,
    audio_part,
    decode_soundtrack,
    request,
)

PAIR_PROMPT = """Listen to these two edits of the same speech. Which edit cuts off
the final consonant in "noise" more abruptly before the next speaker phrase?
Judge the sound of that specific consonant. Reply with a JSON object with
"choice" set to 1, 2, or "uncertain", and a short "reason" about what you heard."""

SINGLE_PROMPT = """Listen to this edit. Is the final consonant in "noise" abruptly
cut off before the next phrase starts? Judge the consonant itself. Reply with
a JSON object with "choice" set to "clipped", "intact", or "uncertain",
and a short "reason" about what you heard."""


def excerpt(pcm, start, stop):
    return pcm[round(start * 16000) * 2 : round(stop * 16000) * 2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runs", type=int, default=3, help="paired comparisons per playback order"
    )
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    if not (sync := os.environ.get("dropbox_sync_dir")):
        parser.error("set dropbox_sync_dir to your Sync directory")
    sources = Path(sync).expanduser() / SYNC_ASSET_PATH / "video1-zero-start"
    source_a = decode_soundtrack(sources / "A.133ms.mp4")
    source_b = decode_soundtrack(sources / "B.133ms.mp4")
    incoming = excerpt(source_b, 1.80, 6.48)
    cut_points = {"clipped": 16.20, "intact": 16.46}
    clips = {
        label: excerpt(source_a, 15.48, end) + incoming
        for label, end in cut_points.items()
    }
    length = max(map(len, clips.values()))
    audio = {
        label: audio_part(pcm.ljust(length, b"\0")) for label, pcm in clips.items()
    }

    root = Path.home() / ".local/state/nvim/ask-openai/slop_reel_validation/usable-take"
    root.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(dir=root, prefix="splice-audio-"))
    print(output, flush=True)
    for label, part in audio.items():
        (output / f"{label}.wav").write_bytes(
            base64.b64decode(part["input_audio"]["data"])
        )

    url = os.environ.get("SLOP_REEL_BASE_URL", "http://build21.lan:8011/v1").rstrip("/")
    model = os.environ.get("SLOP_REEL_MODEL") or request(url, "models")["data"][0]["id"]
    settings = {
        "temperature": 0.2,
        "max_tokens": 384,
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {"type": "json_object"},
    }
    with (output / "results.jsonl").open("w") as log:

        def record(row):
            print(json.dumps(row), file=log, flush=True)
            print(json.dumps(row), flush=True)

        record(
            {
                "model": model,
                "settings": settings,
                "a_source_start": 15.48,
                "a_cut_points": cut_points,
                "b_source_range": [1.80, 6.48],
                "equalized_duration_seconds": length / BYTES_PER_SECOND,
                "pair_prompt": PAIR_PROMPT,
                "single_prompt": SINGLE_PROMPT,
            }
        )
        for seed in range(args.runs):
            for order in (
                ("clipped", "intact"),
                ("intact", "clipped"),
                ("clipped",),
                ("intact",),
            ):
                paired = len(order) == 2
                content = [
                    {"type": "text", "text": PAIR_PROMPT if paired else SINGLE_PROMPT}
                ]
                for index, label in enumerate(order, 1):
                    if paired:
                        content.append({"type": "text", "text": f"Edit {index}:"})
                    content.append(audio[label])
                response = request(
                    url,
                    "chat/completions",
                    {
                        "model": model,
                        **settings,
                        "seed": seed,
                        "messages": [{"role": "user", "content": content}],
                    },
                )
                choice = response["choices"][0]
                reply = choice["message"]["content"]
                expected = order.index("clipped") + 1 if paired else order[0]
                try:
                    selected = json.loads(reply)["choice"]
                except (ValueError, TypeError, KeyError):
                    selected = None
                record(
                    {
                        "order": order,
                        "seed": seed,
                        "expected": expected,
                        "selected": selected,
                        "passed": str(selected) == str(expected),
                        "reply": reply,
                        "finish_reason": choice["finish_reason"],
                        "usage": response.get("usage"),
                    }
                )


if __name__ == "__main__":
    main()

"""Let Gemma assemble, render, and review an intro from two Slop Reel clips."""

import argparse
import base64
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path

from fixtures import SYNC_ASSET_PATH
from usable_take_experiment import (
    audio_part,
    decode_soundtrack,
    request,
    whisperx_transcript,
)

BRIEF = """Edit an intro to a hypothetical project using sources A and B. Decide
what the intro is about from the footage. Both clips are already available
through get_transcript and get_video. Call those tools with source IDs A and B
to inspect the footage yourself. You may select and reorder excerpts.
Produce a real video with make_video. Use the tools to review the actual latest
render before finishing. Call get_video with source render and media both, and
call get_transcript with source render. Check the flow of adjacent excerpts, whether each
thought is complete, and whether any speech is duplicated or clipped. Revise
and render again if needed. When the video is ready, report the final cut list
and what you verified in the render."""

SOURCE = {"type": "string", "enum": ["A", "B", "render"]}


def tool(name, description, properties):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(properties),
            },
        },
    }


TOOLS = [
    tool(
        "get_video",
        "Inspect actual media. Video returns sampled JPEGs with times. "
        "Audio returns the complete soundtrack.",
        {
            "source": SOURCE,
            "media": {"type": "string", "enum": ["audio", "video", "both"]},
        },
    ),
    tool(
        "get_transcript",
        "Read a timestamped WhisperX transcript. For render this "
        "transcribes the actual latest output file.",
        {"source": SOURCE},
    ),
    tool(
        "make_video",
        "Render an ordered cut list. Times are seconds on the original "
        "clip, with an inclusive in and exclusive out.",
        {
            "cuts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["source", "in", "out"],
                    "properties": {
                        "source": {"type": "string", "enum": ["A", "B"]},
                        "in": {"type": "number"},
                        "out": {"type": "number"},
                    },
                },
            },
        },
    ),
]


def duration(path):
    return float(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(path),
            ],
            text=True,
        )
    )


def render_video(cuts, sources, target):
    if not isinstance(cuts, list) or not 1 <= len(cuts) <= 12:
        raise ValueError("Provide between 1 and 12 cuts")
    inputs = []
    filters = []
    normalized = []
    for index, cut in enumerate(cuts):
        source = cut["source"]
        path = sources[source]
        start, end = float(cut["in"]), float(cut["out"])
        if not (
            math.isfinite(start)
            and math.isfinite(end)
            and 0 <= start < end <= duration(path)
        ):
            raise ValueError(f"Invalid range for source {source}: {start}–{end}")
        normalized.append({"source": source, "in": start, "out": end})
        inputs.extend(["-ss", str(start), "-t", str(end - start), "-i", str(path)])
        filters.append(
            f"[{index}:v]scale=1280:720,setsar=1,setpts=PTS-STARTPTS[v{index}]"
        )
        filters.append(f"[{index}:a]asetpts=PTS-STARTPTS[a{index}]")
    if sum(cut["out"] - cut["in"] for cut in normalized) > 29:
        raise ValueError(
            "Keep the intro at most 29 seconds so Gemma can review the full soundtrack"
        )
    pads = "".join(f"[v{i}][a{i}]" for i in range(len(cuts)))
    filters.append(f"{pads}concat=n={len(cuts)}:v=1:a=1[v][a]")
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            *inputs,
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(target),
        ],
        check=True,
        capture_output=True,
    )
    return normalized


def media_parts(path, mode):
    parts = []
    length = duration(path)
    if mode in {"video", "both"}:
        for fraction in (0.15, 0.4, 0.65, 0.9):
            stamp = length * fraction
            jpeg = subprocess.check_output(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-ss",
                    str(stamp),
                    "-i",
                    str(path),
                    "-frames:v",
                    "1",
                    "-vf",
                    "scale=640:-2",
                    "-f",
                    "mjpeg",
                    "pipe:1",
                ]
            )
            parts.extend(
                [
                    {"type": "text", "text": f"Frame near {stamp:.2f}s:"},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": "data:image/jpeg;base64,"
                            + base64.b64encode(jpeg).decode(),
                        },
                    },
                ]
            )
    if mode in {"audio", "both"}:
        parts.extend(
            [
                {"type": "text", "text": f"Complete soundtrack ({length:.2f}s):"},
                audio_part(decode_soundtrack(path)),
            ]
        )
    return parts


def transcribe(path):
    output = path.with_suffix(".json")
    if not output.exists():
        env = os.environ.copy()
        env.pop("HF_TOKEN", None)
        env.pop("HUGGING_FACE_HUB_TOKEN", None)
        env["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
        with path.with_suffix(".whisperx.log").open("w") as log:
            subprocess.run(
                [
                    "uvx",
                    "--python",
                    "3.12",
                    "whisperx",
                    str(path),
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
                    str(path.parent),
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
                env=env,
                check=True,
            )
    return whisperx_transcript(output)


def run(sources, transcripts, output):
    base_url = os.environ.get(
        "SLOP_REEL_BASE_URL", "http://build21.lan:8011/v1"
    ).rstrip("/")
    model = (
        os.environ.get("SLOP_REEL_MODEL")
        or request(base_url, "models")["data"][0]["id"]
    )
    lengths = {key: round(duration(path), 3) for key, path in sources.items()}
    prompt = f"{BRIEF}\nAvailable source durations in seconds: {json.dumps(lengths)}."
    messages = [{"role": "user", "content": prompt}]
    inspected = set()
    latest = None
    reviewed = set()
    cuts = []
    render_number = 0
    with (output / "trace.jsonl").open("w") as trace:

        def record(event, **data):
            print(json.dumps({"event": event, **data}), file=trace, flush=True)

        record("start", model=model, brief=prompt, tools=TOOLS)
        for _ in range(16):
            response = request(
                base_url,
                "chat/completions",
                {
                    "model": model,
                    "tools": TOOLS,
                    "messages": messages,
                    "temperature": 0.2,
                    "seed": 0,
                    "max_tokens": 2048,
                    "chat_template_kwargs": {"enable_thinking": False},
                },
            )
            answer = response["choices"][0]["message"]
            record("assistant", message=answer)
            messages.append(answer)
            if not (calls := answer.get("tool_calls")):
                if latest and reviewed == {"media", "transcript"}:
                    return {
                        "video": str(latest),
                        "cuts": cuts,
                        "review": answer["content"],
                    }
                messages.append(
                    {
                        "role": "user",
                        "content": "Use the available tools. Inspect A and B using get_transcript "
                        "or get_video, render with make_video, then inspect the latest render's "
                        "soundtrack and frame samples with get_video (media both), and its fresh "
                        "transcript with get_transcript before finishing.",
                    }
                )
                continue
            observations = []
            for call in calls:
                name = call["function"]["name"]
                media = []
                try:
                    args = json.loads(call["function"]["arguments"])
                    if name == "make_video":
                        if inspected != set(sources):
                            raise ValueError(
                                "Inspect both sources with get_transcript or get_video first"
                            )
                        render_number += 1
                        target = output / f"intro-{render_number:02d}.mp4"
                        cuts = render_video(args["cuts"], sources, target)
                        latest = target
                        reviewed.clear()
                        result = {
                            "render": target.name,
                            "duration": duration(target),
                            "cuts": cuts,
                        }
                    else:
                        source = args["source"]
                        path = latest if source == "render" else sources[source]
                        if path is None:
                            raise ValueError("Render a video first")
                        if name == "get_video":
                            mode = args["media"]
                            if mode not in {"audio", "video", "both"}:
                                raise ValueError("Unknown media mode")
                            media = media_parts(path, mode)
                            result = {
                                "source": source,
                                "file": path.name,
                                "media": mode,
                                "duration": duration(path),
                                "attached": True,
                            }
                            if source == "render" and mode == "both":
                                reviewed.add("media")
                        elif name == "get_transcript":
                            text = (
                                transcribe(path)
                                if source == "render"
                                else whisperx_transcript(transcripts[source])
                            )
                            result = {
                                "source": source,
                                "file": path.name,
                                "transcript": text,
                            }
                            if source == "render":
                                reviewed.add("transcript")
                        else:
                            raise ValueError(f"Unknown tool: {name}")
                        if source != "render":
                            inspected.add(source)
                except (
                    ValueError,
                    KeyError,
                    TypeError,
                    subprocess.CalledProcessError,
                ) as exc:
                    result = {"error": str(exc)}
                record("tool", name=name, call_id=call["id"], result=result)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "name": name,
                        "content": json.dumps(result),
                    }
                )
                if media:
                    observations.append(
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "text",
                                    "text": f"Media returned by tool call {call['id']}: {result}",
                                },
                                *media,
                            ],
                        }
                    )
            messages.extend(observations)
    raise RuntimeError(
        f"Agent did not finish within 16 turns. See {output / 'trace.jsonl'}"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "transcript_dir",
        type=Path,
        help="directory containing the A and B WhisperX JSON files",
    )
    args = parser.parse_args()
    if not (sync := os.environ.get("dropbox_sync_dir")):
        parser.error("set dropbox_sync_dir to your Sync directory")
    video_dir = Path(sync).expanduser() / SYNC_ASSET_PATH / "video1"
    sources = {key: video_dir / f"{key}.133ms.mp4" for key in ("A", "B")}
    transcripts = {
        key: args.transcript_dir / f"{path.stem}.json" for key, path in sources.items()
    }
    for path in [*sources.values(), *transcripts.values()]:
        if not path.is_file():
            parser.error(f"missing input: {path}")
    output = Path(
        tempfile.mkdtemp(prefix="edit-agent-", dir=args.transcript_dir.resolve())
    )
    print(f"Run directory: {output}", flush=True)
    result = run(sources, transcripts, output)
    final = json.dumps(result, indent=2)
    (output / "final.json").write_text(final + "\n")
    print(final)


if __name__ == "__main__":
    main()

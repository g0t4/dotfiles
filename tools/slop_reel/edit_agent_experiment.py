"""Let Gemma assemble, render, and review an intro from two Slop Reel clips."""

import argparse
import base64
import json
import math
import os
import shutil
import subprocess
import tempfile
from itertools import pairwise
from pathlib import Path

from PIL import Image, ImageDraw

from commands import Commands
from fixtures import SYNC_ASSET_PATH
from media import WAVEFORM_PEAKS_PER_SECOND
from media import waveform as waveform_peaks
from usable_take_experiment import (
    audio_part,
    decode_soundtrack,
    quiet_intervals,
    request,
    whisperx_transcript,
)
from word_alignment import aligned_transcript, read_words

BRIEF = """Edit an intro to a hypothetical project using sources A and B. Decide
what the intro is about from the footage. Both clips are already available
through get_transcript and get_video. Call those tools with source IDs A and B
to inspect the footage yourself. You may select and reorder excerpts.
Leave about a quarter second of natural room tone before the first word and
after the last word of the rendered intro. Use quiet source material next
to the speech. Set the first source in-point about 0.25 seconds before its
first selected word and the final source out-point about 0.25 seconds after
its last selected word, where the source has room. At internal joins, keep
enough room for the speech to breathe. Use get_waveform around your proposed
first in-point and last out-point to look for sound that crosses a cut.
For every internal join, use get_waveform centered on the outgoing source's
out time and on the incoming source's in time before calling make_video.
If you adjust a join, inspect both proposed boundary times before rendering.
The waveform image includes aligned word brackets. If the waveform extends
past a word bracket, preserve the trailing sound before cutting.
Produce a real video with make_video. Use the tools to review the actual latest
render before finishing. Call get_video with source render and media both, and
call get_transcript with source render. Check the flow of adjacent excerpts, whether each
thought is complete, and whether any speech is duplicated or clipped. Check the
quiet lead-in and tail using the measured quiet intervals returned with the
rendered soundtrack. Revise and render again if needed. When the video is ready, report the final cut list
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
        "get_waveform",
        "See an actual waveform image centered on a candidate cut. The red line marks "
        "the cut. Seconds refer to the source or render timeline. Use up to 2 seconds "
        "of context per side.",
        {
            "source": SOURCE,
            "cut_seconds": {"type": "number"},
            "context_seconds": {"type": "number"},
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
        "clip, with an inclusive in and exclusive out. Each internal join requires "
        "previously returned waveforms centered on both source boundaries.",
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


def waveform(path, cut, context, target, words=()):
    cut, context = float(cut), float(context)
    length, peaks = waveform_peaks(path)
    if not (0 <= cut <= length and 0.1 <= context <= 2):
        raise ValueError("Use a cut within the video and 0.10–2 seconds of context")
    start, end = max(0, cut - context), min(length, cut + context)
    rate = WAVEFORM_PEAKS_PER_SECOND
    window = peaks[int(start * rate) : math.ceil(end * rate)]
    image = Image.new("RGB", (820, 290), "#101820")
    draw = ImageDraw.Draw(image)
    left, right, center, height = 42, 778, 153, 76
    width = right - left
    peak = max(window, default=0) or 1
    draw.text(
        (left, 13),
        f"{path.name}   |   proposed cut {cut:.3f} s",
        fill="#ffffff",
        font_size=18,
    )
    draw.line((left, center, right, center), fill="#516170")

    def x_at(time):
        return left + (time - start) / (end - start) * width

    for column in range(width):
        lo = int((start + column / width * (end - start)) * rate)
        hi = max(lo + 1, int((start + (column + 1) / width * (end - start)) * rate))
        amplitude = max(peaks[lo:hi], default=0) * height / peak
        x = left + column
        draw.line((x, center - amplitude, x, center + amplitude), fill="#78dce8")
    label_end = left
    for word in words:
        if word.end <= start or word.start >= end:
            continue
        x0, x1 = x_at(max(start, word.start)), x_at(min(end, word.end))
        draw.line(((x0, 69), (x0, 60), (x1, 60), (x1, 69)), fill="#e77d83")
        if x0 >= label_end:
            draw.text((x0 + 2, 42), word.text, fill="#f5e6e9", font_size=15)
            label_end = x0 + draw.textlength(word.text, font_size=15) + 5
    for index in range(5):
        fraction = index / 4
        x = left + fraction * width
        draw.line((x, 238, x, 247), fill="#aab6c0")
        draw.text(
            (x, 253),
            f"{start + fraction * (end - start):.2f} s",
            anchor="mt",
            fill="#ffffff",
            font_size=15,
        )
    marker = x_at(cut)
    draw.line((marker, 60, marker, 237), fill="#ff625e", width=2)
    draw.text(
        (right, 16),
        "Amplitude scaled to this window",
        anchor="rt",
        fill="#aab6c0",
        font_size=13,
    )
    image.save(target)
    return {
        "type": "image_url",
        "image_url": {
            "url": "data:image/png;base64,"
            + base64.b64encode(target.read_bytes()).decode(),
        },
    }


def render_transcript(path):
    output = path.with_suffix(".json")
    if not output.exists():
        shutil.copyfile(aligned_transcript(path, Commands()), output)
    return output


def require_join_waveforms(cuts, seen):
    missing = []
    for outgoing, incoming in pairwise(cuts):
        for cut, edge in ((outgoing, "out"), (incoming, "in")):
            boundary = (cut["source"], round(float(cut[edge]), 3))
            if boundary not in seen:
                missing.append(
                    {
                        "source": boundary[0],
                        "cut_seconds": boundary[1],
                        "context_seconds": 0.6,
                    }
                )
    if missing:
        raise ValueError(
            f"Inspect these join boundaries with get_waveform first: {json.dumps(missing)}"
        )


def preserve_revision_scope(cuts, prior, revise_joins):
    if len(cuts) != len(prior):
        raise ValueError("Keep the approved number of cuts")
    for index, (cut, original) in enumerate(zip(cuts, prior, strict=True)):
        fixed = ["source"]
        if (index == 0) == revise_joins:
            fixed.append("in")
        if (index == len(prior) - 1) == revise_joins:
            fixed.append("out")
        if any(cut[key] != original[key] for key in fixed):
            raise ValueError(
                "Keep the approved source order and any boundaries outside the revision scope. "
                f"Approved cut list: {json.dumps(prior)}."
            )


def run(sources, transcripts, output, prior_cuts, revise_joins, brief):
    base_url = os.environ.get(
        "SLOP_REEL_BASE_URL", "http://build21.lan:8011/v1"
    ).rstrip("/")
    model = (
        os.environ.get("SLOP_REEL_MODEL")
        or request(base_url, "models")["data"][0]["id"]
    )
    lengths = {key: round(duration(path), 3) for key, path in sources.items()}
    prompt = f"{BRIEF}\nAvailable source durations in seconds: {json.dumps(lengths)}."
    if prior_cuts:
        scope = (
            "Keep the outside edges fixed. Review each internal join and adjust "
            "its boundaries as needed."
            if revise_joins
            else "Adjust only the first cut's in and the last cut's out for room tone. "
            "Keep all internal join times exactly as approved."
        )
        prompt += (
            "\nRevise this approved edit list. Preserve its source order and content. "
            f"{scope} Approved cut list: {json.dumps(prior_cuts)}."
        )
    if brief:
        prompt += f"\nEditor note: {brief}"
    messages = [{"role": "user", "content": prompt}]
    inspected = set()
    latest = None
    reviewed = set()
    cuts = []
    render_number = 0
    waveform_number = 0
    seen_waveforms = set()
    with (output / "trace.jsonl").open("w") as trace:

        def record(event, **data):
            print(json.dumps({"event": event, **data}), file=trace, flush=True)

        record(
            "start",
            model=model,
            brief=prompt,
            sources={key: str(path.resolve()) for key, path in sources.items()},
            tools=TOOLS,
        )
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
            previously_seen = seen_waveforms.copy()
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
                        if prior_cuts:
                            preserve_revision_scope(
                                args["cuts"], prior_cuts, revise_joins
                            )
                        require_join_waveforms(args["cuts"], previously_seen)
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
                            if source == "render" and mode in {"audio", "both"}:
                                result["quiet_intervals_seconds_below_minus_35_db"] = (
                                    quiet_intervals(path, minimum_seconds=0.1)
                                )
                            if source == "render" and mode == "both":
                                reviewed.add("media")
                        elif name == "get_waveform":
                            waveform_number += 1
                            target = output / f"waveform-{waveform_number:02d}.png"
                            media = [
                                waveform(
                                    path,
                                    args["cut_seconds"],
                                    args["context_seconds"],
                                    target,
                                    read_words(
                                        render_transcript(path)
                                        if source == "render"
                                        else transcripts[source]
                                    ),
                                )
                            ]
                            seen_waveforms.add(
                                (source, round(float(args["cut_seconds"]), 3))
                            )
                            result = {
                                "source": source,
                                "file": path.name,
                                "waveform": target.name,
                                "cut_seconds": args["cut_seconds"],
                                "attached": True,
                            }
                        elif name == "get_transcript":
                            text = whisperx_transcript(
                                render_transcript(path)
                                if source == "render"
                                else transcripts[source]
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
    parser.add_argument(
        "--source-dir",
        type=Path,
        help="alternate A/B source directory; generate matching transcripts",
    )
    parser.add_argument("--revise", type=Path, help="prior final.json to revise")
    parser.add_argument(
        "--review-joins",
        action="store_true",
        help="revise internal joins while keeping the outside edges fixed",
    )
    parser.add_argument("--brief", help="editor note for this run")
    args = parser.parse_args()
    if args.review_joins and not args.revise:
        parser.error("--review-joins requires --revise")
    video_dir = args.source_dir
    if video_dir is None:
        if not (sync := os.environ.get("dropbox_sync_dir")):
            parser.error(
                "set dropbox_sync_dir to your Sync directory or pass --source-dir"
            )
        video_dir = Path(sync).expanduser() / SYNC_ASSET_PATH / "video1"
    sources = {key: video_dir / f"{key}.133ms.mp4" for key in ("A", "B")}
    for path in sources.values():
        if not path.is_file():
            parser.error(f"missing input: {path}")
    args.transcript_dir.mkdir(parents=True, exist_ok=True)
    output = Path(
        tempfile.mkdtemp(prefix="edit-agent-", dir=args.transcript_dir.resolve())
    )
    print(f"Run directory: {output}", flush=True)
    transcripts = {
        key: (output if args.source_dir else args.transcript_dir) / f"{path.stem}.json"
        for key, path in sources.items()
    }
    for key, path in transcripts.items():
        if args.source_dir:
            shutil.copyfile(aligned_transcript(sources[key], Commands()), path)
        elif not path.is_file():
            parser.error(f"missing input: {path}")
    prior_cuts = json.loads(args.revise.read_text())["cuts"] if args.revise else None
    result = run(
        sources, transcripts, output, prior_cuts, args.review_joins, args.brief
    )
    final = json.dumps(result, indent=2)
    (output / "final.json").write_text(final + "\n")
    print(final)


if __name__ == "__main__":
    main()

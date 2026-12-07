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
from statistics import median
from time import perf_counter

from PIL import Image, ImageDraw
from wes.ai.session import Session, timestamp

from commands import Commands
from fixtures import SYNC_ASSET_PATH
from media import WAVEFORM_PEAKS_PER_SECOND
from media import waveform as waveform_peaks
from usable_take_experiment import (
    quiet_intervals,
    request,
    whisperx_transcript,
)
from word_alignment import aligned_transcript, read_words

BRIEF = """Edit an intro to a hypothetical project using sources A and B. Decide
what the intro is about from the transcripts of A and B. Use get_transcript
and get_waveform for speech and cut decisions. get_video can supply optional
sampled video frames for visual checks. You may select and reorder excerpts.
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
Ordinary cuts through sustained waveform activity are rejected by make_video.
WhisperX timestamps and word brackets are approximate anchors. The sound
can begin before a bracket or continue after it. Look for the quiet gap on
the waveform before choosing a boundary, including when a bracket ends or begins
in the middle of audible activity.
Produce a real video with make_video. Review the actual latest render using
get_transcript and get_waveform. Inspect a waveform at every estimated join
time returned by make_video; for a single cut inspect the ending. Check that
the assembled sentences are complete and that the waveform has a quiet
boundary. Revise and render again if needed. Report the actual final cut list
and what you verified."""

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
        "Optionally inspect sampled video frames with timestamps.",
        {"source": SOURCE},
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
        "previously returned waveforms centered on both source boundaries. "
        "Rejects cuts through sustained waveform activity.",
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


def video_frames(path):
    parts = []
    length = duration(path)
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
    return parts


def waveform(path, cut, context, target, words=()):
    cut, context = float(cut), float(context)
    length, peaks = waveform_peaks(path)
    if not (0 <= cut <= length + 0.001 and 0.1 <= context <= 2):
        raise ValueError("Use a cut within the video and 0.10–2 seconds of context")
    cut = min(length, cut)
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
        "Approximate word brackets · amplitude scaled to this window"
        if words
        else "Amplitude scaled to this window",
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


# A conservative check for ordinary spoken-speech edits. Adjacent buckets must
# show sustained activity on both sides so a single spike does not veto a cut.
ACTIVE_PEAK = 0.01  # Peak amplitude at -40 dBFS.
EDGE_BUCKETS = 6  # 12 ms at the timeline's 500 peaks per second.


def cut_activity(peaks, seconds):
    index = round(seconds * WAVEFORM_PEAKS_PER_SECOND)
    left = peaks[max(0, index - EDGE_BUCKETS) : index]
    right = peaks[index : index + EDGE_BUCKETS]
    return median(left) if left else 0.0, median(right) if right else 0.0


def outward_quiet_marker(peaks, seconds, edge):
    center = round(seconds * WAVEFORM_PEAKS_PER_SECOND)
    direction = -1 if edge == "in" else 1
    radius = WAVEFORM_PEAKS_PER_SECOND // 2
    quiet_margin = WAVEFORM_PEAKS_PER_SECOND // 20  # 50 ms on each side.
    for distance in range(1, radius + 1):
        index = center + direction * distance
        if not quiet_margin <= index <= len(peaks) - quiet_margin:
            continue
        if max(peaks[index - quiet_margin : index + quiet_margin]) < ACTIVE_PEAK:
            return index / WAVEFORM_PEAKS_PER_SECOND
    return None


def require_quiet_cut_boundaries(cuts, source_peaks):
    blocked = []
    for cut in cuts:
        source = cut["source"]
        peaks = source_peaks[source]
        for edge in ("in", "out"):
            seconds = float(cut[edge])
            before, after = cut_activity(peaks, seconds)
            if min(before, after) >= ACTIVE_PEAK:
                blocked.append(
                    {
                        "source": source,
                        "edge": edge,
                        "cut_seconds": seconds,
                        "median_peaks_before_after": [
                            round(before, 4),
                            round(after, 4),
                        ],
                        "outward_quiet_marker": outward_quiet_marker(
                            peaks, seconds, edge
                        ),
                    }
                )
    if blocked:
        raise ValueError(
            "Ordinary cuts cannot cross sustained waveform activity. Inspect the "
            "suggested outward quiet markers to keep the selected speech. If none "
            f"is available, inspect a wider window: {json.dumps(blocked)}"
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


def run(sources, transcripts, output, prior_cuts, revise_joins, brief, list_only):
    base_url = os.environ.get(
        "SLOP_REEL_BASE_URL", "http://build21.lan:8011/v1"
    ).rstrip("/")
    model = (
        os.environ.get("SLOP_REEL_MODEL")
        or request(base_url, "models")["data"][0]["id"]
    )
    lengths = {key: round(duration(path), 3) for key, path in sources.items()}
    prompt = f"{BRIEF}\nAvailable source durations in seconds: {json.dumps(lengths)}."
    available_tools = TOOLS
    if list_only:
        prompt = (
            "Propose an edit list for a short intro using these recordings. "
            "Return the clips in order with their source IDs and in/out times in seconds."
        )
        for key, path in transcripts.items():
            prompt += f"\n\nSource {key} transcript:\n{whisperx_transcript(path)}"
        available_tools = [
            definition
            for definition in TOOLS
            if definition["function"]["name"] in {"get_waveform", "get_video"}
        ]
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
    messages = []
    inspected = set()
    latest = None
    reviewed_transcript = False
    pending_render_checks = []
    cuts = []
    render_number = 0
    waveform_number = 0
    seen_waveforms = set()
    source_peaks = {}
    trace = Session(output, trace_type="slop_reel_edit_agent")
    print(f"Trace: {trace.path}", flush=True)
    trace.record_tools(available_tools)
    trace.append(
        "experiment",
        model=model,
        sources={key: str(path.resolve()) for key, path in sources.items()},
    )

    def append_message(message, **metadata):
        body = message.copy()
        if body.get("reasoning") and not body.get("reasoning_content"):
            body["reasoning_content"] = body.pop("reasoning")
        trace.append("message", turn_id=1, message=body, metadata=metadata)
        messages.append(message)

    append_message({"role": "user", "content": prompt})
    for round_number in range(1, 17):
        started_at, start = timestamp(), perf_counter()
        response = request(
            base_url,
            "chat/completions",
            {
                "model": model,
                "tools": available_tools,
                "messages": messages,
                "temperature": 0.2,
                "seed": 0,
                "max_tokens": 4096,
                "chat_template_kwargs": {"enable_thinking": False},
            },
        )
        ended_at = timestamp()
        choice = response["choices"][0]
        answer = choice["message"]
        response_metadata = {
            key: value for key, value in response.items() if key != "choices"
        }
        response_metadata.update(
            model=response.get("model") or model,
            finish_reason=choice.get("finish_reason"),
            finished_at=ended_at,
            client_timing={
                "started_at": started_at,
                "ended_at": ended_at,
                "elapsed_ms": round((perf_counter() - start) * 1000, 3),
            },
        )
        append_message(answer, response=response_metadata, round=round_number)
        if not (calls := answer.get("tool_calls")):
            if list_only and answer.get("content"):
                return {
                    "model": model,
                    "edit_list": answer["content"],
                    "trace": str(trace.path),
                }
            if list_only:
                append_message(
                    {
                        "role": "user",
                        "content": "Please return the proposed edit list.",
                    }
                )
                continue
            if latest and reviewed_transcript and not pending_render_checks:
                return {
                    "video": str(latest),
                    "cuts": cuts,
                    "review": answer["content"],
                    "trace": str(trace.path),
                }
            append_message(
                {
                    "role": "user",
                    "content": "Use the available tools. Inspect A and B using get_transcript "
                    "or get_video, render with make_video, then inspect the latest render "
                    "with get_transcript and get_waveform before finishing. "
                    f"Remaining render waveform checks: {pending_render_checks}.",
                }
            )
            continue
        observations = []
        previously_seen = seen_waveforms.copy()
        for call in calls:
            name = call["function"]["name"]
            tool_started_at, tool_start = timestamp(), perf_counter()
            media = []
            try:
                args = json.loads(call["function"]["arguments"])
                if list_only and name not in {"get_waveform", "get_video"}:
                    raise ValueError(
                        "Only source waveform and frame inspection are available"
                    )
                if name == "make_video":
                    if inspected != set(sources):
                        raise ValueError(
                            "Inspect both sources with get_transcript or get_video first"
                        )
                    if prior_cuts:
                        preserve_revision_scope(args["cuts"], prior_cuts, revise_joins)
                    for cut in args["cuts"]:
                        key = cut["source"]
                        if key not in source_peaks:
                            _, source_peaks[key] = waveform_peaks(sources[key])
                    require_quiet_cut_boundaries(args["cuts"], source_peaks)
                    require_join_waveforms(args["cuts"], previously_seen)
                    render_number += 1
                    target = output / f"intro-{render_number:02d}.mp4"
                    cuts = render_video(args["cuts"], sources, target)
                    latest = target
                    reviewed_transcript = False
                    length = duration(target)
                    pending_render_checks = [
                        round(
                            sum(item["out"] - item["in"] for item in cuts[:index]),
                            3,
                        )
                        for index in range(1, len(cuts))
                    ] or [round(length, 3)]
                    result = {
                        "render": target.name,
                        "duration": length,
                        "cuts": cuts,
                        "review_waveform_at_seconds": pending_render_checks,
                    }
                else:
                    source = args["source"]
                    path = latest if source == "render" else sources[source]
                    if path is None:
                        raise ValueError("Render a video first")
                    if name == "get_video":
                        media = video_frames(path)
                        result = {
                            "source": source,
                            "file": path.name,
                            "duration": duration(path),
                            "attached": True,
                        }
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
                        marker = round(float(args["cut_seconds"]), 3)
                        if source == "render":
                            pending_render_checks = [
                                center
                                for center in pending_render_checks
                                if abs(center - marker) > 0.1
                            ]
                        else:
                            seen_waveforms.add((source, marker))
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
                            result["quiet_intervals_seconds_below_minus_35_db"] = (
                                quiet_intervals(path, minimum_seconds=0.1)
                            )
                            reviewed_transcript = True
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
            append_message(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "name": name,
                    "content": json.dumps(result),
                },
                tool_timing={
                    "started_at": tool_started_at,
                    "ended_at": timestamp(),
                    "elapsed_ms": round((perf_counter() - tool_start) * 1000, 3),
                },
            )
            if media:
                observations.append(
                    (
                        call["id"],
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "text",
                                    "text": f"Media returned by tool call {call['id']}: {result}",
                                },
                                *media,
                            ],
                        },
                    )
                )
        for call_id, observation in observations:
            append_message(observation, tool_observation=call_id)
    message = f"Agent did not finish within 16 turns. See {trace.path}"
    trace.append(
        "error", turn_id=1, error={"class": "RuntimeError", "message": message}
    )
    raise RuntimeError(message)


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
    parser.add_argument(
        "--list-only",
        action="store_true",
        help="propose an edit list without rendering",
    )
    args = parser.parse_args()
    if args.list_only and args.revise:
        parser.error("--list-only cannot revise an existing render")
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
        sources,
        transcripts,
        output,
        prior_cuts,
        args.review_joins,
        args.brief,
        args.list_only,
    )
    final = json.dumps(result, indent=2)
    (output / "final.json").write_text(final + "\n")
    print(final)


if __name__ == "__main__":
    main()

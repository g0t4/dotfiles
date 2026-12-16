"""Write and read review chapters for straight cuts at normal playback speed."""

import argparse
import json
import math
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from take_catalog import metadata_args
from timecode import format_timecode


@dataclass(frozen=True)
class TakeSpan:
    number: int
    start: float
    end: float
    source: float
    title: str
    hold_next_ms: int = 0

    @property
    def label(self):
        return f"Take {self.number:03d}"

    def source_at(self, position):
        if self.hold_next_ms:
            position = min(position, self.end - self.hold_next_ms / 1000)
        return self.source + max(0, position - self.start)

    def reference(self, position):
        return (
            f"{self.label} @ {format_timecode(self.source_at(position))}"
            f" · Edit {format_timecode(position)}"
        )

    def chapter_title(self):
        name = f"{self.label} @ {format_timecode(self.source)}"
        if self.title or self.hold_next_ms:
            name += f" · {self.title}"
        if self.hold_next_ms:
            name += f" [hold-next={self.hold_next_ms}ms]"
        return name


_TITLE = re.compile(
    r"Take ([0-9]{1,9}) @ (?:([0-9]{2,6}):)?([0-5][0-9]):([0-5][0-9]\.[0-9]{3})(?: · (.*))?"
)


def read_spans(chapters, duration):
    """mpv reports chapter starts. Ordinary chapters also end the previous span."""
    spans = []
    for i, chapter in enumerate(chapters):
        match = _TITLE.fullmatch(chapter.get("title") or "")
        if not match:
            continue
        number, hours, minutes, seconds, title = match.groups()
        source = int(hours or 0) * 3600 + int(minutes) * 60 + float(seconds)
        start = chapter["time"]
        end = chapters[i + 1]["time"] if i + 1 < len(chapters) else duration
        if 0 <= start < min(end, duration) and int(number) > 0:
            hold = 0
            suffix = re.search(r" \[hold-next=([0-9]{1,5})ms\]$", title or "")
            if (
                suffix
                and end < duration
                and _TITLE.fullmatch(chapters[i + 1].get("title") or "")
                and 0 < int(suffix[1]) < round((end - start) * 1000)
            ):
                hold = int(suffix[1])
                title = title[: suffix.start()]
            spans.append(
                TakeSpan(
                    int(number), start, min(end, duration), source, title or "", hold
                )
            )
    return spans


def write_chapters(video, cuts, output, *, session=None):
    """Keep the video and audio packets. The new chapter table replaces the old one."""
    if output.exists():
        raise FileExistsError(output)
    if not cuts:
        raise ValueError("Expected at least one cut")
    duration = float(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(video),
            ]
        )
    )
    starts = [round(cut["start"] * 1000) for cut in cuts] + [round(duration * 1000)]
    metadata = [";FFMETADATA1"]
    for i, cut in enumerate(cuts):
        start, end = starts[i : i + 2]
        take, source = cut["take"], cut["source"]
        if not 0 <= start < end or type(take) is not int or not 1 <= take <= 999999999:
            raise ValueError(f"Invalid take number or chapter bounds at cut {i + 1}")
        if not math.isfinite(source) or source < 0:
            raise ValueError(f"Invalid source time at cut {i + 1}")
        title = " ".join(cut.get("title", "").splitlines()).strip()
        span = TakeSpan(take, start / 1000, end / 1000, source, title)
        escaped = re.sub(r"([\\=;#])", r"\\\1", span.chapter_title())
        metadata += [
            "[CHAPTER]",
            "TIMEBASE=1/1000",
            f"START={start}",
            f"END={end}",
            f"title={escaped}",
        ]
    subprocess.run(
        [
            "ffmpeg",
            "-n",
            "-v",
            "error",
            "-i",
            str(video),
            "-f",
            "ffmetadata",
            "-i",
            "pipe:0",
            "-map",
            "0:v",
            "-map",
            "0:a?",
            "-map",
            "0:s?",
            "-map_metadata",
            "0",
            "-map_chapters",
            "1",
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            *metadata_args(session),
            str(output),
        ],
        input=("\n".join(metadata) + "\n").encode(),
        check=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Embed take numbers and camera in-points in a new review MP4.",
        epilog="Example: python take_chapters.py review.mp4 cuts.json review-takes.mp4 --session session.json",
    )
    parser.add_argument("video", type=Path)
    parser.add_argument(
        "cuts",
        type=Path,
        help='JSON list in seconds, e.g. [{"start":0,"take":2,"source":1.167,"title":"Opening"}]',
    )
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--session",
        type=Path,
        help="Include recorder labels and omitted take references in a private review",
    )
    args = parser.parse_args()
    write_chapters(
        args.video, json.loads(args.cuts.read_text()), args.output, session=args.session
    )

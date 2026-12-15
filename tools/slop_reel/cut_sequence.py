"""In-memory dialogue selections. All intervals are half open, in milliseconds."""

import subprocess
from dataclasses import dataclass
from pathlib import Path

from take_chapters import TakeSpan
from take_feedback import Feedback, original
from timecode import format_timecode


@dataclass(frozen=True)
class Piece:
    origin: TakeSpan
    marks: Feedback
    hold_ms: int = 0

    @classmethod
    def from_span(cls, span):
        return cls(span, Feedback(*original(span)))

    @property
    def length(self):
        return self.marks.out_ms - self.marks.in_ms

    def split(self, at):
        if not self.marks.in_ms < at < self.marks.out_ms:
            raise ValueError("Split inside the green selection.")
        return (
            Piece(self.origin, Feedback(self.marks.in_ms, at)),
            Piece(self.origin, Feedback(at, self.marks.out_ms), self.hold_ms),
        )


def stamp(ms):
    return format_timecode(ms / 1000)


def handoff(name, original_spans, pieces):
    lines = [f"{name} · Playground · Source ranges in order, Out exclusive"]
    for span in original_spans:
        selected = [p for p in pieces if p.origin == span]
        if selected == [Piece.from_span(span)]:
            continue
        before, after = original(span)
        target = f"{span.label} @ edit {format_timecode(span.start)} · {stamp(before)}–{stamp(after)}"
        ranges = [
            f"{stamp(p.marks.in_ms)}–{stamp(p.marks.out_ms)}"
            + (" ✓" if p.marks.approved else "")
            + (f" then silent freeze {p.hold_ms} ms" if p.hold_ms else "")
            for p in selected
        ]
        lines.append(f"{target} → " + (" then ".join(ranges) or "remove"))
    if len(lines) == 1:
        lines.append("No changes")
    return "\n".join(lines)


def _entry(path, start, length):
    text = str(path)
    return f"%{len(text.encode())}%{text},{start / 1000:.3f},{length / 1000:.3f}"


def freeze(directory, source, end, duration):
    """Cache an edit-only still with a silent stereo track for mpv's EDL."""
    dest = Path(directory) / f"{source.parent.name}-{source.name}-{end}-{duration}.mp4"
    if dest.is_file():
        return dest
    # Chapter times round to ms. E.g. 17.267 already includes the first
    # incoming frame at 17.266667. Seek to the previous 30 fps frame.
    start = max(0, (round(end * 30 / 1000) - 1) / 30 - 0.001)
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-ss",
                str(start),
                "-i",
                source,
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=stereo",
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-map_chapters",
                "-1",
                "-map_metadata",
                "-1",
                "-vf",
                "trim=end_frame=1,setpts=PTS-STARTPTS,scale=min(1920\\,iw):-2,tpad=stop_mode=clone:stop=-1,fps=30",
                "-t",
                str(duration / 1000 + 0.1),
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "12",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                dest,
            ],
            check=True,
            timeout=15,
            capture_output=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        dest.unlink(missing_ok=True)
        raise ValueError(f"Could not create silent hold at {stamp(end)}") from exc
    return dest


def playlist(path, pieces, raw_path, delay, hold_dir=None):
    """Reuse composited picture and sound. Extended pieces need original media."""
    video, audio = [], []
    extended = False
    for piece in pieces:
        a, b = original(piece.origin)
        start = piece.marks.in_ms
        if start >= a and piece.marks.out_ms <= b:
            offset = round(piece.origin.start * 1000) + start - a
            entry = _entry(path, offset, piece.length)
            video.append(entry)
            audio.append(entry)
        else:
            raw = raw_path(piece.origin.number)
            if not raw.is_file():
                raise ValueError(f"Missing full recording for {piece.origin.label}")
            extended = True
            # Keep the framed picture wherever it exists, even if the
            # selection extends by only one frame. Use continuous source audio.
            end = piece.marks.out_ms
            if start < a:
                video.append(_entry(raw, start, min(a, end) - start))
            left, right = max(a, start), min(b, end)
            if right > left:
                offset = round(piece.origin.start * 1000) + left - a
                video.append(_entry(path, offset, right - left))
            if end > b:
                video.append(_entry(raw, max(b, start), end - max(b, start)))
            audio.append(_entry(raw, start - delay, piece.length))
        if piece.hold_ms:
            end = piece.marks.out_ms
            if a < end <= b:
                source = path
                end = round(piece.origin.start * 1000) + end - a
            else:
                source = raw_path(piece.origin.number)
            still = freeze(hold_dir, source, end, piece.hold_ms)
            entry = _entry(still, 0, piece.hold_ms)
            video.append(entry)
            audio.append(entry)
    edl = "edl://" + ";".join(video)
    if extended:
        edl += ";!new_stream;" + ";".join(audio)
    return edl, extended

"""In-memory dialogue selections. All intervals are half open, in milliseconds."""

from dataclasses import dataclass

from take_chapters import TakeSpan
from take_feedback import Feedback, original
from timecode import format_timecode


@dataclass(frozen=True)
class Piece:
    origin: TakeSpan
    marks: Feedback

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
            Piece(self.origin, Feedback(at, self.marks.out_ms)),
        )


def stamp(ms):
    return format_timecode(ms / 1000)


def handoff(name, original_spans, pieces):
    lines = [f"{name} · Playground · Source ranges in order, Out exclusive"]
    for span in original_spans:
        selected = [p.marks for p in pieces if p.origin == span]
        if selected == [Feedback(*original(span))]:
            continue
        before, after = original(span)
        target = f"{span.label} @ edit {format_timecode(span.start)} · {stamp(before)}–{stamp(after)}"
        ranges = [
            f"{stamp(m.in_ms)}–{stamp(m.out_ms)}" + (" ✓" if m.approved else "")
            for m in selected
        ]
        lines.append(f"{target} → " + (" then ".join(ranges) or "remove"))
    if len(lines) == 1:
        lines.append("No changes")
    return "\n".join(lines)


def _entry(path, start, length):
    text = str(path)
    return f"%{len(text.encode())}%{text},{start / 1000:.3f},{length / 1000:.3f}"


def playlist(path, pieces, raw_path, delay):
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
    edl = "edl://" + ";".join(video)
    if extended:
        edl += ";!new_stream;" + ";".join(audio)
    return edl, extended

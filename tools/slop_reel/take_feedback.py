"""Draft source trims and approvals for individual occurrences in a review."""

import json
import time
import uuid
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime

from PySide6.QtCore import QIODevice, QSaveFile

from timecode import format_timecode


def original(span):
    return round(span.source * 1000), round(span.source_at(span.end) * 1000)


@dataclass(frozen=True)
class Feedback:
    in_ms: int
    out_ms: int
    approved: bool = False

    @property
    def seconds(self):
        return self.in_ms / 1000, self.out_ms / 1000

    def at_playhead(self, edge, position, duration):
        mark = min(round(duration * 1000), max(0, round(position * 1000)))
        if edge == "in" and mark >= self.out_ms:
            raise ValueError("Set Out later first. In must precede Out.")
        if edge == "out" and mark <= self.in_ms:
            raise ValueError("Set In earlier first. Out must follow In.")
        return self.nudge(edge, mark - self.boundary(edge), duration)

    def boundary(self, edge):
        return self.in_ms if edge == "in" else self.out_ms

    def step(self, edge, direction, duration, *, fine):
        if fine:
            return self.nudge(edge, 5 * direction, duration)
        # Use adjacent 30 fps output timestamps so 30 clicks total exactly 1 s.
        frame = round(self.boundary(edge) * 30 / 1000)
        delta = round((frame + direction) * 1000 / 30) - round(frame * 1000 / 30)
        return self.nudge(edge, delta, duration)

    def nudge(self, edge, delta, duration):
        limit = round(duration * 1000)
        if edge == "in":
            start = max(0, min(self.out_ms - 1, self.in_ms + delta))
            return self if start == self.in_ms else Feedback(start, self.out_ms)
        end = max(self.in_ms + 1, min(limit, self.out_ms + delta))
        return self if end == self.out_ms else Feedback(self.in_ms, end)

    def toggle(self):
        return replace(self, approved=not self.approved)

    def describe(self, span):
        a, b = original(span)

        def stamp(ms):
            return format_timecode(ms / 1000)

        text = f"{span.label} · Edit {format_timecode(span.start)}"
        if (a, b) != (self.in_ms, self.out_ms):
            text += (
                f" · Source IN {stamp(a)} → {stamp(self.in_ms)} ({self.in_ms - a:+d} ms)"
                f" · OUT {stamp(b)} → {stamp(self.out_ms)} ({self.out_ms - b:+d} ms)"
            )
        if self.approved:
            text += " · Good Job ✓"
        return text


class Reviews:
    def __init__(self, video):
        self.session = uuid.uuid4().hex
        self.started = time.monotonic_ns()
        self.video = video.name
        self.history = video.with_name(video.name + ".review.jsonl")
        self.path = video.with_name(video.name + ".review.json")

    def key(self, span):
        a, b = original(span)
        return f"{span.label} · Edit {format_timecode(span.start)} · Source {a}–{b} ms"

    def read(self):
        try:
            rows = json.loads(self.path.read_text())
        except FileNotFoundError:
            return {}
        if not isinstance(rows, dict):
            raise ValueError("Invalid review file")  # noqa: TRY004 - malformed JSON content
        return rows

    def markers(self, spans):
        rows = self.read()
        return {
            span: "✓" if self.parse(rows[self.key(span)]).approved else "✎"
            for span in spans
            if self.key(span) in rows
        }

    def get(self, span):
        data = self.read().get(self.key(span))
        if data is None:
            return Feedback(*original(span))
        return self.parse(data)

    @staticmethod
    def parse(data):
        try:
            item = Feedback(**data)
        except TypeError as error:
            raise ValueError("Invalid review entry") from error
        if not (
            type(item.in_ms) is type(item.out_ms) is int
            and 0 <= item.in_ms < item.out_ms
            and type(item.approved) is bool
        ):
            raise ValueError("Invalid review bounds")
        return item

    def record(self, span, event, item, **details):
        row = {
            "version": 2,
            "session": self.session,
            "elapsed_ms": (time.monotonic_ns() - self.started) // 1_000_000,
            "utc": datetime.now(UTC).isoformat(),
            "video": self.video,
            "event": event,
            "take": span.number if span else None,
            "edit_start_ms": round(span.start * 1000) if span else None,
            "edit_end_ms": round(span.end * 1000) if span else None,
            "proposal": asdict(Feedback(*original(span))) if span else None,
            "current": asdict(item) if item else None,
            **details,
        }
        try:
            with self.history.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row) + "\n")
        except OSError as error:
            return f"History unavailable: {error}"
        return None

    def save(self, span, item, *, view="timeline", reset=False, **details):
        rows = self.read()
        key = self.key(span)
        previous = self.parse(rows[key]) if key in rows else Feedback(*original(span))
        if item == previous:
            return None
        if item == Feedback(*original(span)):
            rows.pop(key, None)
        else:
            rows[key] = asdict(item)
        payload = (json.dumps(rows, ensure_ascii=False, indent=2) + "\n").encode()
        file = QSaveFile(str(self.path))
        if (
            not file.open(QIODevice.OpenModeFlag.WriteOnly)
            or file.write(payload) != len(payload)
            or not file.commit()
        ):
            raise OSError(file.errorString())
        if reset:
            event = "reset"
        elif previous.seconds != item.seconds:
            event = "trim"
        else:
            event = "approve" if item.approved else "unapprove"
        return self.record(
            span, event, item, previous=asdict(previous), view=view, **details
        )

    def copy_text(self, span, reference):
        item = self.get(span)
        if item == Feedback(*original(span)):
            return reference
        return f"{self.video} · {item.describe(span)}"

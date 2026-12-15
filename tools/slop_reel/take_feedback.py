"""Draft source trims and approvals for individual occurrences in a review."""

import json
from dataclasses import asdict, dataclass, replace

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

    def save(self, span, item):
        rows = self.read()
        if item == Feedback(*original(span)):
            rows.pop(self.key(span), None)
        else:
            rows[self.key(span)] = asdict(item)
        payload = (json.dumps(rows, ensure_ascii=False, indent=2) + "\n").encode()
        file = QSaveFile(str(self.path))
        if (
            not file.open(QIODevice.OpenModeFlag.WriteOnly)
            or file.write(payload) != len(payload)
            or not file.commit()
        ):
            raise OSError(file.errorString())

    def copy_text(self, span, reference):
        item = self.get(span)
        if item == Feedback(*original(span)):
            return reference
        return f"{self.path.name.removesuffix('.review.json')} · {item.describe(span)}"

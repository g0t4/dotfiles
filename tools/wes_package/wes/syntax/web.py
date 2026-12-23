"""Render source from stdin as escaped, individually styled HTML lines."""

from html import escape
import json
import sys

from . import load_palette
from .highlighting import source_spans


def source_html(source: str, filename: str) -> dict[str, str]:
    """Keep line breaks outside spans so callers can add their own gutters."""
    colors = load_palette()
    lines = source.split("\n")
    output = []
    for line, spans in zip(lines, source_spans(lines, filename, colors), strict=True):
        parts = []
        cursor = 0
        for span in spans:
            start, end = max(cursor, span["start"]), span["end"]
            if end <= start:
                continue
            parts.append(escape(line[cursor:start], quote=False))
            content = escape(line[start:end], quote=False)
            parts.append(f'<span style="color:{span["color"]}">{content}</span>')
            cursor = end
        parts.append(escape(line[cursor:], quote=False))
        output.append("".join(parts))
    return {"html": "\n".join(output), "background": colors["background"], "text": colors["text"]}


if __name__ == "__main__":
    print(json.dumps(source_html(sys.stdin.read(), sys.argv[1])))

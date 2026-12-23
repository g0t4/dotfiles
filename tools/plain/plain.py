"""plain - strip ANSI escape sequences from text.

Given a file (or stdin) it writes the text with all ANSI/VT escape sequences
(colors, bold, cursor moves, titles, etc.) removed. Reads stdin when no file
argument is given, so it composes with ``|``:

    plain as
    cat as | plain
    plain < as
    plain --strip-all < as

By default the output keeps the original line structure, so the file is
byte-for-byte the input minus escape sequences.

Modes:
    (default)    strip CSI escapes (``\x1b[...``), including SGR color/style
                sequences, and OSC (``\x1b]...\x07``) sequences.
    --strip-all  also strip stray control characters and trailing whitespace,
                for a truly plain dump.

This is a pure-stdlib tool (re + argparse + sys).
"""

from __future__ import annotations

import argparse
import re
import sys
from typing import Any

# "ESC [ ... final-byte" CSI sequences: intermediates 0x30-0x3F then a final
# byte in 0x40-0x7E (e.g. "m", "?", "h", "l").
_CSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")

# "ESC ] ... (ST | BEL | ESC \)" OSC sequences (window titles, hyperlinks).
_OSC_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")

# Other escape-prefixed sequences: ESC + intermediates + one final byte
# (e.g. ESC c, ESC ( B, ESC # 8). This is deliberately checked after the OSC
# and CSI patterns so those get matched first.
_STRAY_ESC_RE = re.compile(r"\x1b[ -/]*[@-~]")

# C0/C1 control characters except newline, carriage return, and tab.
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x85\x8d\x96\x97]")


def strip_ansi(text: str, *, strip_all: bool = False) -> str:
    """Remove ANSI/VT escape sequences from ``text``.

    ``strip_all`` additionally removes remaining control characters (keeping
    newline, carriage return, and tab) and trailing whitespace.
    """
    text = _OSC_RE.sub("", text)
    text = _CSI_RE.sub("", text)
    text = _STRAY_ESC_RE.sub("", text)
    if strip_all:
        text = _CONTROL_RE.sub("", text)
        text = "\n".join(line.rstrip() for line in text.splitlines())
        if text and not text.endswith("\n"):
            text += "\n"
    return text


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plain",
        description="Strip ANSI escape sequences from a file (or stdin).",
        epilog="Without a file argument, reads stdin (e.g. `cat as | plain`).",
    )
    parser.add_argument(
        "file",
        nargs="?",
        help="file to process (omit to read stdin)",
    )
    parser.add_argument(
        "-a",
        "--strip-all",
        action="store_true",
        help="also strip stray control characters and trailing whitespace",
    )
    parser.add_argument(
        "-v",
        "--version",
        action="version",
        version="plain 0.1.0",
    )
    return parser


def main(
    argv: list[str] | None = None,
    stdin: Any = sys.stdin,
    stdout: Any = None,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    stream = stdout if stdout is not None else sys.stdout

    if args.file is None:
        text = stdin.read()
    else:
        try:
            with open(args.file, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError as error:
            print(f"plain: {error}", file=sys.stderr)
            return 1

    print(strip_ansi(text, strip_all=args.strip_all), end="", file=stream)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

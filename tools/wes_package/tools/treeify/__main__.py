"""treeify: convert a flat list of paths into a tree view.

Reads paths from stdin (one per line, or NUL-separated with --null) and
renders them as a tree. By default, unicode branch characters are used;
pass --ascii for ASCII characters, or --icons to prepend a Nerd Font icon
to each entry based on its type (folder, or by file extension).

Input ANSI color codes are stripped (e.g. from ``fd --color always``);
with --color (default auto: colorize when stdout is a terminal and
NO_COLOR is unset) entry names are colored from the palette's fs_* roles —
directories, symlinks, executables, and special files — with regular files
left in the default text color.
"""

# PYTHON_ARGCOMPLETE_OK

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from wes.treeify.color import scheme_for_color_option
from wes.treeify.tree import treeify_paths


def build_parser() -> object:
    """Build the argument parser."""
    import argparse

    parser = argparse.ArgumentParser(
        prog="treeify",
        description="Convert a flat list of paths into a tree view.",
    )
    parser.add_argument(
        "--ascii",
        action="store_true",
        help="Use ASCII branch characters instead of unicode",
    )
    parser.add_argument(
        "--null",
        "-0",
        action="store_true",
        help="Paths are separated by null characters instead of new lines",
    )
    parser.add_argument(
        "--icons",
        action="store_true",
        help="Prepend a Nerd Font icon to each entry based on file type",
    )
    parser.add_argument(
        "--color",
        choices=["always", "never", "auto"],
        default="auto",
        help=(
            "color entry names from the palette's fs_* roles "
            "(default: auto, colors when stdout is a terminal and NO_COLOR is unset)"
        ),
    )
    parser.add_argument(
        "--palette",
        type=Path,
        help="palette YAML or JSON file (default: wes.syntax's palette.yaml)",
    )
    parser.add_argument(
        "--theme",
        help="override the palette's default theme",
    )
    return parser


def enable_argcomplete(parser: object) -> None:
    """Enable argcomplete if available."""
    try:
        import argcomplete
    except ImportError:
        return
    argcomplete.autocomplete(parser)


def _read_paths(null_separated: bool) -> list[str]:
    """Read paths from stdin, one per line or NUL-separated."""
    if null_separated:
        data = sys.stdin.buffer.read()
        return [part.decode("utf-8", errors="replace") for part in data.split(b"\0") if part]
    return [line.rstrip("\n") for line in sys.stdin]


def run(args: object) -> int:
    """Run the treeify tool."""
    try:
        scheme = scheme_for_color_option(
            args.color,
            isatty=sys.stdout.isatty(),
            palette=args.palette,
            theme=args.theme,
        )
    except (OSError, ValueError) as error:
        sys.stderr.write(f"treeify: {error}\n")
        return 1
    paths = _read_paths(args.null)
    output = treeify_paths(paths, ascii_mode=args.ascii, icons=args.icons, scheme=scheme)
    if output:
        sys.stdout.write(output + "\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Main entry point."""
    parser = build_parser()
    enable_argcomplete(parser)
    args = parser.parse_args(argv)
    return run(args)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BrokenPipeError:
        raise SystemExit(0) from None

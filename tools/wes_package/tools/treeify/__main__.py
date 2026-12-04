"""treeify: convert a flat list of paths into a tree view.

Reads paths from stdin (one per line, or NUL-separated with --null) and
renders them as a tree. By default, unicode branch characters are used;
pass --ascii for ASCII characters, or --icons to prepend a Nerd Font icon
to each entry based on its type (folder, or by file extension).
"""

# PYTHON_ARGCOMPLETE_OK

from __future__ import annotations

import sys
from collections.abc import Sequence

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
    paths = _read_paths(args.null)
    output = treeify_paths(paths, ascii_mode=args.ascii, icons=args.icons)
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

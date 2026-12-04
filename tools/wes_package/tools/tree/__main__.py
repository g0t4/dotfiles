"""tree: list files with fd and render as a tree.

Combines ``fd`` (to find files) and ``treeify`` (to render them) into a
single command. By default, unicode branch characters are used; pass
--ascii for ASCII characters.
"""

# PYTHON_ARGCOMPLETE_OK

from __future__ import annotations

import sys
from collections.abc import Sequence

from wes.tree import render_directory


def build_parser() -> object:
    """Build the argument parser."""
    import argparse

    parser = argparse.ArgumentParser(
        prog="tree",
        description="List files with fd and render as a tree.",
    )
    parser.add_argument(
        "--ascii",
        action="store_true",
        help="Use ASCII branch characters instead of unicode",
    )
    parser.add_argument(
        "--hidden",
        "-H",
        action="store_true",
        help="Include hidden files and directories",
    )
    parser.add_argument(
        "--depth",
        "-d",
        type=int,
        help="Maximum directory depth to display",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Directory to tree (default: current directory)",
    )
    return parser


def enable_argcomplete(parser: object) -> None:
    """Enable argcomplete if available."""
    try:
        import argcomplete
    except ImportError:
        return
    argcomplete.autocomplete(parser)


def run(args: object) -> int:
    """Run the tree command."""
    output = render_directory(
        args.path,
        hidden=args.hidden,
        max_depth=args.depth,
        ascii_mode=args.ascii,
    )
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

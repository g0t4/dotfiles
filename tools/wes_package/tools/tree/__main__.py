"""tree: list files with fd and render as a tree.

Combines ``fd`` (to find files) and ``treeify`` (to render them) into a
single command. By default, unicode branch characters are used; pass
--ascii for ASCII characters.

Common ``fd`` options are accepted directly:

    tree --glob '*.py' ~/project
    tree --type file --extension py ~/project
    tree --color always ~/project

For any other ``fd`` option, use ``--`` to pass everything after it to fd:

    tree --ascii ~/project -- --exclude node_modules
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
        epilog=(
            "Common fd options accepted directly: --glob, --type, "
            "--extension, --color, --hidden, --max-depth.\n"
            "For any other fd option, use '--' to pass everything after it "
            "to fd, e.g. tree --ascii ~/project -- --exclude node_modules"
        ),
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
        help="Use NUL separators for fd output (passes --print0 to fd)",
    )
    parser.add_argument(
        "--hidden",
        "-H",
        action="store_true",
        help="Include hidden files and directories (passed to fd)",
    )
    parser.add_argument(
        "--max-depth",
        "-d",
        type=int,
        help="Limit directory traversal to a given depth (passed to fd)",
    )
    parser.add_argument(
        "--glob",
        "-g",
        metavar="PATTERN",
        help="Glob pattern to search for (e.g. '*.py'); adds --glob to fd",
    )
    parser.add_argument(
        "--type",
        "-t",
        help="Filter by file type: f, d, l, s, p, b, c, x, e (passed to fd)",
    )
    parser.add_argument(
        "--extension",
        "-e",
        help="Filter by file extension (passed to fd)",
    )
    parser.add_argument(
        "--color",
        "-c",
        choices=("auto", "always", "never"),
        help="When to use color for fd output (passed to fd)",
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


def _build_fd_args(args: object, fd_args: list[str] | None = None) -> list[str]:
    """Build the fd command args from parsed tree args + pass-through."""
    fd_command: list[str] = []

    if args.glob:
        fd_command.append("--glob")
    if args.type:
        fd_command.extend(["--type", args.type])
    if args.extension:
        fd_command.extend(["--extension", args.extension])
    if args.color:
        fd_command.extend(["--color", args.color])
    if args.hidden:
        fd_command.append("--hidden")
    if args.max_depth is not None:
        fd_command.extend(["--max-depth", str(args.max_depth)])
    if fd_args:
        fd_command.extend(fd_args)

    return fd_command


def _resolve_pattern(args: object) -> str:
    """Determine the fd search pattern."""
    return args.glob or "."


def run(args: object, fd_args: list[str] | None = None) -> int:
    """Run the tree command."""
    fd_command = _build_fd_args(args, fd_args)
    pattern = _resolve_pattern(args)

    output = render_directory(
        args.path,
        ascii_mode=args.ascii,
        extra_args=fd_command,
        pattern=pattern,
        null_separated=args.null,
    )
    if output:
        sys.stdout.write(output + "\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Main entry point."""
    if argv is None:
        argv = sys.argv[1:]

    # Split at -- separator: everything after -- goes to fd
    fd_args: list[str] = []
    if "--" in argv:
        idx = argv.index("--")
        tree_argv = list(argv[:idx])
        fd_args = list(argv[idx + 1:])
    else:
        tree_argv = list(argv)

    parser = build_parser()
    enable_argcomplete(parser)
    args = parser.parse_args(tree_argv)
    return run(args, fd_args)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BrokenPipeError:
        raise SystemExit(0) from None

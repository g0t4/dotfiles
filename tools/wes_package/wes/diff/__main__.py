"""Show a unified diff, or capture and replay a troublesome patch."""

import argparse
import os
from pathlib import Path
import shutil
import sys

from . import ALGORITHMS, git_patch, render_patch
from .catalog import capture_case, local_cases, read_case


def _read_patch(path: str | None) -> bytes:
    return sys.stdin.buffer.read() if path in (None, "-") else Path(path).read_bytes()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="wes-diff", description=__doc__)
    parser.add_argument("paths", nargs="*", metavar="PATH", help="a patch, or two paths to compare")
    parser.add_argument("--color", choices=("auto", "always", "never"), default="auto")
    parser.add_argument("-y", "--side-by-side", action="store_true", help="show numbered columns")
    parser.add_argument("--width", type=int, help="total terminal width of the two columns")
    parser.add_argument("--word-diff", action=argparse.BooleanOptionalAction, default=True,
                        help="emphasize changed words in paired lines (default: on)")
    parser.add_argument("--label-before", help="display label for the first path")
    parser.add_argument("--label-after", help="display label for the second path")
    parser.add_argument("--algorithm", choices=ALGORITHMS, help="Git algorithm for a new comparison")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--capture", metavar="NAME", help="save a patch and its repro notes")
    mode.add_argument("--replay", metavar="NAME", help="show a saved or built-in case")
    mode.add_argument("--replay-all", metavar="NAME", help="compare one case in Wes, Delta, and icdiff")
    parser.add_argument("--cases-dir", type=Path, help="directory to capture or replay cases")
    parser.add_argument("--tool", help="where the problem appeared")
    parser.add_argument("--command", help="command that reproduced the problem, recorded as text")
    parser.add_argument("--problem", help="what was hard to read or wrong")
    parser.add_argument("--expect", help="what a better view would show")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_intermixed_args(argv)

    if args.capture:
        if len(args.paths) > 1 or args.algorithm:
            parser.error("--capture takes one patch path or stdin")
        if not all((args.tool, args.command, args.problem)):
            parser.error("--capture requires --tool, --command, and --problem")
    elif any(value is not None for value in (args.tool, args.command, args.problem, args.expect)):
        parser.error("repro notes require --capture")
    replay = args.replay if args.replay is not None else args.replay_all
    if replay is not None and (args.paths or args.algorithm):
        parser.error("replay takes only a case name")
    if len(args.paths) > 2:
        parser.error("provide one patch or two paths to compare")

    compare = len(args.paths) == 2
    labels = None
    if args.label_before is not None or args.label_after is not None:
        if not (compare and args.side_by_side):
            parser.error("path labels require a two-path side-by-side comparison")
        labels = (args.label_before or args.paths[0], args.label_after or args.paths[1])
    if args.width is not None and args.width <= 0:
        parser.error("--width must be positive")
    working_tree = not args.paths and sys.stdin.isatty() and not args.capture and replay is None
    if args.algorithm and not (compare or working_tree):
        parser.error("--algorithm requires a new comparison")

    try:
        if args.capture:
            path = capture_case(
                args.cases_dir or local_cases(), args.capture, _read_patch(next(iter(args.paths), None)),
                tool=args.tool, command=args.command, problem=args.problem, expect=args.expect,
            )
            print(path)
            return 0
        if replay is not None:
            patch = read_case(replay, args.cases_dir)
        elif compare or working_tree:
            patch = git_patch(args.paths, algorithm=args.algorithm)
        else:
            patch = _read_patch(next(iter(args.paths), None))

        colored = args.color == "always" or (
            args.color == "auto" and sys.stdout.isatty() and "NO_COLOR" not in os.environ
        )
        if args.replay_all is not None:
            from .comparison import render_comparison

            width = args.width or shutil.get_terminal_size().columns
            output = render_comparison(patch, width=width, colored=colored, word_diff=args.word_diff)
        elif args.side_by_side:
            from .side_by_side import render_side_by_side

            width = args.width or shutil.get_terminal_size().columns
            output = render_side_by_side(patch, width=width, colored=colored, word_diff=args.word_diff, labels=labels)
        else:
            output = render_patch(patch) if colored else patch
        sys.stdout.buffer.write(output)
        sys.stdout.flush()
    except BrokenPipeError:
        with open(os.devnull, "wb") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        return 0
    except (OSError, ValueError) as error:
        print(f"wes-diff: {error}", file=sys.stderr)
        return 2
    return int(compare and bool(patch))


if __name__ == "__main__":
    raise SystemExit(main())

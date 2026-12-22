"""Show a diff, compare Git revisions, or capture and replay a troublesome patch."""

import argparse
import os
import re
from pathlib import Path
import shutil
import sys
from textwrap import dedent

from . import ALGORITHMS, git_patch, render_patch, terminal_style
from .catalog import capture_case, local_cases, read_case


EXAMPLES = dedent("""
    Wes diff examples

      Compare Python definitions (experimental, net changes)
        wes-diff --functions --ref HEAD              # names across changed files
        wes-diff --functions -y --ref HEAD~4..HEAD   # include focused edits
        wes-diff --functions --worktree src/         # tracked unstaged changes
        wes-diff --functions --staged
        wes-diff --functions before.py after.py
        wes-diff --functions old-dir new-dir

      Compare two paths
    ```xonsh
        wes-diff -y before.py after.py
        wes-diff -y --algorithm histogram old-dir new-dir
        diff_two_commands 'printf before' 'printf after'  # Xonsh
    ```

      Inspect source and export both alignment passes
    ```xonsh
        wes-diff -y --syntax before.py after.py
        wes-diff --syntax --staged
        wes-diff -y --syntax --line-bg --ref HEAD
        wes-diff -y --syntax --no-dim-context --ref HEAD
        wes-diff -y --dim-changed before.py after.py
        wes-diff -y --syntax --no-changed-bg --no-dim-context --no-dim-unchanged --ref HEAD
        wes-diff --json --algorithm patience before.py after.py > comparison.json
        wes-diff --json --ref HEAD~3..HEAD | jq '.patches[].hunks[].aligned'
        git diff --no-color | wes-diff --json --no-syntax
    ```

      Compare display settings on the same patch
    ```xonsh
        wes-diff --playground --syntax --replay line-contrast
        wes-diff --playground --syntax --ref HEAD --variant=--line-bg
        wes-diff --playground --syntax --replay line-contrast --variant=--line-bg --variant=--changed-bg
        wes-diff --playground --syntax --dim-context --replay line-contrast --variant=--dim-unchanged
        wes-diff --playground --staged --variant=base --variant='--syntax --dim-context'
        diff_two_commands 'printf before' 'printf after' --playground
    ```

      View an existing patch
    ```xonsh
        wes-diff -y changes.patch
        wes-diff --color always -y changes.patch | less -R
    ```

      Save and replay cases
    ```xonsh
        wes-diff --capture table-change --tool delta \\
          --command 'git diff | delta' \\
          --problem 'New column is hard to see' changes.patch
        wes-diff -y --replay table-change
        wes-diff --compare-case-viewers markdown-table-column
    ```

    Git integration examples

      Review a repository
    ```xonsh
        wes-diff -y                                   # unstaged, from a terminal
        wes-diff -y --worktree path/to/file            # unstaged path filter (Xonsh gd)
        wes-diff -y --staged                           # staged
        wes-diff -y -4                                 # newest four commits, newest first
        wes-diff -y --last 4 path/to/file              # four latest touching this file
        wes-diff -y -- ./-4                            # literal patch file named -4
        # In columns, → marks a tab when indentation would look identical to spaces.
        wes-diff -y -W --staged path/to/file            # staged with whole-function context
        wes-diff -y --ref HEAD path/to/file            # limit the patch to one file
        wes-diff -y --ref HEAD~3..HEAD path/to/file     # same commits, scoped patches and net diff
        wes-diff -y --ref HEAD~2                       # one older commit
        wes-diff -y --ref HEAD~3..HEAD                 # per commit, then net
        wes-diff -y --ref HEAD~3..HEAD --view commits  # per commit only
        git log --patch -- path/to/file | wes-diff -y  # group file history by commit
        wes-diff -y -W --ref HEAD~3..HEAD path/to/file  # whole functions in both views
        wes-diff -y --ref HEAD~3..HEAD --view net      # net only
        wes-diff --compare-ref HEAD~3..HEAD            # Wes, Delta, and icdiff
        git diff --no-color -W HEAD~3 HEAD -- src/ | wes-diff -y
    ```

      Choose what Git compares (capital letters are refs)
        `git diff A B`                Net file changes between two snapshots
        `git diff --stat A B`         One net summary
        `git diff A...B`              Net changes from the merge base to B
        `git log --patch A..B`        A patch per commit in B's history beyond A
        `git log --stat A..B`         A summary per commit in that same set
        `git show B`                  Inspect B, with its patch if B is a commit
        `git show B:path/to/file`     Read the file as it was at B
        `git range-diff A..B C..D`    Compare two versions of a patch series

      Bring Wes into Git's patch prompt
    ```xonsh
        git -c 'interactive.diffFilter=wes-diff --color-only --compact-headers' \\
          add -p
    ```
        Xonsh uses this filter in `gap`, `grp`, and `grstp`.
        Git Tail opens diffs in Wes. Press i to compare with Delta and icdiff.
    """).strip()


def _read_patch(path: str | None) -> bytes:
    return sys.stdin.buffer.read() if path in (None, "-") else Path(path).read_bytes()


def _use_color(mode: str) -> bool:
    return mode == "always" or (
        mode == "auto" and sys.stdout.isatty() and "NO_COLOR" not in os.environ
    )


def _format_examples(color: str) -> str:
    from wes.syntax.cli_help import render_shell_examples

    return render_shell_examples(EXAMPLES, colored=_use_color(color))


class _HelpParser(argparse.ArgumentParser):
    def format_help(self) -> str:
        return f"{super().format_help()}\n{_format_examples('auto')}\n"


def build_parser() -> argparse.ArgumentParser:
    parser = _HelpParser(prog="wes-diff", description=__doc__)
    parser.add_argument("--examples", action="store_true", help="show the usage examples and Git range guide")
    parser.add_argument("paths", nargs="*", metavar="PATH",
                        help="a patch, two paths to compare, or Git path filters in worktree, staged and history modes")
    parser.add_argument("--color", choices=("auto", "always", "never"), default="auto")
    parser.add_argument("-y", "--side-by-side", action="store_true", help="show numbered columns")
    parser.add_argument("--functions", action="store_true",
                        help="experimental Python definition summary across files, add -y for focused edits")
    parser.add_argument("--width", type=int, help="total terminal width of the two columns")
    parser.add_argument("--playground", action="store_true", help="compare display variants with synchronized scrolling")
    parser.add_argument("--variant", action="append", metavar="FLAGS",
                        help="pane overrides such as --variant='--syntax --line-bg' or --variant=base")
    parser.add_argument("--json", action="store_true", help="export Git rows, Wes pairs, word and syntax spans")
    parser.add_argument("--syntax", action=argparse.BooleanOptionalAction,
                        help="highlight source by filename, tint changes and dim unchanged code "
                             "(syntax spans on by default for JSON)")
    parser.add_argument("--line-bg", action="store_true", help="tint changed lines and use teal for standalone additions")
    parser.add_argument("--changed-bg", action=argparse.BooleanOptionalAction,
                        help="tint only changed words in paired edits and whole added or removed lines")
    parser.add_argument("--dim-changed", action=argparse.BooleanOptionalAction,
                        help="dim changed words and standalone edits to emphasize shared code")
    parser.add_argument("--dim-context", action=argparse.BooleanOptionalAction, help="dim unchanged lines in colored output")
    parser.add_argument("--dim-unchanged", action=argparse.BooleanOptionalAction,
                        help="dim unchanged portions of paired edits when word diff is on")
    parser.add_argument("--word-diff", action=argparse.BooleanOptionalAction, default=True,
                        help="emphasize changed words in paired lines (default: on)")
    parser.add_argument("--label-before", help="display label for the first path")
    parser.add_argument("--label-after", help="display label for the second path")
    parser.add_argument("--algorithm", choices=ALGORITHMS, help="Git algorithm for a new comparison")
    parser.add_argument("-W", "--function-context", action="store_true",
                        help="ask Git for whole-function context when generating a patch")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--worktree", action="store_true", help="show unstaged changes, optionally limited to paths")
    mode.add_argument("--last", type=int, metavar="N", help="latest N commits touching the paths, newest first (also -N)")
    mode.add_argument("--staged", action="store_true", help="show the staged Git diff")
    mode.add_argument("--capture", metavar="NAME", help="save a patch and its repro notes")
    mode.add_argument("--replay", metavar="NAME", help="show a saved or built-in case")
    mode.add_argument("--compare-case-viewers", metavar="NAME", help="compare one case in Wes, Delta, and icdiff")
    mode.add_argument("--ref", metavar="REF", help="show a Git commit or A..B range in Wes")
    mode.add_argument("--compare-ref", metavar="REF", help="show a Git commit or A..B range in Wes, Delta, and icdiff")
    mode.add_argument("--color-only", action="store_true", help="recolor stdin for Git's interactive patch filter")
    parser.add_argument("--compact-headers", action="store_true",
                        help="hide hunk ranges and duplicate path rows with --color-only")
    parser.add_argument("--view", choices=("commits", "net", "both"),
                        help="what to show for a Git range (default: both)")
    parser.add_argument("--cases-dir", type=Path, help="directory to capture or replay cases")
    parser.add_argument("--tool", help="where the problem appeared")
    parser.add_argument("--command", help="command that reproduced the problem, recorded as text")
    parser.add_argument("--problem", help="what was hard to read or wrong")
    parser.add_argument("--expect", help="what a better view would show")
    return parser


def _has_display_options(args):
    return (args.syntax or args.line_bg or args.changed_bg or args.dim_context
            or args.dim_unchanged or args.dim_changed)


def main(argv=None):
    parser = build_parser()
    argv = list(sys.argv[1:] if argv is None else argv)
    # Preserve literal filenames after --, including negative numbers.
    end = argv.index("--") if "--" in argv else len(argv)
    options = ["--last=" + arg[1:] if re.fullmatch(r"-[0-9]+", arg) else arg for arg in argv[:end]]
    args = parser.parse_intermixed_args(options)
    args.paths.extend(argv[end + 1:])
    if args.last is not None and args.last < 1:
        parser.error("commit count must be positive")

    if args.examples:
        print(_format_examples(args.color))
        return 0
    if args.variant and not args.playground:
        parser.error("--variant requires --playground")
    if args.playground:
        if args.json:
            parser.error("--playground and --json are separate outputs")
        args.side_by_side = True
    if (args.playground or args.json or _has_display_options(args)) and (
        args.capture or args.color_only or args.compare_case_viewers or args.compare_ref
    ):
        parser.error("playground, JSON and display options require a Wes diff")
    if args.color_only and (args.paths or args.side_by_side or args.algorithm):
        parser.error("--color-only takes a unified patch on stdin")
    if args.compact_headers and not args.color_only:
        parser.error("--compact-headers requires --color-only")
    if args.capture:
        if len(args.paths) > 1 or args.algorithm:
            parser.error("--capture takes one patch path or stdin")
        if not all((args.tool, args.command, args.problem)):
            parser.error("--capture requires --tool, --command, and --problem")
    elif any(value is not None for value in (args.tool, args.command, args.problem, args.expect)):
        parser.error("repro notes require --capture")
    replay = args.replay if args.replay is not None else args.compare_case_viewers
    if replay is not None and (args.paths or args.algorithm):
        parser.error("replay takes only a case name")
    ref = args.ref if args.ref is not None else args.compare_ref
    history = ref is not None or args.last is not None
    if history and args.cases_dir is not None:
        parser.error("Git revision modes do not use a cases directory")
    if args.view is not None and (ref is None or ".." not in ref):
        parser.error("--view requires a Git range")
    positional = not (history or args.worktree or args.staged)
    compare = positional and len(args.paths) == 2
    if positional and len(args.paths) > 2:
        parser.error("provide one patch or two paths to compare")

    labels = None
    if args.label_before is not None or args.label_after is not None:
        if not (compare and (args.side_by_side or args.json)):
            parser.error("path labels require a two-path side-by-side comparison")
        labels = (args.label_before or args.paths[0], args.label_after or args.paths[1])
    if args.width is not None and args.width <= 0:
        parser.error("--width must be positive")
    working_tree = args.worktree or (
        not args.paths and sys.stdin.isatty() and not args.capture
        and replay is None and not history and not args.color_only
    )
    generates_patch = args.staged or compare or working_tree or history
    if args.algorithm and not generates_patch:
        parser.error("--algorithm requires a new comparison")
    if args.function_context and not generates_patch:
        parser.error("--function-context requires a new comparison")

    if args.functions and (
        args.json or args.playground or args.color_only or replay or args.capture
        or args.compare_ref or args.last or args.view or args.algorithm or args.function_context
        or labels or (positional and len(args.paths) == 1)
    ):
        parser.error("--functions requires two paths or a Git snapshot (--ref, --worktree, --staged)")

    def export(patches):
        if args.playground:
            from .playground import show

            return show(patches, args, width, colored, labels)
        from .structured import render_json

        sys.stdout.buffer.write(render_json(
            patches, algorithm=args.algorithm, generated=generates_patch,
            syntax=args.syntax is not False, word_diff=args.word_diff,
            function_context=args.function_context, labels=labels,
        ))
        sys.stdout.flush()

    colored = _use_color(args.color)
    width = args.width or shutil.get_terminal_size().columns
    try:
        if args.functions:
            from .definitions import compare as compare_definitions

            for block in compare_definitions(args, lambda patch: _render(patch, args, width, colored)):
                sys.stdout.buffer.write(block)
            return 0
        if args.capture:
            path = capture_case(
                args.cases_dir or local_cases(), args.capture, _read_patch(next(iter(args.paths), None)),
                tool=args.tool, command=args.command, problem=args.problem, expect=args.expect,
            )
            print(path)
            return 0
        if history:
            from .revisions import revision_patches

            patches = revision_patches(
                ref, last=args.last, view=args.view or "both", algorithm=args.algorithm, paths=args.paths,
                function_context=args.function_context,
            )
            if args.json or args.playground:
                export(patches)
                return 0
            for index, (heading, patch) in enumerate(patches):
                heading = "".join(char if char.isprintable() else ascii(char)[1:-1] for char in heading)
                if index:
                    sys.stdout.buffer.write(b"\n")
                if heading.startswith("Net diff "):
                    heading = f"━━ NET DIFF {heading.removeprefix('Net diff ')} ━━"
                    if colored:
                        heading = f"\x1b[1m{heading}\x1b[0m"
                else:
                    heading = f"=== {heading} ==="
                sys.stdout.buffer.write(f"{heading}\n".encode())
                output = _render(patch, args, width, colored) if patch else b"No changes.\n"
                sys.stdout.buffer.write(output)
                sys.stdout.flush()
            return 0
        if replay is not None:
            patch = read_case(replay, args.cases_dir)
        elif args.staged or compare or working_tree:
            patch = git_patch(
                args.paths, algorithm=args.algorithm, staged=args.staged, worktree=args.worktree,
                function_context=args.function_context,
            )
        else:
            patch = _read_patch(next(iter(args.paths), None))

        if args.json or args.playground:
            export([(None, patch)])
        else:
            sys.stdout.buffer.write(_render(patch, args, width, colored, labels=labels))
            sys.stdout.flush()
    except BrokenPipeError:
        with open(os.devnull, "wb") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        return 0
    except (OSError, ValueError) as error:
        print(f"wes-diff: {error}", file=sys.stderr)
        return 2
    return int(compare and bool(patch))


def _render(patch, args, width, colored, *, labels=None):
    if args.color_only:
        from . import render_color_only

        return render_color_only(patch, word_diff=args.word_diff, compact_headers=args.compact_headers)
    if args.compare_case_viewers is not None or args.compare_ref is not None:
        from .comparison import render_comparison

        return render_comparison(patch, width=width, colored=colored, word_diff=args.word_diff)
    # Resolve defaults only for ordinary terminal output. The playground
    # isolates individual flags, and JSON exposes both passes without styling.
    style = terminal_style(
        syntax=bool(args.syntax), word_diff=args.word_diff, line_bg=args.line_bg,
        changed_bg=args.changed_bg, dim_context=args.dim_context, dim_unchanged=args.dim_unchanged,
        dim_changed=args.dim_changed,
    )
    if args.side_by_side:
        from .side_by_side import render_side_by_side

        return render_side_by_side(patch, width=width, colored=colored, labels=labels, **style)
    if colored and _has_display_options(args):
        from .side_by_side import render_unified

        return render_unified(patch, **style)
    return render_patch(patch) if colored else patch


if __name__ == "__main__":
    raise SystemExit(main())

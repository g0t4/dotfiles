"""tree: list files with fd and render as a tree.

A thin wrapper that runs ``fd`` and pipes its output through ``treeify``.
It behaves like ``fd`` — the first positional argument is the search
pattern (regex by default, glob with ``--glob``) and the second is the
search path — but the results are rendered as a tree.

    tree txt                    # regex search 'txt' in the current dir
    tree txt ~/project          # regex search 'txt' rooted at ~/project
    tree -g '*.py'              # glob search for python files
    tree -H --exclude node_modules ~/project
    tree --ascii txt            # ascii branch characters

Everything except ``--ascii`` is passed straight to ``fd``. ``--null``/-0
is shared: it is forwarded to both ``fd`` (as ``--print0``) and ``treeify``.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence

from wes.treeify import treeify_paths


def _split_args(argv: Sequence[str]) -> tuple[bool, bool, list[str]]:
    """Split argv into treeify flags and the args to forward to fd.

    Returns ``(ascii_mode, null_mode, fd_args)``.
    """
    ascii_mode = False
    null_mode = False
    fd_args: list[str] = []

    for arg in argv:
        if arg == "--ascii":
            ascii_mode = True
        elif arg in ("--null", "-0"):
            null_mode = True
        else:
            fd_args.append(arg)

    return ascii_mode, null_mode, fd_args


def run(argv: Sequence[str]) -> int:
    """Run fd with the given args and pipe the results through treeify."""
    import subprocess

    ascii_mode, null_mode, fd_args = _split_args(argv)

    if null_mode:
        fd_args.append("--print0")

    try:
        result = subprocess.run(["fd", *fd_args], capture_output=True, text=True)
    except FileNotFoundError:
        sys.stderr.write("tree: 'fd' not found on PATH\n")
        return 127
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        return result.returncode

    if null_mode:
        paths = [p for p in result.stdout.split("\0") if p]
    else:
        paths = result.stdout.splitlines()

    output = treeify_paths(paths, ascii_mode=ascii_mode)
    if output:
        sys.stdout.write(output + "\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Main entry point."""
    if argv is None:
        argv = sys.argv[1:]
    return run(argv)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BrokenPipeError:
        raise SystemExit(0) from None

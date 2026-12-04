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
    tree --icons txt            # prepend Nerd Font icons per filetype
    tree --color never          # disable color explicitly

Everything except ``--ascii`` and ``--icons`` is passed straight to ``fd``.
``--null``/-0 is shared: it is forwarded to both ``fd`` (as ``--print0``)
and ``treeify``.
When writing to a terminal, ``--color always`` is added to ``fd`` so file
names stay colored; pass ``--color never`` (or any ``--color`` value) to
choose otherwise.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence

from wes.treeify.tree import treeify_paths


def _split_args(argv: Sequence[str]) -> tuple[bool, bool, bool, list[str]]:
    """Split argv into treeify flags and the args to forward to fd.

    Returns ``(ascii_mode, null_mode, icons, fd_args)``.
    """
    ascii_mode = False
    null_mode = False
    icons = False
    fd_args: list[str] = []
    fd_only = False

    for arg in argv:
        if fd_only:
            fd_args.append(arg)
        elif arg == "--":
            fd_only = True
            fd_args.append(arg)
        elif arg == "--ascii":
            ascii_mode = True
        elif arg == "--icons":
            icons = True
        elif arg in ("--null", "-0"):
            null_mode = True
        else:
            fd_args.append(arg)

    return ascii_mode, null_mode, icons, fd_args


def _color_explicitly_set(fd_args: list[str]) -> bool:
    """True if the user passed a --color option that we shouldn't override.

    We inject ``--color always`` so fd colorizes file names even though we
    capture its output (which makes fd think stdout isn't a tty). If the user
    already chose a color mode (always/never/auto), respect their choice.
    """
    for arg in fd_args:
        if arg == "--":
            break
        if arg == "--color" or arg == "-c":
            return True
        if arg.startswith("--color=") or (arg.startswith("-c") and len(arg) > 2):
            return True
    return False


def _add_fd_options(fd_args: list[str], *options: str) -> None:
    """Add generated fd options before the end-of-options delimiter."""
    try:
        index = fd_args.index("--")
    except ValueError:
        fd_args.extend(options)
    else:
        fd_args[index:index] = options


def run(argv: Sequence[str]) -> int:
    """Run fd with the given args and pipe the results through treeify."""
    import subprocess

    ascii_mode, null_mode, icons, fd_args = _split_args(argv)

    if null_mode:
        _add_fd_options(fd_args, "--print0")
    # fd disables color when its output is captured; force it so file names
    # stay colored when we're writing to a terminal, unless the user chose.
    if sys.stdout.isatty() and not _color_explicitly_set(fd_args):
        _add_fd_options(fd_args, "--color", "always")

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

    output = treeify_paths(paths, ascii_mode=ascii_mode, icons=icons)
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

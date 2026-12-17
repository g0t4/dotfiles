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

Everything except ``--ascii``, ``--icons``, and ``--color`` is passed
straight to ``fd``. ``--null``/-0 is shared: it is forwarded to both ``fd``
(as ``--print0``) and ``treeify``.
``--color always|never|auto`` (default ``auto``: colorize when writing to a
terminal and NO_COLOR is unset) is treeify's, not fd's: entry names are
colored from the wes.syntax palette's ``fs_*`` roles — directories,
symlinks, executables, and special files — while fd runs without color
flags. Any ANSI codes in fd's output are stripped.

One deliberate departure from ``fd``: a lone existing directory argument means
that directory, not a search pattern for its own name.

    tree ~/.local               # same as `fd . ~/.local`

``fd`` would read ``~/.local`` as the *pattern* and search the current
directory for entries named ``~/.local``, which is useless for the "show me
what is in here" case. Anything beyond that single argument keeps plain ``fd``
semantics — flags, patterns, and extra paths are untouched — so ``tree txt``,
``tree txt ~/project``, and ``tree . ~/project`` all behave exactly like
``fd``.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence

from wes.treeify.color import scheme_for_color_option
from wes.treeify.tree import treeify_paths

_MATCH_ALL_PATTERN = "."


def _expand_sole_directory_argument(argv: Sequence[str]) -> list[str]:
    """Rewrite a lone directory argument into ``. <directory>``.

    ``fd`` treats its first positional as a pattern, so ``tree ~/.local`` would
    search the current directory for entries *named* ``~/.local``. When the
    whole command is one argument that names an existing directory, insert the
    ``.`` pattern so the call means ``fd . <directory>``.

    Only the bare single-argument form is rewritten. ``.`` is already ``fd``'s
    match-all pattern for the current directory, and any other argument list is
    left exactly as ``fd`` expects.
    """
    if len(argv) != 1:
        return list(argv)

    sole_argument = argv[0]
    is_existing_directory = os.path.isdir(sole_argument)
    is_match_all_pattern = sole_argument == _MATCH_ALL_PATTERN
    if not (is_existing_directory and not is_match_all_pattern):
        return list(argv)

    return [".", sole_argument]


def _split_args(argv: Sequence[str]) -> tuple[bool, bool, bool, str, list[str]]:
    """Split argv into treeify flags and the args to forward to fd.

    Returns ``(ascii_mode, null_mode, icons, color_option, fd_args)``.

    Raises ValueError for a color option with no value.
    """
    ascii_mode = False
    null_mode = False
    icons = False
    color_option = "auto"
    fd_args: list[str] = []
    fd_only = False

    index = 0
    while index < len(argv):
        arg = argv[index]
        index += 1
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
        elif arg in ("--color", "-c"):
            if index >= len(argv):
                raise ValueError(f"{arg} requires a value")
            color_option = argv[index]
            index += 1
        elif arg.startswith("--color="):
            color_option = arg.split("=", 1)[1]
        else:
            fd_args.append(arg)

    return ascii_mode, null_mode, icons, color_option, fd_args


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

    argv = _expand_sole_directory_argument(argv)
    try:
        ascii_mode, null_mode, icons, color_option, fd_args = _split_args(argv)
        scheme = scheme_for_color_option(color_option, isatty=sys.stdout.isatty())
    except ValueError as error:
        sys.stderr.write(f"tree: {error}\n")
        return 2

    if null_mode:
        _add_fd_options(fd_args, "--print0")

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

    output = treeify_paths(paths, ascii_mode=ascii_mode, icons=icons, scheme=scheme)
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

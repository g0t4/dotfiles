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

One deliberate departure from ``fd``: when the only positional argument names
an existing directory, that directory is searched instead of matched by name.

    tree ~/.local                    # same as `fd . ~/.local`
    tree -H --exclude .git ~/.local  # flags do not change that

``fd`` would read ``~/.local`` as the *pattern* and search the current
directory for entries named ``~/.local``, which is useless for the "show me
what is in here" case. The rewrite keys off the argument being an existing
directory, so anything that is not one keeps plain ``fd`` semantics: ``tree
txt``, ``tree txt ~/project``, and ``tree src .`` all behave exactly like
``fd``. ``--exec`` and ``--search-path`` opt out entirely, since fd redefines
what its positional arguments mean there.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence

from wes.treeify.color import scheme_for_color_option
from wes.treeify.tree import treeify_paths

_MATCH_ALL_PATTERN = "."

# fd options that consume the next argument as their value, so that value is
# not a positional. Long spellings; see `fd --help` under Options.
_FD_OPTIONS_TAKING_A_VALUE = frozenset(
    {
        "--and",
        "--base-directory",
        "--batch-size",
        "--changed-after",
        "--changed-before",
        "--changed-within",
        "--change-newer-than",
        "--change-older-than",
        "--color",
        "--exclude",
        "--exec",
        "--exec-batch",
        "--extension",
        "--format",
        "--ignore-contain",
        "--ignore-file",
        "--max-depth",
        "--max-results",
        "--min-depth",
        "--exact-depth",
        "--newer",
        "--older",
        "--owner",
        "--path-separator",
        "--search-path",
        "--size",
        "--threads",
        "--type",
    }
)

# Same, for fd's single-letter options spelled with one dash ("-t f", "-E pyc").
_FD_SHORT_OPTIONS_TAKING_A_VALUE = frozenset({"C", "E", "S", "d", "e", "j", "o", "t"})

# fd redefines its positionals around these, so tree leaves the command alone.
_FD_OPTIONS_THAT_REDEFINE_POSITIONALS = frozenset(
    {"-X", "-x", "--exec", "--exec-batch", "--search-path"}
)


def _positional_argument_indices(fd_args: Sequence[str]) -> list[int]:
    """Return the indices of fd's pattern/path arguments within fd_args.

    Flags are skipped, along with the value of any flag that takes one, and
    ``--`` ends option parsing so everything after it is positional. Combined
    short flags ("-Hd") and "--flag=value" spellings carry their own value.
    """
    positional_indices: list[int] = []
    index = 0
    end_of_options = False

    while index < len(fd_args):
        argument = fd_args[index]
        index += 1

        if end_of_options:
            positional_indices.append(index - 1)
            continue
        if argument == "--":
            end_of_options = True
            continue

        is_option = argument.startswith("-") and argument != "-"
        if not is_option:
            positional_indices.append(index - 1)
            continue

        option_name = argument.partition("=")[0]
        has_attached_value = "=" in argument
        is_long_option = argument.startswith("--")
        if is_long_option:
            takes_a_value = option_name in _FD_OPTIONS_TAKING_A_VALUE
        else:
            # only a two character short flag ("-t") can take a separate value;
            # anything longer ("-tf") carries it attached
            takes_a_value = (
                len(argument) == 2 and argument[1] in _FD_SHORT_OPTIONS_TAKING_A_VALUE
            )
        if takes_a_value and not has_attached_value:
            index += 1  # skip the flag's value

    return positional_indices


def _insert_match_all_pattern_for_sole_directory(fd_args: Sequence[str]) -> list[str]:
    """Insert fd's match-all pattern when the sole positional is a directory.

    ``fd`` treats its first positional as a pattern, so ``tree ~/.local`` would
    search the current directory for entries *named* ``~/.local``. When exactly
    one positional names an existing directory, insert ``.`` ahead of it so the
    call means ``fd . <directory>`` — flags around it do not matter.

    ``.`` is left alone because it is already fd's match-all pattern for the
    current directory, and a positional that is not a directory (``tree txt``,
    ``tree src .``) is a pattern by fd's rules and stays one.
    """
    fd_args = list(fd_args)

    option_names = [argument.partition("=")[0] for argument in fd_args]
    redefines_positionals = any(
        option_name in _FD_OPTIONS_THAT_REDEFINE_POSITIONALS
        for option_name in option_names
    )
    if redefines_positionals:
        return fd_args

    positional_indices = _positional_argument_indices(fd_args)
    if len(positional_indices) != 1:
        return fd_args

    sole_positional = fd_args[positional_indices[0]]
    is_match_all_pattern = sole_positional == _MATCH_ALL_PATTERN
    is_existing_directory = os.path.isdir(sole_positional)
    if is_match_all_pattern or not is_existing_directory:
        return fd_args

    fd_args.insert(positional_indices[0], _MATCH_ALL_PATTERN)
    return fd_args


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

    try:
        ascii_mode, null_mode, icons, color_option, fd_args = _split_args(argv)
        scheme = scheme_for_color_option(color_option, isatty=sys.stdout.isatty())
    except ValueError as error:
        sys.stderr.write(f"tree: {error}\n")
        return 2

    fd_args = _insert_match_all_pattern_for_sole_directory(fd_args)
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

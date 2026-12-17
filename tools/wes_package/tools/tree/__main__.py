"""tree: list files with fd and render as a tree.

A thin wrapper that runs ``fd`` and pipes its output through ``treeify``.

Its positionals are *paths*, like GNU tree. ``fd``'s "the first positional is a
pattern" quirk is opt-in: passing one of fd's pattern-mode flags (``--regex``,
``-g``/``--glob``, ``-F``/``--fixed-strings``, ``--exact``) hands argument order
back to ``fd`` untouched.

    tree                            # the current directory
    tree ~/.local                   # that directory (`fd . ~/.local` underneath)
    tree -H --exclude .git ~/project
    tree --max-depth 2 src          # src, two levels deep
    tree --regex txt                # entry names matching 'txt' here
    tree --regex txt ~/project      # regex search 'txt' rooted at ~/project
    tree -g '*.py' src              # glob search for python files under src
    tree --ascii .                  # ascii branch characters
    tree --icons                    # prepend Nerd Font icons per filetype
    tree --color never              # disable color explicitly

Every positional must name an existing directory. Something that isn't one is
an error carrying a hint, so the old ``fd`` habit fails loudly instead of
silently searching:

    tree txt
    tree: 'txt' is not a directory; to search entry names use tree --regex txt

Everything except ``--ascii``, ``--icons``, and ``--color`` is passed
straight to ``fd``. ``--null``/-0 is shared: it is forwarded to both ``fd``
(as ``--print0``) and ``treeify``.
``--color always|never|auto`` (default ``auto``: colorize when writing to a
terminal and NO_COLOR is unset) is treeify's, not fd's: entry names are
colored from the wes.syntax palette's ``fs_*`` roles — directories,
symlinks, executables, and special files — while fd runs without color
flags. Any ANSI codes in fd's output are stripped.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from typing import NamedTuple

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

# fd's pattern-mode flags. Present, they mean "the following positional is a
# pattern", i.e. fd's own `[pattern] [path]...` reading applies as-is. Short
# spellings are listed as bare letters so bundled flags ("-Hg") match too.
_FD_PATTERN_MODE_OPTIONS = frozenset(
    {"F", "g", "--exact", "--fixed-strings", "--glob", "--regex"}
)


class _ScannedFdArguments(NamedTuple):
    """What tree needs to know about fd's argument list before touching it."""

    positional_indices: list[int]
    has_pattern_mode_option: bool
    redefines_positionals: bool


def _scan_fd_arguments(fd_args: Sequence[str]) -> _ScannedFdArguments:
    """Classify fd_args into positionals and the flags that change their meaning.

    Flags are skipped, along with the value of any flag that takes one, and
    ``--`` ends option parsing so everything after it is positional. Combined
    short flags ("-Hd") and "--flag=value" spellings carry their own value.
    """
    positional_indices: list[int] = []
    has_pattern_mode_option = False
    redefines_positionals = False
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

        if is_long_option:
            is_pattern_mode_option = option_name in _FD_PATTERN_MODE_OPTIONS
        else:
            # short flags may be bundled ("-Hg"), so every letter stands alone;
            # long spellings are matched whole above to avoid matching substrings
            is_pattern_mode_option = any(
                character in _FD_PATTERN_MODE_OPTIONS for character in argument[1:]
            )
        if is_pattern_mode_option:
            has_pattern_mode_option = True
        if option_name in _FD_OPTIONS_THAT_REDEFINE_POSITIONALS:
            redefines_positionals = True

    return _ScannedFdArguments(
        positional_indices=positional_indices,
        has_pattern_mode_option=has_pattern_mode_option,
        redefines_positionals=redefines_positionals,
    )


def _path_mode_fd_args(fd_args: Sequence[str]) -> list[str]:
    """Turn tree's path positionals into fd's ``[pattern] [path]...`` form.

    Without a pattern-mode flag every positional is a directory, so fd's match-all
    pattern is inserted ahead of the first one: ``tree ~/.local`` runs
    ``fd . ~/.local``, and ``tree ~/a ~/b`` runs ``fd . ~/a ~/b``.

    Raises ValueError when a positional is not an existing directory, with a hint
    for the ``fd`` habit of leaving the pattern bare.
    """
    fd_args = list(fd_args)
    scanned = _scan_fd_arguments(fd_args)

    # fd owns argument order here: a pattern was named explicitly, or the option
    # redefines what the positionals mean (--exec, --search-path)
    if scanned.has_pattern_mode_option or scanned.redefines_positionals:
        return fd_args

    for positional_index in scanned.positional_indices:
        path = fd_args[positional_index]
        is_existing_directory = os.path.isdir(path)
        if not is_existing_directory:
            raise ValueError(
                f"{path!r} is not a directory; "
                f"to search entry names use tree --regex {path}"
            )

    if not scanned.positional_indices:
        return fd_args

    first_positional_index = scanned.positional_indices[0]
    first_positional = fd_args[first_positional_index]
    is_already_a_pattern = first_positional == _MATCH_ALL_PATTERN
    if is_already_a_pattern:
        # `tree .` / `tree . ~/x`: the "." already occupies fd's pattern slot
        return fd_args

    fd_args.insert(first_positional_index, _MATCH_ALL_PATTERN)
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
        fd_args = _path_mode_fd_args(fd_args)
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

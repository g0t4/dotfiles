#!/usr/bin/env python3
"""Clanker grep shim for nested shells and Python subprocesses."""

import os
import sys
from pathlib import Path

GREP_HINT = (
    "Recursive grep blocked. Please use rg instead. Search the current directory first, "
    "including dotfiles: rg --hidden -g '!.git' -n PATTERN ."
)


def recursive_option(command, args):
    takes_value = (
        "ABCDefmd"
        if command == "grep"
        else ("D" if sys.platform == "darwin" else "IwT")
    )
    long_values = (
        {
            "--regexp",
            "--file",
            "--after-context",
            "--before-context",
            "--context",
            "--max-count",
            "--label",
            "--include",
            "--exclude",
            "--exclude-dir",
            "--exclude-from",
            "--binary-files",
            "--devices",
            "--directories",
        }
        if command == "grep"
        else {
            "--ignore",
            "--hide",
            "--format",
            "--sort",
            "--time",
            "--time-style",
            "--quoting-style",
            "--width",
            "--tabsize",
            "--block-size",
            "--indicator-style",
        }
    )
    args = iter(args)
    for arg in args:
        if arg == "--":
            break
        if arg == "--recursive" or (
            command == "grep"
            and arg in ("--dereference-recursive", "--directories=recurse")
        ):
            return True
        if arg in long_values:
            value = next(args, None)
            if arg == "--directories" and value == "recurse":
                return True
        elif arg.startswith("-") and not arg.startswith("--"):
            for index, flag in enumerate(arg[1:], 2):
                if flag == "R" or (flag == "r" and command == "grep"):
                    return True
                if flag in takes_value:
                    value = arg[index:] or next(args, None)
                    if command == "grep" and flag == "d" and value == "recurse":
                        return True
                    break
    return False


if __name__ == "__main__":
    # Invoked through a temporary PATH entry named grep. Remove it before
    # dispatching ordinary grep so the user's executable still runs.
    directory = Path(sys.argv[0]).parent
    if recursive_option("grep", sys.argv[1:]):
        # The caller may discard both stdout and stderr, or pipe into head.
        (directory / "blocked").touch()
        sys.exit(2)
    paths = os.environ["PATH"].split(os.pathsep)
    os.environ["PATH"] = os.pathsep.join(p for p in paths if p != str(directory))
    os.execvp("grep", ["grep", *sys.argv[1:]])

#!/usr/bin/env python3
"""Generate Xonsh declarations from filesystem-related Fish abbreviations."""

from __future__ import annotations

import os
import shlex
from pathlib import Path
from fish_to_xonsh import declaration, parse_abbreviation


REPO_ROOT = Path(os.getenv("WES_DOTFILES"))
SOURCE = REPO_ROOT / "fish/load_last_interactive_only/files-specific.fish"
TARGET = REPO_ROOT / ".config/xonsh/lib/wes_files_abbreviations.py"

VALUE_SUBSTITUTIONS = {
    "$dust_lots_of_lines": "--number-of-lines 500",
}


REMINDER_ABBR_PREFIX = "reminder_abbr "


def generate() -> str:
    declarations = []
    for line in SOURCE.read_text().splitlines():
        # fish's reminder_abbr is a thin `abbr` wrapper; keep the distinction so
        # the generated module can mark those entries as reminders too
        is_reminder = line.startswith(REMINDER_ABBR_PREFIX)
        abbr_line = "abbr " + line[len(REMINDER_ABBR_PREFIX) :] if is_reminder else line
        if not abbr_line.startswith("abbr "):
            continue
        factory = "reminder_abbr" if is_reminder else "abbr"
        declarations.append(
            declaration(
                *parse_abbreviation(abbr_line, VALUE_SUBSTITUTIONS), factory=factory
            )
        )
    uses_reminder_abbr = any(
        entry.lstrip().startswith("reminder_abbr(") for entry in declarations
    )

    header = '''\
"""Generated from fish/load_last_interactive_only/files-specific.fish."""

from __future__ import annotations

import re
import shlex
import shutil

from wes_abbreviations import abbr
from wes_fish_bridge import fish_function_capture_stdout
from wes_fish_bridge import abbr_from_fish_function


def _dot_count(token):
    dots = token.removeprefix("cd")
    return "../" * (len(dots) - 1)


def _expand_dots_command(context, _match):
    return "cd " + _dot_count(context.token)


def _expand_dots_only(context, _match):
    return _dot_count(context.token)


def _expand_zsh_equals(context, _match):
    return shutil.which(context.token.removeprefix("="))


def register_files_abbreviations():
'''
    if uses_reminder_abbr:
        header = header.replace(
            "from wes_abbreviations import abbr\n",
            "from wes_abbreviations import abbr\nfrom wes_abbreviations import reminder_abbr\n",
        )
    return header + "\n".join(declarations) + "\n"


if __name__ == "__main__":
    TARGET.write_text(generate())

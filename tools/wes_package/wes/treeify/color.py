"""Palette-driven ANSI coloring for filesystem entries.

Colors come from the ``fs_*`` roles in wes.syntax's palette.yaml (loaded via
``load_palette``), so treeify's output matches the rest of Wes's palette
instead of borrowing fd's baked-in codes. Regular files are left in the
terminal's default text color; only directories, symlinks, executables, and
special files (sockets, fifos, devices) are colored.

Entry types are detected with ``lstat`` only when a scheme is active (an
uncolored run does zero extra syscalls). Entries that cannot be statable —
for example when input paths are rooted somewhere other than this process's
cwd — fall back to the tree's structure: children imply a directory.
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from wes.syntax import FS_PALETTE_ROLES, load_palette

__all__ = [
    "BOLD_FS_ROLES",
    "ColorScheme",
    "RESET",
    "fs_entry_role",
    "scheme_for_color_option",
    "sgr_color",
]

RESET = "\x1b[0m"

# fd/ls convention: directories and executables render bold.
BOLD_FS_ROLES = frozenset({"fs_directory", "fs_executable"})


def sgr_color(color: str, *, bold: bool = False) -> str:
    """Return the truecolor SGR sequence for a six-digit hex color."""
    red, green, blue = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    style = "1;" if bold else ""
    return f"\x1b[{style}38;2;{red};{green};{blue}m"


@dataclass(frozen=True)
class ColorScheme:
    """fs_* palette colors keyed by role; a missing role colors nothing."""

    colors: dict[str, str | None]

    @classmethod
    def from_palette(cls, palette: str | Path | None = None, *, theme: str | None = None) -> ColorScheme:
        """Resolve the fs_* roles from a palette (default: palette.yaml)."""
        colors = load_palette(palette, theme=theme)
        return cls(colors={role: colors.get(role) for role in FS_PALETTE_ROLES})

    def sgr(self, role: str) -> str | None:
        """Return the SGR sequence for a role, or None if it has no color."""
        color = self.colors.get(role)
        if color is None:
            return None
        return sgr_color(color, bold=role in BOLD_FS_ROLES)


def fs_entry_role(name: str, path: str, *, has_children: bool) -> str | None:
    """Classify an entry into an fs_* palette role (None = leave uncolored).

    ``name`` is the rendered path component; ``.`` and ``/`` are known
    directories. ``path`` is statable from this process's cwd; when lstat
    fails (input rooted elsewhere, permissions) the tree's structure is the
    fallback: children imply a directory.
    """
    if name in (".", "/"):
        return "fs_directory"
    try:
        mode = os.lstat(path).st_mode
    except OSError:
        return "fs_directory" if has_children else None
    if stat.S_ISLNK(mode):
        return "fs_symlink"
    if stat.S_ISDIR(mode):
        return "fs_directory"
    if stat.S_ISSOCK(mode) or stat.S_ISFIFO(mode) or stat.S_ISBLK(mode) or stat.S_ISCHR(mode):
        return "fs_special"
    if mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH):
        return "fs_executable"
    return None


def scheme_for_color_option(
    option: str,
    *,
    isatty: bool,
    palette: str | Path | None = None,
    theme: str | None = None,
) -> ColorScheme | None:
    """Resolve a --color value into a scheme (None = render without color).

    ``auto`` colors only when stdout is a terminal and NO_COLOR is unset;
    ``always`` colors unconditionally; ``never`` never does. Raises
    ValueError for an unknown option value.
    """
    if option == "never":
        return None
    if option == "auto":
        if not isatty or os.environ.get("NO_COLOR"):
            return None
    elif option != "always":
        raise ValueError(f"unknown color option: {option!r}")
    return ColorScheme.from_palette(palette, theme=theme)

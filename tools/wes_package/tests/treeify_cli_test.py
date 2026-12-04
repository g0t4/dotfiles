"""Tests for the treeify CLI command."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from wes.treeify.icons import FILE_ICON, FILE_ICONS, FOLDER_ICON


WES_PACKAGE_DIR = Path(__file__).parents[1]


def run_treeify(
    *args: str, input: str | None = None
) -> subprocess.CompletedProcess[str]:
    """Run the treeify CLI."""
    return subprocess.run(
        [sys.executable, "-m", "tools.treeify", *args],
        cwd=WES_PACKAGE_DIR,
        input=input,
        capture_output=True,
        text=True,
    )


def test_simple_input_pretty() -> None:
    result = run_treeify(input="./a.txt\n./b.txt\n./subdir/c.txt\n")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        ".\n"
        "├── a.txt\n"
        "├── b.txt\n"
        "└── subdir\n"
        "    └── c.txt\n"
    )


def test_simple_input_ascii() -> None:
    result = run_treeify("--ascii", input="./a.txt\n./b.txt\n./subdir/c.txt\n")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        ".\n"
        "|-- a.txt\n"
        "|-- b.txt\n"
        "\\-- subdir\n"
        "    \\-- c.txt\n"
    )


def test_null_separated_input() -> None:
    result = run_treeify(
        "--null",
        input="./a.txt\x00./b.txt\x00./subdir/c.txt\x00",
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        ".\n"
        "├── a.txt\n"
        "├── b.txt\n"
        "└── subdir\n"
        "    └── c.txt\n"
    )


def test_absolute_paths() -> None:
    result = run_treeify(input="/tmp/foo/a.txt\n/tmp/foo/b.txt\n")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        "/\n"
        "└── tmp\n"
        "    └── foo\n"
        "        ├── a.txt\n"
        "        └── b.txt\n"
    )


def test_empty_input() -> None:
    result = run_treeify(input="")
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""


def test_duplicate_paths_merge() -> None:
    result = run_treeify(input="./a.txt\n./a.txt\n./b.txt\n")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        ".\n"
        "├── a.txt\n"
        "└── b.txt\n"
    )


def test_icons_flag() -> None:
    result = run_treeify("--icons", input="./a.py\n./b.txt\n./sub/c.py\n")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        f"{FOLDER_ICON} .\n"
        f"├── {FILE_ICONS['py']} a.py\n"
        f"├── {FILE_ICONS['txt']} b.txt\n"
        f"└── {FOLDER_ICON} sub\n"
        f"    └── {FILE_ICONS['py']} c.py\n"
    )


def test_icons_flag_unknown_extension() -> None:
    result = run_treeify("--icons", input="./a.unknown\n")
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"{FOLDER_ICON} .\n└── {FILE_ICON} a.unknown\n"

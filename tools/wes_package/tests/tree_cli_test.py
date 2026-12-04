"""Tests for the tree CLI command."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


WES_PACKAGE_DIR = Path(__file__).parents[1]


def run_tree(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the tree CLI from a given working directory."""
    return subprocess.run(
        [sys.executable, "-m", "tools.tree", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
    )


def test_tree_regex(tmp_path: Path) -> None:
    """tree <pattern> does a regex search like fd."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "b.txt").write_text("")
    (tmp_path / "subdir").mkdir()
    (tmp_path / "subdir" / "c.txt").write_text("")
    (tmp_path / "subdir" / "d.py").write_text("")

    result = run_tree(tmp_path, "txt")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        "a.txt\n"
        "b.txt\n"
        "subdir\n"
        "└── c.txt\n"
    )


def test_tree_regex_with_path(tmp_path: Path) -> None:
    """tree <pattern> <path> searches a specific directory."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "b.txt").write_text("")

    result = run_tree(WES_PACKAGE_DIR, "txt", str(tmp_path))
    assert result.returncode == 0, result.stderr
    # fd emits the absolute path form, so the tree is rooted at the search path.
    assert "a.txt" in result.stdout
    assert "b.txt" in result.stdout


def test_tree_glob(tmp_path: Path) -> None:
    """tree -g <pattern> does a glob search like fd."""
    (tmp_path / "a.py").write_text("")
    (tmp_path / "b.txt").write_text("")
    (tmp_path / "subdir").mkdir()
    (tmp_path / "subdir" / "c.py").write_text("")

    result = run_tree(tmp_path, "-g", "*.py")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        "a.py\n"
        "subdir\n"
        "└── c.py\n"
    )


def test_tree_match_all(tmp_path: Path) -> None:
    """tree . matches every entry."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "subdir").mkdir()
    (tmp_path / "subdir" / "c.txt").write_text("")

    result = run_tree(tmp_path, ".")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        "a.txt\n"
        "subdir\n"
        "└── c.txt\n"
    )


def test_tree_ascii(tmp_path: Path) -> None:
    """tree --ascii uses ASCII branch characters."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "subdir").mkdir()
    (tmp_path / "subdir" / "c.txt").write_text("")

    result = run_tree(tmp_path, "--ascii", ".")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        "a.txt\n"
        "subdir\n"
        "\\-- c.txt\n"
    )


def test_tree_no_matches(tmp_path: Path) -> None:
    """tree with a pattern that matches nothing produces empty output."""
    (tmp_path / "a.txt").write_text("")

    result = run_tree(tmp_path, "nomatch_zzz")
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""


def test_tree_hidden(tmp_path: Path) -> None:
    """tree -H includes hidden files."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / ".hidden.txt").write_text("")

    result = run_tree(tmp_path, "-H", ".")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        ".hidden.txt\n"
        "a.txt\n"
    )


def test_tree_null(tmp_path: Path) -> None:
    """tree -0 forwards --print0 to fd and --null to treeify."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "b.txt").write_text("")

    result = run_tree(tmp_path, "-0", ".")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        ".\n"
        "├── a.txt\n"
        "└── b.txt\n"
    )


def test_tree_pass_through(tmp_path: Path) -> None:
    """Other fd options are forwarded straight to fd."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "skip.txt").write_text("")

    result = run_tree(tmp_path, ".", "--exclude", "node_modules")
    assert result.returncode == 0, result.stderr
    assert result.stdout == "a.txt\n"


def test_tree_fd_error(tmp_path: Path) -> None:
    """An fd error is reported with its return code."""
    result = run_tree(WES_PACKAGE_DIR, "bad", str(tmp_path), "--this-is-not-an-fd-flag")
    assert result.returncode != 0
    assert result.stderr

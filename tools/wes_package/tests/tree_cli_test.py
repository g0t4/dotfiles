"""Tests for the tree CLI command."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


WES_PACKAGE_DIR = Path(__file__).parents[1]


def run_tree(*args: str) -> subprocess.CompletedProcess[str]:
    """Run the tree CLI."""
    return subprocess.run(
        [sys.executable, "-m", "tools.tree", *args],
        cwd=WES_PACKAGE_DIR,
        capture_output=True,
        text=True,
    )


def test_tree_pretty(tmp_path) -> None:
    """Test the tree command with a temp directory (pretty mode)."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "b.txt").write_text("")
    (tmp_path / "subdir").mkdir()
    (tmp_path / "subdir" / "c.txt").write_text("")

    result = run_tree(str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        f"{tmp_path}\n"
        "├── a.txt\n"
        "├── b.txt\n"
        "└── subdir\n"
        "    └── c.txt\n"
    )


def test_tree_ascii(tmp_path) -> None:
    """Test the tree command with ASCII mode."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "b.txt").write_text("")
    (tmp_path / "subdir").mkdir()
    (tmp_path / "subdir" / "c.txt").write_text("")

    result = run_tree("--ascii", str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        f"{tmp_path}\n"
        "|-- a.txt\n"
        "|-- b.txt\n"
        "\\-- subdir\n"
        "    \\-- c.txt\n"
    )


def test_tree_current_dir(tmp_path, monkeypatch) -> None:
    """Test the tree command with the current directory (default path)."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "b.txt").write_text("")

    # Run in the tmp_path to test default '.'
    result = subprocess.run(
        [sys.executable, "-m", "tools.tree"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        ".\n"
        "├── a.txt\n"
        "└── b.txt\n"
    )


def test_tree_depth_limit(tmp_path) -> None:
    """Test the tree command with a depth limit."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "subdir").mkdir()
    (tmp_path / "subdir" / "c.txt").write_text("")

    result = run_tree("--depth", "1", str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        f"{tmp_path}\n"
        "├── a.txt\n"
        "└── subdir\n"
    )


def test_tree_empty_dir(tmp_path) -> None:
    """Test the tree command with an empty directory."""
    result = run_tree(str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"{tmp_path}\n"

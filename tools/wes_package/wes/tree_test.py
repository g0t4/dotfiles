"""Tests for the wes.tree library."""

from __future__ import annotations

from pathlib import Path

from wes.tree import (
    _fd_paths,
    _normalize_path,
    _strip_prefix,
    build_directory_tree,
    render_directory,
)
from wes.treeify import Node


class TestNormalizePath:
    def test_dot(self) -> None:
        assert _normalize_path(".") == "."

    def test_dot_slash(self) -> None:
        assert _normalize_path("./") == "."

    def test_trailing_slash(self) -> None:
        assert _normalize_path("/tmp/foo/") == "/tmp/foo"

    def test_root(self) -> None:
        assert _normalize_path("/") == "/"

    def test_relative(self) -> None:
        assert _normalize_path("foo") == "foo"

    def test_expand_user(self) -> None:
        import os

        expected = os.path.expanduser("~")
        assert _normalize_path("~/foo") == os.path.join(expected, "foo")


class TestStripPrefix:
    def test_dot_prefix(self) -> None:
        assert _strip_prefix("./a.txt", ".") == "a.txt"
        assert _strip_prefix("./subdir/c.txt", ".") == "subdir/c.txt"

    def test_absolute_prefix(self) -> None:
        assert _strip_prefix("/tmp/foo/a.txt", "/tmp/foo") == "a.txt"
        assert _strip_prefix("/tmp/foo/subdir/c.txt", "/tmp/foo") == "subdir/c.txt"

    def test_relative_prefix(self) -> None:
        assert _strip_prefix("foo/a.txt", "foo") == "a.txt"

    def test_no_prefix_match(self) -> None:
        assert _strip_prefix("other/a.txt", "foo") == "other/a.txt"

    def test_same_path(self) -> None:
        assert _strip_prefix("/tmp/foo", "/tmp/foo") == ""


class TestBuildDirectoryTree:
    def test_build_tree(self, tmp_path: Path) -> None:
        """Build a tree from a directory with files."""
        (tmp_path / "a.txt").write_text("")
        (tmp_path / "b.txt").write_text("")
        (tmp_path / "subdir").mkdir()
        (tmp_path / "subdir" / "c.txt").write_text("")

        root = build_directory_tree(str(tmp_path))
        assert root.name == str(tmp_path)
        assert [child.name for child in root.children] == ["a.txt", "b.txt", "subdir"]
        subdir = root.children[2]
        assert [child.name for child in subdir.children] == ["c.txt"]

    def test_build_tree_depth_limit(self, tmp_path: Path) -> None:
        """Build a tree with a depth limit."""
        (tmp_path / "a.txt").write_text("")
        (tmp_path / "subdir").mkdir()
        (tmp_path / "subdir" / "c.txt").write_text("")

        root = build_directory_tree(str(tmp_path), max_depth=1)
        assert root.name == str(tmp_path)
        assert [child.name for child in root.children] == ["a.txt", "subdir"]
        subdir = root.children[1]
        assert subdir.children == []

    def test_build_tree_empty_dir(self, tmp_path: Path) -> None:
        """Build a tree from an empty directory."""
        root = build_directory_tree(str(tmp_path))
        assert root.name == str(tmp_path)
        assert root.children == []


class TestRenderDirectory:
    def test_render_directory(self, tmp_path: Path) -> None:
        """Render a directory as a tree."""
        (tmp_path / "a.txt").write_text("")
        (tmp_path / "b.txt").write_text("")

        output = render_directory(str(tmp_path))
        assert output == (
            f"{tmp_path}\n"
            "├── a.txt\n"
            "└── b.txt"
        )

    def test_render_directory_ascii(self, tmp_path: Path) -> None:
        """Render a directory as a tree in ASCII mode."""
        (tmp_path / "a.txt").write_text("")
        (tmp_path / "b.txt").write_text("")

        output = render_directory(str(tmp_path), ascii_mode=True)
        assert output == (
            f"{tmp_path}\n"
            "|-- a.txt\n"
            "\\-- b.txt"
        )


class TestFdPaths:
    def test_pattern(self, tmp_path: Path) -> None:
        """Test _fd_paths with a search pattern."""
        (tmp_path / "a.txt").write_text("")
        (tmp_path / "b.txt").write_text("")
        (tmp_path / "notes.txt").write_text("")

        result = _fd_paths(str(tmp_path), pattern="notes")
        assert result == [str(tmp_path / "notes.txt")]

    def test_extra_args(self, tmp_path: Path) -> None:
        """Test _fd_paths with extra fd args."""
        (tmp_path / "a.txt").write_text("")
        (tmp_path / "b.txt").write_text("")
        (tmp_path / "node_modules").mkdir()
        (tmp_path / "node_modules" / "skip.txt").write_text("")

        result = _fd_paths(str(tmp_path), extra_args=["--exclude", "node_modules"])
        assert result == [str(tmp_path / "a.txt"), str(tmp_path / "b.txt")]

    def test_null_separated(self, tmp_path: Path) -> None:
        """Test _fd_paths with NUL-separated output."""
        (tmp_path / "a.txt").write_text("")
        (tmp_path / "b.txt").write_text("")

        result = _fd_paths(str(tmp_path), null_separated=True)
        assert result == [str(tmp_path / "a.txt"), str(tmp_path / "b.txt")]

    def test_ansi_stripped(self, tmp_path: Path) -> None:
        """Test that ANSI escape codes are stripped from fd output."""
        (tmp_path / "a.txt").write_text("")

        # We can't easily force fd to output color codes, but we can verify
        # the regex matches ANSI escape sequences
        from wes.tree import ANSI_ESCAPE_PATTERN

        assert ANSI_ESCAPE_PATTERN.sub("", "\x1b[1;34mfoo\x1b[0m") == "foo"
        assert ANSI_ESCAPE_PATTERN.sub("", "\x1b[0mfoo") == "foo"

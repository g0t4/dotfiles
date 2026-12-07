"""Tests for the wes.treeify.color module."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from wes.syntax import FS_PALETTE_ROLES, load_palette
from wes.treeify.color import (
    BOLD_FS_ROLES,
    ColorScheme,
    fs_entry_role,
    scheme_for_color_option,
    sgr_color,
)


class TestSgrColor:
    def test_plain_truecolor(self) -> None:
        assert sgr_color("#82b0df") == "\x1b[38;2;130;176;223m"

    def test_bold_truecolor(self) -> None:
        assert sgr_color("#acd095", bold=True) == "\x1b[1;38;2;172;208;149m"


class TestColorScheme:
    def test_from_palette_has_all_fs_roles(self) -> None:
        """The default palette defines every fs_* role."""
        scheme = ColorScheme.from_palette()
        assert set(scheme.colors) == set(FS_PALETTE_ROLES)
        assert all(color is not None for color in scheme.colors.values())

    def test_bold_convention(self) -> None:
        """Directories and executables render bold; symlinks and specials do not."""
        scheme = ColorScheme.from_palette()
        for role in FS_PALETTE_ROLES:
            sgr = scheme.sgr(role)
            assert sgr is not None
            assert sgr.startswith("\x1b[1;") is (role in BOLD_FS_ROLES)

    def test_missing_role_colors_nothing(self) -> None:
        scheme = ColorScheme(colors={"fs_directory": None})
        assert scheme.sgr("fs_directory") is None
        assert scheme.sgr("fs_symlink") is None

    def test_roles_match_palette_file(self) -> None:
        """FS_PALETTE_ROLES names the roles actually present in palette.yaml."""
        colors = load_palette()
        for role in FS_PALETTE_ROLES:
            assert role in colors


class TestFsEntryRole:
    def test_dot_and_root_are_directories(self) -> None:
        assert fs_entry_role(".", ".", has_children=True) == "fs_directory"
        assert fs_entry_role("/", "/", has_children=False) == "fs_directory"

    def test_directory(self, tmp_path: Path) -> None:
        (tmp_path / "sub").mkdir()
        assert fs_entry_role("sub", str(tmp_path / "sub"), has_children=False) == "fs_directory"

    def test_regular_file(self, tmp_path: Path) -> None:
        (tmp_path / "plain.txt").write_text("")
        assert fs_entry_role("plain.txt", str(tmp_path / "plain.txt"), has_children=False) is None

    def test_executable(self, tmp_path: Path) -> None:
        script = tmp_path / "run.sh"
        script.write_text("")
        script.chmod(0o755)
        assert fs_entry_role("run.sh", str(script), has_children=False) == "fs_executable"

    def test_symlink_to_directory(self, tmp_path: Path) -> None:
        (tmp_path / "sub").mkdir()
        link = tmp_path / "link"
        link.symlink_to("sub")
        assert fs_entry_role("link", str(link), has_children=True) == "fs_symlink"

    def test_broken_symlink(self, tmp_path: Path) -> None:
        link = tmp_path / "broken"
        link.symlink_to("nowhere")
        assert fs_entry_role("broken", str(link), has_children=False) == "fs_symlink"

    def test_fifo(self, tmp_path: Path) -> None:
        fifo = tmp_path / "pipe"
        os.mkfifo(fifo)
        assert fs_entry_role("pipe", str(fifo), has_children=False) == "fs_special"

    def test_unstatable_falls_back_to_structure(self) -> None:
        assert fs_entry_role("sub", "zz_missing_zz/sub", has_children=True) == "fs_directory"
        assert fs_entry_role("c.txt", "zz_missing_zz/sub/c.txt", has_children=False) is None


class TestSchemeForColorOption:
    def test_never(self) -> None:
        assert scheme_for_color_option("never", isatty=True) is None

    def test_always_ignores_tty(self) -> None:
        assert scheme_for_color_option("always", isatty=False) is not None

    def test_auto_needs_tty(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("NO_COLOR", raising=False)
        assert scheme_for_color_option("auto", isatty=False) is None
        assert scheme_for_color_option("auto", isatty=True) is not None

    def test_auto_respects_no_color(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("NO_COLOR", "1")
        assert scheme_for_color_option("auto", isatty=True) is None
        assert scheme_for_color_option("always", isatty=True) is not None

    def test_unknown_option(self) -> None:
        with pytest.raises(ValueError):
            scheme_for_color_option("sometimes", isatty=True)

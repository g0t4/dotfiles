"""Tests for the wes.treeify.tree module."""

from __future__ import annotations

from pathlib import Path

import pytest

from wes.treeify.color import ColorScheme, sgr_color
from wes.treeify.icons import FILE_ICON, FILE_ICONS, FOLDER_ICON
from wes.treeify.tree import (
    Node,
    _icon_for_filename,
    build_tree,
    render_tree,
    render_trees,
    treeify_paths,
)


def _names(node: Node) -> list[str]:
    """Return the names of a node's children."""
    return [child.name for child in node.children]


class TestBuildTree:
    def test_single_relative_path(self) -> None:
        roots = build_tree(["subdir/c.txt"])
        assert len(roots) == 1
        assert roots[0].name == "subdir"
        assert _names(roots[0]) == ["c.txt"]

    def test_curdir_prefix(self) -> None:
        roots = build_tree(["./a.txt", "./b.txt", "./subdir/c.txt"])
        assert len(roots) == 1
        assert roots[0].name == "."
        assert _names(roots[0]) == ["a.txt", "b.txt", "subdir"]
        subdir = roots[0].children[2]
        assert _names(subdir) == ["c.txt"]

    def test_absolute_paths(self) -> None:
        roots = build_tree(["/tmp/foo/a.txt", "/tmp/foo/b.txt"])
        assert len(roots) == 1
        assert roots[0].name == "/"
        tmp = roots[0].children[0]
        assert tmp.name == "tmp"
        foo = tmp.children[0]
        assert foo.name == "foo"
        assert _names(foo) == ["a.txt", "b.txt"]

    def test_multiple_roots(self) -> None:
        roots = build_tree(["a.txt", "b.txt", "c/d.txt"])
        assert len(roots) == 3
        assert roots[0].name == "a.txt"
        assert roots[1].name == "b.txt"
        assert roots[2].name == "c"
        assert _names(roots[2]) == ["d.txt"]

    def test_duplicate_paths_merge(self) -> None:
        roots = build_tree(["./a.txt", "./a.txt", "./subdir/c.txt"])
        assert len(roots) == 1
        assert roots[0].name == "."
        assert _names(roots[0]) == ["a.txt", "subdir"]

    def test_empty_lines_ignored(self) -> None:
        roots = build_tree(["./a.txt", "", "./b.txt"])
        assert len(roots) == 1
        assert _names(roots[0]) == ["a.txt", "b.txt"]

    def test_empty_input(self) -> None:
        roots = build_tree([])
        assert roots == []

    def test_deep_nesting(self) -> None:
        roots = build_tree(["./deep/deeper/deepest/leaf.txt"])
        assert roots[0].name == "."
        deep = roots[0].children[0]
        assert deep.name == "deep"
        deeper = deep.children[0]
        assert deeper.name == "deeper"
        deepest = deeper.children[0]
        assert deepest.name == "deepest"
        assert _names(deepest) == ["leaf.txt"]

    def test_path_with_spaces(self) -> None:
        roots = build_tree(["./my dir/my file.txt"])
        assert roots[0].name == "."
        my_dir = roots[0].children[0]
        assert my_dir.name == "my dir"
        assert _names(my_dir) == ["my file.txt"]

    def test_trailing_slash(self) -> None:
        roots = build_tree(["./subdir/", "./subdir/c.txt"])
        assert roots[0].name == "."
        subdir = roots[0].children[0]
        assert subdir.name == "subdir"
        assert _names(subdir) == ["c.txt"]

    def test_root_label_only(self) -> None:
        roots = build_tree(["."])
        assert len(roots) == 1
        assert roots[0].name == "."
        assert roots[0].children == []


class TestRenderTree:
    def test_render_simple_tree_pretty(self) -> None:
        roots = build_tree(["./a.txt", "./b.txt", "./subdir/c.txt"])
        output = render_trees(roots)
        assert output == (
            ".\n"
            "├── a.txt\n"
            "├── b.txt\n"
            "└── subdir\n"
            "    └── c.txt"
        )

    def test_render_simple_tree_ascii(self) -> None:
        roots = build_tree(["./a.txt", "./b.txt", "./subdir/c.txt"])
        output = render_trees(roots, ascii_mode=True)
        assert output == (
            ".\n"
            "|-- a.txt\n"
            "|-- b.txt\n"
            "\\-- subdir\n"
            "    \\-- c.txt"
        )

    def test_render_deep_nesting(self) -> None:
        roots = build_tree(["./deep/deeper/deepest/leaf.txt"])
        output = render_tree(roots[0])
        assert output == (
            ".\n"
            "└── deep\n"
            "    └── deeper\n"
            "        └── deepest\n"
            "            └── leaf.txt"
        )

    def test_render_deep_nesting_ascii(self) -> None:
        roots = build_tree(["./deep/deeper/deepest/leaf.txt"])
        output = render_tree(roots[0], ascii_mode=True)
        assert output == (
            ".\n"
            "\\-- deep\n"
            "    \\-- deeper\n"
            "        \\-- deepest\n"
            "            \\-- leaf.txt"
        )

    def test_render_with_siblings_at_multiple_levels(self) -> None:
        roots = build_tree(
            [
                "./a.txt",
                "./b.txt",
                "./deep/deeper/deepest/leaf.txt",
                "./subdir/c.txt",
                "./subdir/d.txt",
            ]
        )
        output = render_tree(roots[0])
        assert output == (
            ".\n"
            "├── a.txt\n"
            "├── b.txt\n"
            "├── deep\n"
            "│   └── deeper\n"
            "│       └── deepest\n"
            "│           └── leaf.txt\n"
            "└── subdir\n"
            "    ├── c.txt\n"
            "    └── d.txt"
        )

    def test_render_multiple_roots(self) -> None:
        roots = build_tree(["a.txt", "b.txt", "c/d.txt"])
        output = render_trees(roots)
        assert output == (
            "a.txt\n"
            "b.txt\n"
            "c\n"
            "└── d.txt"
        )

    def test_render_empty(self) -> None:
        output = render_trees([])
        assert output == ""


class TestTreeifyPaths:
    def test_treeify_paths_convenience(self) -> None:
        output = treeify_paths(["./a.txt", "./b.txt"])
        assert output == (
            ".\n"
            "├── a.txt\n"
            "└── b.txt"
        )

    def test_treeify_paths_ascii(self) -> None:
        output = treeify_paths(["./a.txt", "./b.txt"], ascii_mode=True)
        assert output == (
            ".\n"
            "|-- a.txt\n"
            "\\-- b.txt"
        )


class TestIcons:
    def test_icons_files_and_dirs(self) -> None:
        output = treeify_paths(["./a.py", "./b.txt", "./sub/c.py"], icons=True)
        assert output == (
            f"{FOLDER_ICON} .\n"
            f"├── {FILE_ICONS['py']} a.py\n"
            f"├── {FILE_ICONS['txt']} b.txt\n"
            f"└── {FOLDER_ICON} sub\n"
            f"    └── {FILE_ICONS['py']} c.py"
        )

    def test_no_icons_by_default(self) -> None:
        output = treeify_paths(["./a.py", "./sub/c.py"])
        assert output == (
            ".\n"
            "├── a.py\n"
            "└── sub\n"
            "    └── c.py"
        )

    def test_empty_directory_trailing_slash(self) -> None:
        output = treeify_paths(["emptydir/"], icons=True)
        assert output == f"{FOLDER_ICON} emptydir"

    def test_unknown_extension_uses_file_icon(self) -> None:
        output = treeify_paths(["./a.unknown"], icons=True)
        assert output == f"{FOLDER_ICON} .\n└── {FILE_ICON} a.unknown"

    def test_icon_for_filename(self) -> None:
        assert _icon_for_filename("x.py") == FILE_ICONS["py"]
        assert _icon_for_filename("x.md") == FILE_ICONS["md"]
        assert _icon_for_filename("x.zzz") == FILE_ICON
        assert _icon_for_filename("x.py\x1b[0m") == FILE_ICONS["py"]


def test_path_whitespace_is_preserved() -> None:
    output = treeify_paths([" leading.txt", "trailing.txt "])
    assert output == " leading.txt\ntrailing.txt "


# Verbatim capture of ``fd --color always`` (fd 10.5.2) run in a directory
# with files, subdirectories, and a symlink. fd colors a directory in two
# different ways, so the same directory arrives in two raw forms:
#
#   dir entry line:  \x1b[1;34mcloud-init\x1b[0m\x1b[1;34m/\x1b[0m
#       (name colored, reset, then '/' colored separately)
#   file prefix line:  \x1b[1;34mcloud-init/\x1b[0mwsl-dotfiles.yaml
#       (whole directory prefix colored as one unit)
#
# treeify must merge those into a single node.
FD_COLOR_ALWAYS_LINES = [
    "\x1b[1;32mbrews.fish\x1b[0m",
    "\x1b[1;32mcargo.installs.fish\x1b[0m",
    "\x1b[1;34mcloud-init\x1b[0m\x1b[1;34m/\x1b[0m",
    "\x1b[1;34mcloud-init/\x1b[0mwsl-dotfiles.yaml",
    "\x1b[1;34mdebian\x1b[0m\x1b[1;34m/\x1b[0m",
    "\x1b[1;34mdebian/\x1b[0mlinux.fish",
    "go.installs.fish",
    "\x1b[1;34mmacos\x1b[0m\x1b[1;34m/\x1b[0m",
    "\x1b[1;34mmacos/\x1b[0m\x1b[1;32mluarocks.fish\x1b[0m",
    "\x1b[1;34mmacos/\x1b[0m\x1b[1;32mopen-with.fish\x1b[0m",
    "\x1b[1;34mmacos/\x1b[0mopen-with.md",
    "\x1b[1;32mnpms.installs.xsh\x1b[0m",
    "\x1b[1;32msymlinks.py\x1b[0m",
    "symlinks_test.py",
    "\x1b[1;32mupdate_dotfiles_et_al.py\x1b[0m",
    "\x1b[1;32muv_tools.pipx.installs.xsh\x1b[0m",
]

# Input ANSI colors are stripped (treeify owns coloring via ColorScheme),
# so the rendered tree is plain and each directory appears exactly once,
# merged across fd's two color forms.
FD_COLOR_ALWAYS_PLAIN = (
    "brews.fish\n"
    "cargo.installs.fish\n"
    "cloud-init\n"
    "└── wsl-dotfiles.yaml\n"
    "debian\n"
    "└── linux.fish\n"
    "go.installs.fish\n"
    "macos\n"
    "├── luarocks.fish\n"
    "├── open-with.fish\n"
    "└── open-with.md\n"
    "npms.installs.xsh\n"
    "symlinks.py\n"
    "symlinks_test.py\n"
    "update_dotfiles_et_al.py\n"
    "uv_tools.pipx.installs.xsh"
)


class TestColoredFdOutput:
    """Regression tests: ``fd --color always`` input renders one node per path."""

    def test_captured_fd_output_strips_colors_and_merges(self) -> None:
        assert treeify_paths(FD_COLOR_ALWAYS_LINES) == FD_COLOR_ALWAYS_PLAIN

    def test_colored_dir_entry_merges_with_file_prefix(self) -> None:
        """A dir entry and the same dir as a file prefix become one node."""
        lines = [
            "\x1b[1;34msub\x1b[0m\x1b[1;34m/\x1b[0m",
            "\x1b[1;34msub/\x1b[0mc.txt",
        ]
        roots = build_tree(lines)
        assert len(roots) == 1
        assert roots[0].name == "sub"
        assert [child.name for child in roots[0].children] == ["c.txt"]

    def test_colored_trailing_slash_marks_directory(self) -> None:
        """A '/' followed by color resets still marks the component a directory."""
        roots = build_tree(["\x1b[1;34memptydir\x1b[0m\x1b[1;34m/\x1b[0m"])
        assert len(roots) == 1
        assert roots[0].is_dir

    def test_scheme_colors_directory_names(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """With a scheme, dir names are colored from the fs_* palette roles."""
        (tmp_path / "sub").mkdir()
        (tmp_path / "sub" / "c.txt").write_text("")
        monkeypatch.chdir(tmp_path)
        scheme = ColorScheme.from_palette()
        directory_sgr = sgr_color(scheme.colors["fs_directory"], bold=True)
        output = treeify_paths(["sub/", "sub/c.txt"], scheme=scheme)
        assert output == f"{directory_sgr}sub\x1b[0m\n└── c.txt"

    def test_icons_with_colored_input(self) -> None:
        output = treeify_paths(
            ["\x1b[1;34msub\x1b[0m\x1b[1;34m/\x1b[0m", "\x1b[1;34msub/\x1b[0mx.py"],
            icons=True,
        )
        assert output == (
            f"{FOLDER_ICON} sub\n"
            f"└── {FILE_ICONS['py']} x.py"
        )

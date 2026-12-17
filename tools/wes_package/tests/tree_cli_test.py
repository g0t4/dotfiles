"""Tests for the tree CLI command."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from wes.treeify.icons import FILE_ICONS, FOLDER_ICON
from wes.treeify.tree import _strip_ansi
from tools.tree.__main__ import (
    _add_fd_options,
    _expand_sole_directory_argument,
    _split_args,
)


WES_PACKAGE_DIR = Path(__file__).parents[1]


def test_tree_flags_after_double_dash_are_forwarded() -> None:
    assert _split_args(["--", "--icons", "--ascii", "-0"]) == (
        False,
        False,
        False,
        "auto",
        ["--", "--icons", "--ascii", "-0"],
    )


def test_color_option_after_double_dash_is_forwarded_to_fd() -> None:
    _, _, _, color_option, fd_args = _split_args(["--", "--color", "never"])
    assert color_option == "auto"
    assert fd_args == ["--", "--color", "never"]


def test_color_option_is_intercepted_for_treeify() -> None:
    assert _split_args(["--color", "never", "."]) == (
        False,
        False,
        False,
        "never",
        ["."],
    )
    assert _split_args(["--color=never"])[3] == "never"
    assert _split_args(["-c", "always"])[3] == "always"
    assert _split_args(["."])[3] == "auto"


def test_generated_fd_options_go_before_double_dash() -> None:
    fd_args = ["pattern", "--", "--icons"]
    _add_fd_options(fd_args, "--print0")
    assert fd_args == ["pattern", "--print0", "--", "--icons"]


def test_sole_directory_argument_is_rewritten_to_fd_match_all() -> None:
    """A lone existing directory means `fd . <directory>`."""
    tools_directory = str(WES_PACKAGE_DIR / "tools")
    assert _expand_sole_directory_argument([tools_directory]) == [".", tools_directory]


def test_multiple_arguments_are_left_to_fd() -> None:
    """Only the single-argument form is rewritten."""
    tools_directory = str(WES_PACKAGE_DIR / "tools")
    assert _expand_sole_directory_argument([tools_directory, "."]) == [
        tools_directory,
        ".",
    ]
    assert _expand_sole_directory_argument(["-H", tools_directory]) == ["-H", tools_directory]
    assert _expand_sole_directory_argument(["--ascii", tools_directory]) == [
        "--ascii",
        tools_directory,
    ]


def test_non_directory_and_current_directory_arguments_are_untouched() -> None:
    """Patterns and the implicit current directory stay exactly as fd sees them."""
    assert _expand_sole_directory_argument(["txt"]) == ["txt"]
    assert _expand_sole_directory_argument(["./nope_zzz"]) == ["./nope_zzz"]
    assert _expand_sole_directory_argument(["."]) == ["."]
    assert _expand_sole_directory_argument([]) == []


def test_trailing_slash_directory_is_rewritten() -> None:
    """`tree ./` would be a pattern fd rejects, so it gets the match-all pattern."""
    assert _expand_sole_directory_argument(["./"]) == [".", "./"]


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


def test_tree_sole_directory_argument_lists_that_directory(tmp_path: Path) -> None:
    """tree <directory> lists the directory instead of matching its name."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "subdir").mkdir()
    (tmp_path / "subdir" / "c.txt").write_text("")

    result = run_tree(tmp_path, "subdir")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        "subdir\n"
        "└── c.txt\n"
    )


def test_tree_sole_directory_argument_agrees_with_explicit_pattern(tmp_path: Path) -> None:
    """tree <directory> is the same search as `tree . <directory>`."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "subdir").mkdir()
    (tmp_path / "subdir" / "c.txt").write_text("")

    implied = run_tree(tmp_path, "subdir")
    explicit = run_tree(tmp_path, ".", "subdir")
    assert implied.stdout == explicit.stdout


def test_tree_pattern_matching_a_directory_name_still_uses_fd(tmp_path: Path) -> None:
    """With any other argument present, fd's pattern semantics win."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "subdir").mkdir()
    (tmp_path / "subdir" / "c.txt").write_text("")

    result = run_tree(tmp_path, "subdir", ".")
    assert result.returncode == 0, result.stderr
    # pattern 'subdir' matched against names in the current dir, not its contents
    assert result.stdout == (
        ".\n"
        "└── subdir\n"
    )

    with_flag = run_tree(tmp_path, "-H", "subdir")
    # a flag counts as an argument too: no rewrite, so this is plain `fd -H subdir`
    assert with_flag.stdout == "subdir\n"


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


def _run_tree_with_tty(cwd: Path, *args: str) -> bytes:
    """Run tree with stdout attached to a pseudo-terminal (isatty() == True)."""
    import os
    import pty
    import subprocess

    master, slave = pty.openpty()
    proc = subprocess.Popen(
        [sys.executable, "-m", "tools.tree", *args],
        cwd=cwd,
        stdout=slave,
        stderr=subprocess.STDOUT,
        close_fds=True,
    )
    os.close(slave)
    data = b""
    while True:
        try:
            chunk = os.read(master, 4096)
        except OSError:
            break
        if not chunk:
            break
        data += chunk
    os.close(master)
    proc.wait()
    return data


def test_tree_color_when_tty(tmp_path: Path) -> None:
    """tree colorizes from the palette when stdout is a terminal."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "c.txt").write_text("")

    output = _run_tree_with_tty(tmp_path, ".")
    # Bold truecolor SGR: the palette's fs_directory convention for dirs.
    assert b"\x1b[1;38;2;" in output


def test_tree_color_always_when_piped(tmp_path: Path) -> None:
    """--color always colorizes even when stdout is not a terminal."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "c.txt").write_text("")

    result = run_tree(tmp_path, "--color", "always", ".")
    assert result.returncode == 0, result.stderr
    assert "\x1b[1;38;2;" in result.stdout  # bold palette color for the dir


def test_tree_color_never_respected(tmp_path: Path) -> None:
    """tree does not colorize when the user passes --color never."""
    (tmp_path / "a.txt").write_text("")

    output = _run_tree_with_tty(tmp_path, ".", "--color", "never")
    assert b"\x1b[" not in output


def test_tree_no_color_when_piped(tmp_path: Path) -> None:
    """tree does not inject color when stdout is not a terminal."""
    (tmp_path / "a.txt").write_text("")

    result = run_tree(tmp_path, ".")
    assert result.returncode == 0, result.stderr
    assert "\x1b[" not in result.stdout


def test_tree_icons(tmp_path: Path) -> None:
    """tree --icons passes the flag through to treeify."""
    (tmp_path / "a.py").write_text("")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "c.txt").write_text("")

    result = run_tree(tmp_path, "--icons", ".")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        f"{FILE_ICONS['py']} a.py\n"
        f"{FOLDER_ICON} sub\n"
        f"└── {FILE_ICONS['txt']} c.txt\n"
    )


def test_colored_fd_output_does_not_duplicate_directories(tmp_path: Path) -> None:
    """Regression: ``fd --color always | treeify --color always`` is correct.

    fd colors a directory differently on its own entry line (name and '/'
    colored separately) than as part of a file path (whole prefix colored as
    one unit), so the same directory arrives in two raw forms. treeify must
    merge them into a single node; its own palette coloring replaces fd's.
    """
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "c.txt").write_text("")

    fd_result = subprocess.run(
        ["fd", "--color", "always", "."],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert fd_result.returncode == 0, fd_result.stderr
    assert "\x1b[" in fd_result.stdout  # sanity check: fd emitted colors

    treeified = subprocess.run(
        [sys.executable, "-m", "tools.treeify", "--color", "always"],
        cwd=WES_PACKAGE_DIR,
        input=fd_result.stdout,
        capture_output=True,
        text=True,
    )
    assert treeified.returncode == 0, treeified.stderr
    assert "\x1b[1;38;2;" in treeified.stdout  # treeify's palette colors

    # Structure must match the uncolored pipeline; colors are preserved.
    plain = run_tree(tmp_path, ".")
    assert _strip_ansi(treeified.stdout) == plain.stdout

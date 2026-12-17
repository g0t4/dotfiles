"""Tests for the tree CLI command."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from wes.treeify.icons import FILE_ICONS, FOLDER_ICON
from wes.treeify.tree import _strip_ansi
from tools.tree.__main__ import (
    _add_fd_options,
    _path_mode_fd_args,
    _scan_fd_arguments,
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


def test_scan_finds_positionals_and_skips_flag_values() -> None:
    """fd flags and their values are not pattern/path positionals."""
    with_exclude = _scan_fd_arguments(["txt", "--exclude", "node_modules", "."])
    assert with_exclude.positional_indices == [0, 3]
    assert _scan_fd_arguments(["-e", "py", "src"]).positional_indices == [2]
    with_two_types = _scan_fd_arguments(["--type", "f", "-t", "d", "src"])
    assert with_two_types.positional_indices == [4]
    assert _scan_fd_arguments(["--exclude=pyc", "src"]).positional_indices == [1]
    assert _scan_fd_arguments(["-Hd", "src"]).positional_indices == [1]
    # everything after -- is a positional: fd would read it as pattern + path
    assert _scan_fd_arguments(["--", "--icons", "src"]).positional_indices == [1, 2]
    assert _scan_fd_arguments(["-H"]).positional_indices == []


def test_scan_detects_pattern_mode_and_redefining_options() -> None:
    """fd's pattern-mode flags hand argument order back to fd."""
    pattern_mode_options = (
        "--regex",
        "-g",
        "--glob",
        "-F",
        "--fixed-strings",
        "--exact",
    )
    for pattern_mode_option in pattern_mode_options:
        scanned = _scan_fd_arguments([pattern_mode_option, "txt"])
        assert scanned.has_pattern_mode_option, pattern_mode_option
        assert scanned.positional_indices == [1]

    assert _scan_fd_arguments(["-Hg", "txt"]).has_pattern_mode_option
    assert _scan_fd_arguments(["--exclude", "txt"]).has_pattern_mode_option is False
    # long options match whole, so letters inside other names do not count
    unrelated_long_options = _scan_fd_arguments(["--exclude", "--ignore-contain", "."])
    assert unrelated_long_options.has_pattern_mode_option is False
    assert _scan_fd_arguments(["-x", "ls"]).redefines_positionals
    assert _scan_fd_arguments(["--search-path", "src"]).redefines_positionals
    assert _scan_fd_arguments(["-H", "src"]).redefines_positionals is False


def run_tree(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the tree CLI from a given working directory."""
    return subprocess.run(
        [sys.executable, "-m", "tools.tree", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
    )


def test_tree_regex_needs_the_pattern_flag(tmp_path: Path) -> None:
    """tree --regex <pattern> does a regex search like fd."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "b.txt").write_text("")
    (tmp_path / "subdir").mkdir()
    (tmp_path / "subdir" / "c.txt").write_text("")
    (tmp_path / "subdir" / "d.py").write_text("")

    result = run_tree(tmp_path, "--regex", "txt")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        "a.txt\n"
        "b.txt\n"
        "subdir\n"
        "└── c.txt\n"
    )


def test_tree_regex_with_path(tmp_path: Path) -> None:
    """tree --regex <pattern> <path> searches a specific directory."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "b.txt").write_text("")

    result = run_tree(WES_PACKAGE_DIR, "--regex", "txt", str(tmp_path))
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


def test_path_positionals_get_fd_s_match_all_pattern() -> None:
    """Paths are found whichever flags surround them, and get `fd .` in front."""
    tools_directory = str(WES_PACKAGE_DIR / "tools")
    assert _path_mode_fd_args([tools_directory]) == [".", tools_directory]
    assert _path_mode_fd_args(["-H", tools_directory]) == ["-H", ".", tools_directory]
    assert _path_mode_fd_args(["--exclude", "node_modules", tools_directory]) == [
        "--exclude",
        "node_modules",
        ".",
        tools_directory,
    ]
    assert _path_mode_fd_args(["-e", "py", tools_directory]) == [
        "-e",
        "py",
        ".",
        tools_directory,
    ]
    assert _path_mode_fd_args(["--", tools_directory]) == ["--", ".", tools_directory]
    assert _path_mode_fd_args(["./"]) == [".", "./"]
    # several paths: fd takes `[pattern] [path]...`
    tests_directory = str(WES_PACKAGE_DIR / "tests")
    assert _path_mode_fd_args([tools_directory, tests_directory]) == [
        ".",
        tools_directory,
        tests_directory,
    ]


def test_current_directory_and_no_positionals_are_left_to_fd() -> None:
    """`.` already occupies fd's pattern slot; no positional means fd's default."""
    assert _path_mode_fd_args(["."]) == ["."]
    assert _path_mode_fd_args([".", "tools"]) == [".", "tools"]
    assert _path_mode_fd_args([]) == []
    assert _path_mode_fd_args(["-H"]) == ["-H"]


def test_pattern_mode_options_leave_fd_in_charge() -> None:
    """A named pattern means fd's `[pattern] [path]...` reading applies."""
    tools_directory = str(WES_PACKAGE_DIR / "tools")
    assert _path_mode_fd_args(["--regex", "txt"]) == ["--regex", "txt"]
    assert _path_mode_fd_args(["--regex", "txt", tools_directory]) == [
        "--regex",
        "txt",
        tools_directory,
    ]
    assert _path_mode_fd_args(["-g", "*.py", tools_directory]) == [
        "-g",
        "*.py",
        tools_directory,
    ]
    # even when the "pattern" names a directory, fd owns it
    regex_then_directory = ["--regex", tools_directory]
    assert _path_mode_fd_args(regex_then_directory) == regex_then_directory


def test_positionals_that_are_not_directories_raise_with_a_hint() -> None:
    """The old bare-pattern habit errors loudly instead of silently searching."""
    try:
        _path_mode_fd_args(["txt"])
    except ValueError as error:
        assert str(error) == (
            "'txt' is not a directory; to search entry names use tree --regex txt"
        )
    else:
        raise AssertionError("expected ValueError")

    with_flagged_args = ["-H", "./nope_zzz", "--exclude", "pyc"]
    try:
        _path_mode_fd_args(with_flagged_args)
    except ValueError as error:
        assert "./nope_zzz" in str(error)
    else:
        raise AssertionError("expected ValueError")


def test_fd_options_that_redefine_positionals_are_left_alone() -> None:
    """--exec/--search-path change what fd's positional means, so no rewrite."""
    tools_directory = str(WES_PACKAGE_DIR / "tools")
    assert _path_mode_fd_args(["-x", "ls", tools_directory]) == [
        "-x",
        "ls",
        tools_directory,
    ]
    assert _path_mode_fd_args(["--search-path", tools_directory]) == [
        "--search-path",
        tools_directory,
    ]


def test_tree_directory_argument_lists_that_directory(tmp_path: Path) -> None:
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


def test_tree_directory_argument_agrees_with_explicit_pattern(tmp_path: Path) -> None:
    """tree <directory> is the same search as `tree . <directory>`."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "subdir").mkdir()
    (tmp_path / "subdir" / "c.txt").write_text("")

    implied = run_tree(tmp_path, "subdir")
    explicit = run_tree(tmp_path, ".", "subdir")
    assert implied.stdout == explicit.stdout


def test_tree_bare_pattern_errors_with_a_hint(tmp_path: Path) -> None:
    """The old `fd` habit fails loudly and says how to ask for a search."""
    (tmp_path / "a.txt").write_text("")

    result = run_tree(tmp_path, "txt")
    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr == (
        "tree: 'txt' is not a directory; "
        "to search entry names use tree --regex txt\n"
    )


def test_tree_accepts_several_directories(tmp_path: Path) -> None:
    """Every positional is a path, so several can be listed at once."""
    (tmp_path / "one").mkdir()
    (tmp_path / "one" / "a.txt").write_text("")
    (tmp_path / "two").mkdir()
    (tmp_path / "two" / "b.txt").write_text("")

    together = run_tree(tmp_path, "one", "two")
    assert together.returncode == 0, together.stderr
    assert together.stdout == (
        "one\n"
        "└── a.txt\n"
        "two\n"
        "└── b.txt\n"
    )


def test_tree_directory_argument_with_flags_still_lists_that_directory(
    tmp_path: Path,
) -> None:
    """Flags around the directory do not turn it back into a pattern."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "subdir").mkdir()
    (tmp_path / "subdir" / "c.txt").write_text("")

    plain = run_tree(tmp_path, "subdir")
    with_flag = run_tree(tmp_path, "-H", "subdir")
    with_tree_flag = run_tree(tmp_path, "--ascii", "subdir")
    assert with_flag.stdout == plain.stdout
    assert with_flag.returncode == 0, with_flag.stderr
    assert with_tree_flag.stdout == "subdir\n\\-- c.txt\n"


def test_tree_pattern_flag_overrides_the_path_reading(tmp_path: Path) -> None:
    """With --regex present, fd owns argument order even for a directory name."""
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "subdir").mkdir()
    (tmp_path / "subdir" / "c.txt").write_text("")

    result = run_tree(tmp_path, "--regex", "subdir", ".")
    assert result.returncode == 0, result.stderr
    # pattern 'subdir' matched against names in the current dir, not its contents
    assert result.stdout == (
        ".\n"
        "└── subdir\n"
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

    result = run_tree(tmp_path, "--regex", "nomatch_zzz")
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
    result = run_tree(
        WES_PACKAGE_DIR, "--regex", "bad", str(tmp_path), "--this-is-not-an-fd-flag"
    )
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

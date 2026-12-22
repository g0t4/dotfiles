from test_support import REPO_ROOT

import subprocess

from wes_abbreviations import AbbreviationContext, reset_registry  # noqa: E402
from fish_to_xonsh import declaration, parse_abbreviation  # noqa: E402
import wes_git  # noqa: E402
from wes_git_functions import format_line_numbers  # noqa: E402


def context(text, *, command_path=(), command_position=None):
    token = text.rsplit(maxsplit=1)[-1]
    if command_position is None:
        command_position = len(text) == len(token)
    return AbbreviationContext(
        buffer=text,
        cursor=len(text),
        token_start=len(text) - len(token),
        token_end=len(text),
        token=token,
        command_path=command_path,
        command_position=command_position,
    )


def registry():
    result = reset_registry()
    wes_git.register_wes_git()
    return result


def test_git_only_inventory_count_and_cursor_markers():
    entries = registry().abbreviations

    assert any(entry.trigger == "gsts" for entry in entries)
    for entry in entries:
        if entry.cursor_marker and isinstance(entry.replacement, str):
            assert entry.replacement.count(entry.cursor_marker) == 1, entry.trigger


def test_static_git_abbreviation_and_cursor_marker():
    git_abbreviations = registry()

    result, _ = git_abbreviations.expand(context("gsts", command_path=("gsts",)))
    assert result.text == "git status -s"

    result, _ = git_abbreviations.expand(context("gcmsg", command_path=("gcmsg",)))
    assert result.text == 'git commit -m ""'
    assert result.cursor == 15

    result, _ = git_abbreviations.expand(context("grstr", command_path=("grstr",)))
    assert result.text == "git restore --staged $(_repo_root)"

    result, _ = git_abbreviations.expand(context("gd", command_path=("gd",)))
    assert result.text == "wes-diff -y --worktree"

    result, _ = git_abbreviations.expand(context("gds", command_path=("gds",)))
    assert result.text == "wes-diff -y --staged"


def test_git_scoped_option_applies_to_git_subcommands():
    git_abbreviations = registry()

    assert git_abbreviations.expand(
        context("git diff -W", command_path=("git", "diff"))
    )
    assert git_abbreviations.expand(
        context("git show -W", command_path=("git", "show"))
    )
    assert git_abbreviations.expand(
        context("ls -W", command_path=("ls",))
    ) is None


def test_gdlc_reviews_one_commit_by_position():
    git_abbreviations = registry()
    result, _ = git_abbreviations.expand(context("gdlc", command_path=("gdlc",)))
    assert result.text == "wes-diff -y --syntax --ref HEAD"
    for trigger, ref in (("gdlc1", "HEAD"), ("gdlc2", "HEAD~1"), ("gdlc10", "HEAD~9")):
        result, _ = git_abbreviations.expand(context(trigger, command_path=(trigger,)))
        assert result.text == f"wes-diff -y --ref {ref}"


def test_interactive_patch_shortcuts_use_compact_wes_headers():
    git_abbreviations = registry()
    for trigger, operation in (("gap", "add"), ("grp", "restore"), ("grstp", "restore --staged")):
        result, _ = git_abbreviations.expand(context(trigger, command_path=(trigger,)))
        assert result.text == (
            "git -c 'interactive.diffFilter=wes-diff --color-only --compact-headers'"
            f" {operation} --patch"
        )


def test_glp_renders_git_log_patches_in_wes():
    git_abbreviations = registry()
    push_range = "'HEAD@{push}~1..HEAD'"
    for trigger, pretty, selection in (
        ("glp", "", push_range), ("glp3", "", "-3"),
        ("glpf", "--pretty=full ", push_range), ("glpf3", "--pretty=full ", "-3"),
    ):
        result, _ = git_abbreviations.expand(context(trigger, command_path=(trigger,)))
        git_command = f"git --no-pager log {pretty}--patch --no-color {selection} "
        assert result.text == f"{git_command}| wes-diff -y"
        assert result.cursor == len(git_command)


def test_show_and_unified_diff_shortcuts_leave_git_arguments_before_the_pipe():
    git_abbreviations = registry()
    for trigger, operation, layout in (("gsh", "show", " -y"), ("gdu", "diff", "")):
        result, _ = git_abbreviations.expand(context(trigger, command_path=(trigger,)))
        git_command = f"git --no-pager {operation} --no-color "
        assert result.text == f"{git_command}| wes-diff{layout}"
        assert result.cursor == len(git_command)


def test_git_author_is_command_scoped():
    git_abbreviations = registry()

    assert git_abbreviations.expand(
        context("git codex", command_path=("git",), command_position=False)
    )
    assert git_abbreviations.expand(
        context("ls codex", command_path=("ls",), command_position=False)
    ) is None


def test_regex_abbreviation_delegates_to_named_fish_function(monkeypatch):
    calls = []

    def fake_fish(function_name, token):
        calls.append((function_name, token))
        return "@{12}"

    monkeypatch.setattr("wes_fish_bridge.fish_function_capture_stdout", fake_fish)
    result, _ = registry().expand(
        context("git show reflog12", command_path=("git", "show"))
    )

    assert result.text == "@{12}"
    assert calls == [("_abbr_expand_reflog_d", "reflog12")]


def test_regex_fish_function_preserves_cursor_marker(monkeypatch):
    source = (REPO_ROOT / "fish/load_last_interactive_only/git.fish").read_text()
    definition = next(
        line for line in source.splitlines()
        if line.startswith("abbr --set-cursor --regex 'gpt")
    )
    assert 'cursor_marker="%"' in declaration(*parse_abbreviation(definition))

    monkeypatch.setattr(
        "wes_fish_bridge.fish_function_capture_stdout",
        lambda name, token: "git push origin HEAD~1%:main --force",
    )
    result, _ = registry().expand(context("gpt1f", command_path=("gpt1f",)))
    assert result.text == "git push origin HEAD~1:main --force"
    assert result.cursor == len("git push origin HEAD~1")


def test_nl_option_abbreviations_are_registered():
    result, _ = registry().expand(
        context("nl -b", command_path=("nl",), command_position=False)
    )
    assert result.text == "--body-numbering"


def test_native_line_numbers_matches_fish_shape():
    assert format_line_numbers("first\nsecond\n") == (
        "\x1b[33m   1\x1b[0m first\n\x1b[33m   2\x1b[0m second\n"
    )


def test_repo_root_value_can_drive_cd_without_terminal_codes():
    command = "; ".join((
        f"source {REPO_ROOT / '.config/xonsh/rc.d/abbreviations.xsh'}",
        f"source {REPO_ROOT / '.config/xonsh/rc.d/files-specific.xsh'}",
        f"source {REPO_ROOT / '.config/xonsh/rc.d/git.py'}",
        "cd tests",
        "cd $(_repo_root)",
        "print(__import__('os').getcwd())",
    ))
    completed = subprocess.run(
        ["xonsh", "--no-rc", "-c", command], cwd=REPO_ROOT,
        capture_output=True, text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == str(REPO_ROOT)
    assert "\x1b" not in completed.stdout

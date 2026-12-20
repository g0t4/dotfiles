import test_support
from dataclasses import replace
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from prompt_toolkit.buffer import Buffer
from rich.console import Console


import wes_fish_bridge  # noqa: E402
import wes_abbreviation_help  # noqa: E402
from wes_abbreviation_help import (  # noqa: E402
    abbreviation_help_alias,
    register_abbreviation_help,
    render_abbreviation_help,
)
from wes_abbreviations import (  # noqa: E402
    Abbreviation,
    AbbreviationContext,
    AbbreviationRegistry,
    AbbreviationResult,
    abbr,
    reset_registry,
    completion_match_key,
)
from wes_xonsh_abbreviations import (  # noqa: E402
    XonshAbbreviationExpander,
    abbreviation_completion_candidates,
    abbreviation_picker_rows,
    apply_abbreviation_selection,
    expand_abbreviation_on_space,
    command_path_from_args,
    context_from_completion,
    install_abbreviation_completion_order,
)
from wes_fish_bridge import (  # noqa: E402
    FishFunctionError,
    fish_function_capture_stdout,
    fish_function_stream_tty,
)


def context(text, *, command_path=(), quoted=False):
    token = text.rsplit(maxsplit=1)[-1] if text else ""
    return AbbreviationContext(
        buffer=text,
        cursor=len(text),
        token_start=len(text) - len(token),
        token_end=len(text),
        token=token,
        command_path=command_path,
        command_position=len(text) == len(token),
        quoted=quoted,
    )


def test_exact_command_abbreviation_expands():
    registry = AbbreviationRegistry(
        [Abbreviation("gst", "git status", position="command")]
    )
    assert registry.expand(context("gst", command_path=("gst",))) == (
        AbbreviationResult("git status"),
        registry.abbreviations[0],
    )


def test_abbr_helper_registers_and_returns_dot_accessible_entry():
    registry = reset_registry()
    entry = abbr("gst", "git status")

    assert entry.trigger == "gst"
    assert entry.replacement == "git status"
    assert registry.abbreviations == [entry]
    assert entry.source_file == __file__
    assert entry.source_line is not None


@pytest.mark.parametrize("suffix", ["?", "??"])
@pytest.mark.parametrize("help_first", [True, False])
def test_explicit_question_suffix_owns_help_spelling(suffix, help_first):
    registry = reset_registry()
    if help_first:
        register_abbreviation_help()
    abbr("why", "ordinary expansion")
    abbr("why" + suffix, "custom help")
    if not help_first:
        register_abbreviation_help()
    result, _ = registry.expand(context("why" + suffix))
    assert result.text == "custom help"


def test_abbreviation_help_resolves_then_native_help_can_fall_through():
    registry = reset_registry()
    abbr("gst", "git status")
    register_abbreviation_help()

    short, _ = registry.expand(context("gst?", command_path=("gst?",)))
    full, _ = registry.expand(context("gst??", command_path=("gst??",)))

    assert short.text == "_abbr_help gst"
    assert full.text == "_abbr_help --full gst"
    assert short.replace_buffer
    assert full.replace_buffer
    assert registry.expand(context("str??", command_path=("str??",))) is None


def test_abbreviation_help_expands_on_space_as_a_reminder_command():
    registry = reset_registry()
    abbr("gst", "git status")
    register_abbreviation_help()
    expander = XonshAbbreviationExpander.__new__(XonshAbbreviationExpander)
    expander.registry = registry
    expander.context = lambda _buffer: context("gst??", command_path=("gst??",))
    buffer = Buffer()
    buffer.text = "gst??"
    buffer.cursor_position = len(buffer.text)

    expand_abbreviation_on_space(buffer, expander)

    assert buffer.text == "_abbr_help --full gst "


def test_abbreviation_help_uses_command_context():
    registry = reset_registry()
    abbr("codex", "--author codex", commands=("git",))
    register_abbreviation_help()

    result, _ = registry.expand(
        context("git codex??", command_path=("git",))
    )

    assert result.text == "_abbr_help --full git codex"
    assert result.replace_buffer
    assert (
        registry.expand(context("ls codex??", command_path=("ls",))) is None
    )

    expander = XonshAbbreviationExpander.__new__(XonshAbbreviationExpander)
    expander.registry = registry
    expander.context = lambda _buffer, cursor=None: context(
        "git codex??", command_path=("git",)
    )
    buffer = Buffer()
    buffer.text = "git codex??"
    buffer.cursor_position = len(buffer.text)
    expander.expand(buffer)

    assert buffer.text == "_abbr_help --full git codex"


def test_abbreviation_help_alias_looks_up_readable_context_after_submit(monkeypatch):
    registry = reset_registry()
    target = abbr("codex", "--author codex", commands=("git",))
    rendered = []
    monkeypatch.setattr(
        wes_abbreviation_help,
        "render_abbreviation_help",
        lambda abbreviation, **options: rendered.append((abbreviation, options)),
    )

    abbreviation_help_alias(registry, ["--full", "git", "codex"])

    assert rendered == [(target, {"full": True})]


def test_full_abbreviation_help_renders_metadata_and_callback_source():
    def dynamic(_context, _match):
        return "git status"

    registry = reset_registry()
    target = abbr("gst", dynamic, cursor_marker="%")
    console = Console(record=True, width=120, color_system=None)

    render_abbreviation_help(target, full=True, console=console)
    rendered = console.export_text()

    assert "abbreviation gst" in rendered
    assert "Expansion: dynamic" in rendered
    assert "Position:  command" in rendered
    assert "Cursor:    '%'" in rendered
    assert f"Source:    {__file__}:" in rendered
    assert "def dynamic" in rendered


def test_command_scoped_abbreviation_uses_shared_applicability():
    abbreviation = Abbreviation(
        "codex", "Wes McKinney <wes@example.test>", commands=("git",)
    )
    registry = AbbreviationRegistry([abbreviation])

    assert registry.applicable(context("git codex", command_path=("git",))) == [
        abbreviation
    ]
    assert registry.applicable(context("ls codex", command_path=("ls",))) == []


def test_command_path_is_ready_for_subcommand_scoping():
    abbreviation = Abbreviation("-W", "--function-context", commands=("git", "diff"))
    registry = AbbreviationRegistry([abbreviation])

    assert registry.expand(context("git diff -W", command_path=("git", "diff")))
    assert registry.expand(context("git show -W", command_path=("git", "show"))) is None


def test_regex_callback_receives_match_and_context():
    def expand_reflog(ctx, match):
        assert ctx.command_path == ("git", "show")
        return f"@{{{match.group(1)}}}"

    registry = AbbreviationRegistry(
        [
            Abbreviation(
                re.compile(r"reflog(\d+)"),
                expand_reflog,
                position="anywhere",
            )
        ]
    )

    result, _ = registry.expand(
        context("git show reflog12", command_path=("git", "show"))
    )
    assert result == AbbreviationResult("@{12}")


def test_cursor_marker_is_removed_and_sets_cursor():
    registry = AbbreviationRegistry(
        [Abbreviation("gcmsg", 'git commit -m "%"', cursor_marker="%")]
    )

    result, _ = registry.expand(context("gcmsg", command_path=("gcmsg",)))
    assert result == AbbreviationResult('git commit -m ""', cursor=15)


def test_function_cursor_marker_without_marker_places_cursor_at_end():
    registry = AbbreviationRegistry(
        [Abbreviation("example", lambda _ctx, _match: "echo done", cursor_marker="%")]
    )
    result, _ = registry.expand(context("example", command_path=("example",)))
    assert result == AbbreviationResult("echo done", cursor=len("echo done"))


@pytest.mark.parametrize(
    ("replacement", "cursor", "expected_text", "expected_cursor"),
    (
        ('git commit -m ""', 15, 'git commit -m ""', 15),
        ("git status", None, "git status ", 11),
    ),
)
def test_space_trigger_is_consumed_only_for_internal_cursor_expansions(
    replacement, cursor, expected_text, expected_cursor
):
    buffer = Buffer()
    buffer.text = "abbr"

    class StubExpander:
        def expand(self, target_buffer, **_):
            target_buffer.text = replacement
            target_buffer.cursor_position = len(replacement) if cursor is None else cursor
            return AbbreviationResult(replacement, cursor=cursor)

    expand_abbreviation_on_space(buffer, StubExpander())

    assert buffer.text == expected_text
    assert buffer.cursor_position == expected_cursor


def test_space_after_non_abbreviation_is_inserted_normally():
    buffer = Buffer()
    buffer.text = "z"
    buffer.cursor_position = 1
    expander = XonshAbbreviationExpander.__new__(XonshAbbreviationExpander)
    expander.registry = AbbreviationRegistry()
    expander.context = lambda _buffer: context("z", command_path=("z",))

    expand_abbreviation_on_space(buffer, expander)

    assert buffer.text == "z "
    assert buffer.cursor_position == 2


def test_exact_beats_regex_and_scoped_beats_global():
    global_regex = Abbreviation(re.compile(r"g.*"), "regex")
    global_exact = Abbreviation("gst", "global")
    scoped_exact = Abbreviation("gst", "scoped", commands=("gst",))
    registry = AbbreviationRegistry([global_regex, global_exact, scoped_exact])

    result, abbreviation = registry.expand(context("gst", command_path=("gst",)))
    assert result.text == "scoped"
    assert abbreviation is scoped_exact


def test_later_equally_specific_abbreviation_wins():
    first = Abbreviation("gst", "git status --short")
    second = Abbreviation("gst", "git status")
    registry = AbbreviationRegistry([first, second])

    assert registry.applicable(context("gst")) == [second, first]
    assert registry.expand(context("gst")) == (AbbreviationResult("git status"), second)


def test_later_global_abbreviation_does_not_override_a_scoped_one():
    scoped = Abbreviation("gst", "scoped", commands=("git",))
    global_later = Abbreviation("gst", "global")
    registry = AbbreviationRegistry([scoped, global_later])

    assert registry.expand(context("git gst", command_path=("git",))) == (
        AbbreviationResult("scoped"), scoped
    )


def test_command_position_definition_beats_same_anywhere_regex():
    command_only = Abbreviation(re.compile(r"\.\.+"), "cd ../")
    anywhere = Abbreviation(
        re.compile(r"\.\.+"), "../", position="anywhere"
    )
    registry = AbbreviationRegistry([anywhere, command_only])

    result, abbreviation = registry.expand(context("...", command_path=("...",)))

    assert result.text == "cd ../"
    assert abbreviation is command_only


def test_quoted_tokens_are_not_expanded_by_default():
    registry = AbbreviationRegistry([Abbreviation("codex", "an author")])

    assert registry.expand(context('git commit -m "codex', quoted=True)) is None


def test_callback_can_decline_expansion_or_raise_a_useful_error():
    def decline(_ctx, _match):
        return None

    def needs_review(_ctx, _match):
        raise RuntimeError("port of _dangerous_helper requires review")

    assert AbbreviationRegistry([Abbreviation("x", decline)]).expand(
        context("x", command_path=("x",))
    ) is None

    with pytest.raises(RuntimeError, match="_dangerous_helper requires review"):
        AbbreviationRegistry([Abbreviation("x", needs_review)]).expand(
            context("x", command_path=("x",))
        )


class FakeArg:
    def __init__(self, value, *, is_io_redir=False):
        self.value = value
        self.is_io_redir = is_io_redir


class FakeCommand:
    args = (FakeArg("git"), FakeArg("diff"))
    arg_index = 2
    prefix = "-W"
    suffix = "ord"
    opening_quote = ""
    closing_quote = ""


def test_xonsh_completion_context_is_adapted_without_relexing():
    adapted = context_from_completion("echo x | git diff -Word", 21, FakeCommand())

    assert adapted.token == "-Word"
    assert adapted.token_start == 19
    assert adapted.token_end == 24
    assert adapted.command_path == ("git", "diff")
    assert not adapted.command_position


def test_abbreviation_completion_matches_literal_prefix_and_scope():
    registry = AbbreviationRegistry(
        [
            Abbreviation("pbsse", "pbpaste | sed"),
            Abbreviation("pbsse_verbose", "pbpaste | verbose"),
            Abbreviation("private", "hidden", internal=True),
            Abbreviation("codex", "--author codex", commands=("git",)),
            Abbreviation(re.compile(r"p[0-9]+"), "dynamic"),
        ]
    )

    assert abbreviation_completion_candidates(registry, context("pbs")) == [
        ("pbsse", "pbpaste | sed"),
        ("pbsse_verbose", "pbpaste | verbose"),
    ]
    assert abbreviation_completion_candidates(
        registry, context("git co", command_path=("git",))
    ) == [("codex", "--author codex")]
    assert abbreviation_completion_candidates(
        registry, context("ls co", command_path=("ls",))
    ) == []


@pytest.mark.parametrize("query", ["tt_u", "devuni", "ttdu", "TTDU"])
def test_flexible_completion_does_not_expand_partial_tokens(query):
    registry = AbbreviationRegistry([
        Abbreviation("tt_devtools_universal", "trash_n_tail universal.log")
    ])
    candidates = abbreviation_completion_candidates(registry, context(query))
    assert bool(candidates) == (query != "TTDU")
    assert registry.expand(context(query)) is None


def test_completion_scoring_prefers_prefix_boundaries_and_consecutive_matches():
    assert completion_match_key("du_long_prefix", "du") < completion_match_key("dev_universal", "du")
    assert completion_match_key("dev_universal", "du") < completion_match_key("xxdxxuxx", "du")
    assert completion_match_key("x_ab", "ab") < completion_match_key("x_a_b", "ab")
    # Select the later boundary alignment rather than greedily using the first d.
    assert completion_match_key("xd_dev_universal", "du") < completion_match_key("xdxxxxuxxxxx", "du")
    assert completion_match_key("dev_universal", "ud") is None
    assert completion_match_key("DevToolsUniversal", "dtu") is not None
    assert completion_match_key("DevToolsUniversal", "DTU") is not None
    assert completion_match_key("devtoolsuniversal", "DTU") is None


def test_fuzzy_completion_retains_scope_quote_and_visibility_rules():
    registry = AbbreviationRegistry([
        Abbreviation("dev_universal", "shown", commands=("git",)),
        Abbreviation("debug_universal", "hidden", internal=True),
        Abbreviation(re.compile("du.*"), "regex"),
    ])
    assert abbreviation_completion_candidates(registry, context("git du", command_path=("git",))) == [
        ("dev_universal", "shown")
    ]
    assert abbreviation_completion_candidates(registry, context("ls du", command_path=("ls",))) == []
    assert abbreviation_completion_candidates(registry, context("git du", command_path=("git",), quoted=True)) == []


def test_merged_completion_order_preserves_prefixes_and_other_providers(monkeypatch):
    from xonsh.built_ins import XSH
    from xonsh.completer import Completer
    from xonsh.completers.tools import RichCompletion
    from xonsh.environ import Env
    from xonsh.parsers.completion_context import CompletionContextParser

    monkeypatch.setattr(XSH, "env", Env(COMPLETION_QUERY_LIMIT=1000))
    original = Completer.complete_from_context
    monkeypatch.setattr(Completer, "complete_from_context", original)
    install_abbreviation_completion_order()
    installed = Completer.complete_from_context
    install_abbreviation_completion_order()
    assert Completer.complete_from_context is installed

    items = [
        RichCompletion("xxduxx", provider="abbreviation", prefix_len=2),
        RichCompletion("dev_universal", provider="abbreviation", prefix_len=2),
        RichCompletion("du_command", provider="command", prefix_len=2),
        RichCompletion("xdu_other", provider="command", prefix_len=2),
        RichCompletion("du_abbr", provider="abbreviation", prefix_len=2),
    ]
    monkeypatch.setattr(Completer, "generate_completions", staticmethod(
        lambda *_args: ((item, 2) for item in items)
    ))
    parsed = CompletionContextParser().parse("du", 2, ctx={})
    merged, plen = Completer().complete_from_context(parsed)
    assert list(merged) == ["du_abbr", "du_command", "xdu_other", "dev_universal", "xxduxx"]
    assert plen == 2
    assert all(item.prefix_len == 2 for item in merged)


def test_empty_argument_completion_hides_global_anywhere_abbreviations():
    registry = AbbreviationRegistry(
        [
            Abbreviation("pjq", "| jq", position="anywhere"),
            Abbreviation("codex", "--author codex", commands=("git",)),
        ]
    )
    empty_argument = AbbreviationContext(
        buffer="git ",
        cursor=4,
        token_start=4,
        token_end=4,
        token="",
        command_path=("git",),
        command_position=False,
    )

    assert abbreviation_completion_candidates(registry, empty_argument) == [
        ("codex", "--author codex")
    ]
    assert abbreviation_completion_candidates(
        registry,
        replace(empty_argument, buffer="git p", cursor=5, token_end=5, token="p"),
    ) == [("pjq", "| jq")]


def test_picker_still_lists_anywhere_abbreviations_for_an_empty_argument():
    registry = AbbreviationRegistry(
        [Abbreviation("pjq", "| jq", position="anywhere")]
    )
    empty_argument = AbbreviationContext(
        buffer="echo ",
        cursor=5,
        token_start=5,
        token_end=5,
        token="",
        command_path=("echo",),
        command_position=False,
    )

    assert abbreviation_picker_rows(registry, empty_argument) == ["pjq\t| jq"]


def test_abbreviation_picker_lists_namespace_and_replaces_current_token():
    registry = AbbreviationRegistry(
        [
            Abbreviation("pbsse", "pbpaste | sed"),
            Abbreviation("pbsse_verbose", "pbpaste  |\n verbose"),
            Abbreviation("codex", "--author codex", commands=("git",)),
        ]
    )

    assert abbreviation_picker_rows(registry, context("pbs")) == [
        "pbsse\tpbpaste | sed",
        "pbsse_verbose\tpbpaste | verbose",
    ]
    assert apply_abbreviation_selection(
        "echo pbs tail", 5, 8, "pbsse_verbose"
    ) == ("echo pbsse_verbose tail", 18)
    assert apply_abbreviation_selection("echo pbs", 5, 8, None) == (
        "echo pbs",
        8,
    )


def test_xonsh_abbreviation_completer_is_non_exclusive(tmp_path):
    rc = Path(__file__).parents[2] / ".config/xonsh/rc.d/abbreviations.xsh"
    env = os.environ | {
        "XONSH_CONFIG_DIR": str(rc.parents[1]),
        "XDG_STATE_HOME": str(tmp_path),
        "PYTHONPATH": str(rc.parents[1] / "lib") + os.pathsep + os.environ.get("PYTHONPATH", ""),
    }
    command = (
        f"source {rc}; "
        "from xonsh.completers.tools import is_exclusive_completer; "
        "print(is_exclusive_completer(__xonsh__.completers['wes_abbreviations'])); "
        "from wes_abbreviations import abbr; "
        "entry = abbr('tt_devtools_universal', 'tail universal.log'); "
        "from xonsh.completer import Completer; "
        "c = Completer(); "
        "items, plen = c.complete('tt_u', 'tt_u', 0, 4, {}, multiline_text='tt_u', cursor_index=4); "
        "print([(str(item), item.prefix_len) for item in items if getattr(item, 'provider', None) == 'abbreviation'])"
    )

    completed = subprocess.run(
        [sys.executable, "-m", "xonsh", "--no-rc", "-c", command],
        capture_output=True,
        text=True,
        env=env,
    )

    assert completed.returncode == 0, completed.stderr
    assert completed.stdout == "False\n[('tt_devtools_universal', 4)]\n"


def test_command_path_skips_assignments_env_options_and_redirections():
    args = (
        FakeArg("env"),
        FakeArg("-u"),
        FakeArg("OLD"),
        FakeArg("MODE=test"),
        FakeArg("git"),
        FakeArg("diff"),
        FakeArg(">", is_io_redir=True),
    )

    assert command_path_from_args(args) == ("git", "diff")


def test_fish_bridge_passes_arguments_outside_command_string(monkeypatch):
    monkeypatch.setattr(wes_fish_bridge, "find_fish", lambda: "/test/fish")

    def fake_run(argv, **kwargs):
        assert argv == [
            "/test/fish",
            "-ic",
            "$argv[1] $argv[2..]",
            "--",
            "git_helper",
            "argument with spaces",
        ]
        assert kwargs["capture_output"] is True
        assert kwargs["input"] is None
        return subprocess.CompletedProcess(argv, 0, stdout="value\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert fish_function_capture_stdout("git_helper", "argument with spaces") == "value"


def test_fish_bridge_can_forward_pipeline_input(monkeypatch):
    def fake_run(_argv, **kwargs):
        assert kwargs["input"] == "one\ntwo\n"
        return subprocess.CompletedProcess([], 0, stdout="1 one\n2 two\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert fish_function_capture_stdout("line_numbers", input_text="one\ntwo\n") == "1 one\n2 two"


def test_fish_command_bridge_preserves_streams_and_exit_status(monkeypatch):
    monkeypatch.setattr(wes_fish_bridge, "find_fish", lambda: "/test/fish")

    def fake_run(argv, **kwargs):
        assert argv == [
            "/test/fish",
            "-ic",
            "$argv[1] $argv[2..]",
            "--",
            "interactive_helper",
            "argument with spaces",
        ]
        assert kwargs["env"]["ONLY_CALL_FISH_WRAPPED_FUNC"] == "true"
        return subprocess.CompletedProcess(argv, 7)

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert (
        fish_function_stream_tty(
            "interactive_helper",
            ["argument with spaces"],
        )
        == 7
    )


def test_fish_bridge_reports_function_and_stderr(monkeypatch):
    def fake_run(argv, **_kwargs):
        return subprocess.CompletedProcess(argv, 9, stdout="", stderr="bad state\n")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(FishFunctionError, match="git_helper.*bad state"):
        fish_function_capture_stdout("git_helper")


def test_failed_expansion_keeps_prompt_editable_on_space_and_enter(tmp_path):
    rc = test_support.REPO_ROOT / ".config/xonsh/rc.d"
    # Exercise the registered handlers, including the submit step, in Xonsh.
    script = """
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.key_binding import KeyBindings
from types import SimpleNamespace

bindings = KeyBindings()
_wes_abbreviation_keybindings(bindings)
handlers = {binding.handler.__name__: binding.handler for binding in bindings.bindings}
space = handlers["_expand_abbreviation_on_space"]
enter = handlers["_expand_abbreviation_on_enter"]
submitted, pending = [], []
carriage_return = lambda buffer, cli: submitted.append(buffer.text)
run_in_terminal = pending.append
_xonsh_history_inputs = lambda: ["only one"]
for trigger in ("diff_last_two_commands", "diff_last_two_commands_sorted",
                "diff_last_two_commands_stderr_too", "broken_callback"):
    buffer = Buffer()
    buffer.insert_text(trigger)
    event = SimpleNamespace(current_buffer=buffer, cli=None)
    if trigger == "broken_callback":
        def broken(context, match):
            raise RuntimeError("missing [tool]")
        wes_abbreviations.abbr(trigger, broken)
    for handler in (space, enter):
        handler(event)
        assert buffer.text == trigger and buffer.cursor_position == len(trigger)
        assert not submitted
        pending.pop()()

_xonsh_history_inputs = lambda: ["echo 'one'", "echo 'two'"]
for trigger in ("diff_last_two_commands", "echo untouched"):
    buffer = Buffer()
    buffer.insert_text(trigger)
    enter(SimpleNamespace(current_buffer=buffer, cli=None))
assert submitted[0].startswith("diff_two_commands ") and "one" in submitted[0] and "two" in submitted[0]
assert submitted[1:] == ["echo untouched"]
assert not pending
"""
    command = f"source {rc}/abbreviations.xsh; source {rc}/diff-specific.py; exec({script!r}, globals())"
    env = os.environ | {
        "XDG_STATE_HOME": str(tmp_path),
        "PYTHONPATH": str(rc.parent / "lib") + os.pathsep + os.environ.get("PYTHONPATH", ""),
    }
    result = subprocess.run([sys.executable, "-m", "xonsh", "--no-rc", "-c", command],
                            env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stderr.count("Need two commands") == 6
    assert result.stderr.count("missing [tool]") == 2


@pytest.mark.parametrize(("before", "after"), [
    ("c|foo", "clank! |foo"),
    ("c|foo more", "clank! |foo more"),
    ('c|"hello world"', 'clank! |"hello world"'),
    ("c|café", "clank! |café"),
    ("git d|file", "git diff |file"),
    ("echo c|foo", "echo c |foo"),
    ("x|foo", "x |foo"),
    ("abc|foo", "abc |foo"),
    ("c |foo", "c  |foo"),
    ("c |", "c  |"),
    ("c|", "clank! |"),
    ("|c", " |c"),
    ("msg|file", 'git commit -m "|" file'),
])
def test_space_ends_trigger_at_cursor_and_preserves_rest(before, after):
    registry = AbbreviationRegistry([
        Abbreviation("c", "clank!"),
        Abbreviation("cfoo", "whole-token"),
        Abbreviation("d", "diff", commands=("git",)),
        Abbreviation("msg", 'git commit -m "%"', cursor_marker="%"),
    ])
    buffer = Buffer()
    buffer.text = before.replace("|", "")
    buffer.cursor_position = before.index("|")
    expand_abbreviation_on_space(buffer, XonshAbbreviationExpander(registry))
    assert buffer.text == after.replace("|", "")
    assert buffer.cursor_position == after.index("|")


def test_enter_still_expands_whole_token_at_cursor():
    expander = XonshAbbreviationExpander(AbbreviationRegistry([
        Abbreviation("c", "clank!"), Abbreviation("cfoo", "whole-token"),
    ]))
    buffer = Buffer()
    buffer.text = "cfoo"
    buffer.cursor_position = 1
    expander.expand(buffer)
    assert buffer.text == "whole-token"

from test_support import REPO_ROOT

import importlib
import io
import platform
import subprocess
import pytest


from fish_to_xonsh import (  # noqa: E402
    AbbreviationSelector,
    generate_wrapped,
    matching_rule,
    should_skip,
)
from generate_from_fish import (  # noqa: E402
    MAPPINGS,
)
from generate_misc_fish_abbreviations import (  # noqa: E402
    TARGET as MISC_FISH_TARGET,
    render as render_misc_fish,
)
from wes_abbreviations import AbbreviationContext, reset_registry  # noqa: E402
from wes_fish_bridge import UnsupportedFishFunctionError, fish_function_stream_tty_invoke
from wes_filetype_abbreviations import (  # noqa: E402
    FILETYPE_GLOBS,
)
from wes_fish_bridge import (  # noqa: E402
    wrap_fish_functions,
    unsupported_fish_alias,
)


def context(token, *, command_path=(), command_position=True):
    return AbbreviationContext(
        buffer=token,
        cursor=len(token),
        token_start=0,
        token_end=len(token),
        token=token,
        command_path=command_path,
        command_position=command_position,
    )


def registry():
    registry = reset_registry()
    for mapping in misc_mappings():
        generated = importlib.import_module(mapping.xonsh_module.stem)
        register = getattr(generated, f"register_{mapping.xonsh_module.stem}")
        register()
    importlib.import_module("wes_misc_abbreviations").register_misc_abbreviations()
    return registry


def misc_mappings():
    names = {"wes_system_services", "wes_kubernetes", "wes_processes",
             "wes_cloud_ai", "wes_media", "wes_packages_hardware"}
    return [mapping for mapping in MAPPINGS if mapping.xonsh_module.stem in names]


def test_trigger_rules_can_distinguish_scopes_and_replacements():
    assert should_skip("pkill", "pkill -9 -if", {})
    assert not should_skip("pkill", "pkill -9 -ilf", {})
    assert should_skip("*$filetype_letter", "anything", {"command": "rg"})


@pytest.mark.parametrize("mapping", MAPPINGS, ids=lambda m: m.xonsh_module.stem)
def test_generated_modules_are_in_sync_with_source(mapping):
    assert mapping.xonsh_module.read_text() == generate_wrapped(mapping)


def test_every_generated_module_has_a_dedicated_source():
    assert len({mapping.fish_file for mapping in MAPPINGS}) == len(MAPPINGS)
    assert len({mapping.xonsh_module for mapping in MAPPINGS}) == len(MAPPINGS)
    assert all(mapping.fish_file.is_file() for mapping in MAPPINGS)


def test_misc_fish_abbreviations_are_generated_from_xonsh():
    assert MISC_FISH_TARGET.read_text() == render_misc_fish()
    source = (REPO_ROOT / "fish/load_last_interactive_only/misc-specific.fish").read_text()
    assert "source $WES_DOTFILES/fish/generated/misc-abbreviations.fish" in source
    completed = subprocess.run(
        [
            "fish", "--no-config", "-c",
            f"set -g WES_DOTFILES {REPO_ROOT}; "
            "function reminder_abbr; abbr $argv; end; "
            "source $WES_DOTFILES/fish/load_last_interactive_only/misc-specific.fish; "
            "abbr --show",
        ],
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert "abbr -a -- rsync_quick 'rsync --archive --delete --progress --stats --dry-run'" in completed.stdout
    assert "abbr -a --position anywhere --command string -- -a --all" in completed.stdout
    assert "abbr -a --set-cursor='%' -- fishc" in completed.stdout
    assert "abbr -a --set-cursor='%' -- strace_process" in completed.stdout
    assert "abbr -a -- cdr 'cd \"$(_repo_root)\"'" in completed.stdout
    assert "abbr -a -- pPATH" in completed.stdout
    assert "abbr -a -- date_unixtime" in completed.stdout
    assert len(completed.stdout.splitlines()) == 64


def test_generated_pkill_abbreviations_preserve_platform_specific_flags():
    processes_module = next(generate_wrapped(m) for m in MAPPINGS
                            if m.xonsh_module.stem == "wes_processes")

    assert "platform_abbreviation('pkill -9 -ilf', 'pkill -9 -if')" in processes_module
    assert (
        "platform_abbreviation('pkill -9 -U $USER -ilf', "
        "'pkill -9 -U $USER -if')"
    ) in processes_module


def test_fish_abbreviation_search_stays_native_while_xonsh_uses_registry():
    fish_source = next(m.fish_file.read_text() for m in MAPPINGS
                       if m.xonsh_module.stem == "wes_processes")
    processes_module = next(generate_wrapped(m) for m in MAPPINGS
                            if m.xonsh_module.stem == "wes_processes")

    assert 'abbr --add agr --set-cursor "abbr | rg_grep -i \'%\'"' in fish_source
    assert "abbr('agr', \"_abbr_list --any '%'\"" in processes_module
    assert "abbr('agrs', \"_abbr_list --prefix '%'\"" in processes_module
    assert "abbr('agrr', \"_abbr_list --regex '%'\"" in processes_module


def test_pid_abbreviation_expands_anywhere_without_capturing_a_pid():
    fish_source = next(m.fish_file.read_text() for m in MAPPINGS
                       if m.xonsh_module.stem == "wes_processes")
    assert "abbr --position anywhere --add pid -- '$fish_pid'" in fish_source

    abbreviations = registry()
    for command_position in (True, False):
        result, abbreviation = abbreviations.expand(
            context("pid", command_path=("echo",), command_position=command_position)
        )
        assert result.text == "@(os.getpid())"
        assert abbreviation.position == "anywhere"


def test_generated_abbreviation_cursor_markers_are_valid():
    entries = registry().abbreviations
    for entry in entries:
        if entry.cursor_marker and isinstance(entry.replacement, str):
            assert entry.replacement.count(entry.cursor_marker) == 1, entry.trigger


def test_static_regex_command_scoped_and_cursor_examples():
    abbreviations = registry()

    result, _ = abbreviations.expand(context("scs"))
    assert result.text == "sudo systemctl status"

    result, _ = abbreviations.expand(context("kgr"))
    assert result.text == "kubectl get --raw / | yq -P"
    assert result.cursor == len("kubectl get --raw /")

    assert abbreviations.expand(
        context("-S", command_path=("jq",), command_position=False)
    )
    assert (
        abbreviations.expand(
            context("-S", command_path=("ls",), command_position=False)
        )
        is None
    )

    result, _ = abbreviations.expand(context("man8"))
    assert result.text.endswith(" 8")
    result, _ = abbreviations.expand(context("man9"))
    assert result.text.endswith(" 9")

    result, _ = abbreviations.expand(context("pkill"))
    expected = "pkill -9 -ilf" if platform.system() == "Darwin" else "pkill -9 -if"
    assert result.text == expected

    result, _ = abbreviations.expand(context("pkillu"))
    expected = (
        "pkill -9 -U $USER -ilf"
        if platform.system() == "Darwin"
        else "pkill -9 -U $USER -if"
    )
    assert result.text == expected

    result, _ = abbreviations.expand(context("kill9"))
    assert result.text == "kill -9"
    assert abbreviations.expand(context("pkill9")) is None
    assert abbreviations.expand(context("pkill9u")) is None

    matches = abbreviations.applicable(context("tail42"))
    assert len(matches) == 1
    assert callable(matches[0].replacement)


def test_repo_root_command_substitutions_are_not_quoted_for_xonsh():
    abbreviations = registry()

    for trigger, command in (
        ("cdr", "cd"),
        ("orr", "open"),
        ("cr", "code"),
        ("cir", "code-insiders"),
        ("csr", "cursor"),
    ):
        result, _ = abbreviations.expand(context(trigger))
        assert result.text == f"{command} $(_repo_root)"


def test_safe_function_alias_delegates_to_interactive_fish(monkeypatch):
    calls = []

    def fake_command(name, args, **kwargs):
        calls.append((name, tuple(args), kwargs))
        return 4

    monkeypatch.setattr("wes_fish_bridge.fish_function_stream_tty", fake_command)
    alias = fish_function_stream_tty_invoke("which_versions")

    assert alias(["python"], stdin="in", stdout="out", stderr="err") == 4
    assert calls == [
        (
            "which_versions",
            ("python",),
            {"stdin": "in"},
        )
    ]


def test_current_shell_function_alias_fails_loudly():
    alias = unsupported_fish_alias("cd2", "changes the current shell directory")

    try:
        alias(["somewhere"])
    except UnsupportedFishFunctionError as error:
        assert "cd2" in str(error)
        assert "native Xonsh migration" in str(error)
    else:
        raise AssertionError("current-shell Fish function unexpectedly ran")


def test_all_split_rc_files_load_together():
    rc_files = [REPO_ROOT / ".config/xonsh/rc.d/abbreviations.xsh"]
    rc_files.extend(
        REPO_ROOT / f".config/xonsh/rc.d/{name}"
        for name in (
            "cloud-ai.py",
            "kubernetes.xsh",
            "media.py",
            "misc-specific.py",
            "packages-hardware.xsh",
            "processes.py",
            "system-services.py",
        )
    )
    command = "; ".join(f"source {path}" for path in rc_files)
    command += (
        "; print(sum(not item.internal "
        "for item in wes_abbreviations.XONSH_ABBREVIATIONS.abbreviations))"
    )

    completed = subprocess.run(
        ["xonsh", "--no-rc", "-c", command], capture_output=True, text=True
    )

    assert completed.returncode == 0, completed.stderr
    dynamic_filetype_count = len(FILETYPE_GLOBS) * 4
    assert int(completed.stdout.strip()) >= len(registry().abbreviations) + dynamic_filetype_count


def test_fish_help_reminder_and_independent_source_views(monkeypatch):
    registry = reset_registry()
    aliases = {}
    wrap_fish_functions(aliases, ["which_versions"])
    result, _ = registry.expand(context("which_versions??"))
    assert result.text == "_fish_help which_versions"
    assert registry.expand(context("??which_versions")) is None
    calls = []
    monkeypatch.setattr(
        "wes_fish_bridge.fish_function_capture_stdout",
        lambda *args, **kwargs: calls.append((args, kwargs)) or "function which_versions; end",
    )
    output = io.StringIO()
    assert aliases["_fish_help"](["which_versions"], stdout=output) is None
    assert "Xonsh wrapper: which_versions" in output.getvalue()
    assert "def invoke" in output.getvalue()
    assert "Fish implementation: which_versions" in output.getvalue()
    assert calls[0][0] == ("functions", "--color", "never", "which_versions")
    del aliases["which_versions"]
    assert aliases["_fish_help"](["which_versions"], stdout=output) is None
    assert "Source unavailable" in output.getvalue()
    assert len(calls) == 2


def test_fish_help_colors_last_pipeline_command_including_redirects(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("NO_COLOR", raising=False)
    reset_registry()
    aliases = {}
    wrap_fish_functions(aliases, ["which_versions"])
    calls = []
    monkeypatch.setattr(
        "wes_fish_bridge.fish_function_capture_stdout",
        lambda *args, **kwargs: calls.append(args) or "function which_versions; end",
    )
    for last, redirect, colored in [(True, None, True), (False, None, False), (True, "file", True)]:
        output = io.StringIO()
        aliases["_fish_help"](
            ["which_versions"], stdout=output,
            spec=SimpleNamespace(last_in_pipeline=last, stdout=redirect),
        )
        assert ("\x1b[" in output.getvalue()) == colored
        assert calls[-1] == ("functions", "--color", "never", "which_versions")

from test_support import REPO_ROOT

import os
import subprocess

from wes_diff import (  # noqa: E402
    ProcessSubstitutionFiles,
    command_output_files,
    copied_patch_sides,
    diff_expansion,
    last_commands,
    quote_for_xonsh_subproc,
    restore_quoted_newline_escapes,
    sanitize_icdiff_label,
    strip_subproc_quote_padding,
)


def test_command_outputs_exist_for_the_duration_and_are_removed_afterward():
    paths = []

    def write(command, path):
        path.write_text(f"output from {command}\n")

    with command_output_files(("first", "second"), write) as current_paths:
        paths = list(current_paths)
        assert [path.read_text() for path in paths] == [
            "output from first\n",
            "output from second\n",
        ]

    assert all(not path.exists() for path in paths)


def test_command_output_files_cleans_up_when_execution_fails():
    paths = []

    def fail(_command, path):
        paths.append(path)
        raise RuntimeError("boom")

    try:
        with command_output_files(("first",), fail):
            pass
    except RuntimeError:
        pass

    assert paths and all(not path.exists() for path in paths)


def test_last_commands_ignores_blank_entries_and_preserves_oldest_first():
    assert last_commands(["old", "", "new", "   "], count=2) == ("old", "new")


def test_last_commands_removes_one_history_record_newline():
    assert last_commands(["false\n", "true\n"]) == ("false", "true")
    assert last_commands(["printf 'one\ntwo'\n"]) == ("printf 'one\ntwo'",)


def test_diff_expansions_quote_each_whole_command():
    history = ["echo 'old value'", "printf '%s\\n' new"]

    assert diff_expansion(history) == (
        'diff_two_commands "echo \'old value\'" "printf \'%s\\\\n\' new"'
    )
    assert diff_expansion(history, suffix=" | sort -h").endswith(
        '"printf \'%s\\\\n\' new | sort -h"'
    )


def test_quote_for_xonsh_subproc_round_trips_tricky_commands():
    # xonsh's subprocess parser cannot handle shlex.quote's adjacent-quote
    # dance, so expansion uses triple quotes with escape rules instead.
    commands = [
        "echo 'foo'",
        'echo "dq"',
        'echo "dq\\" tail"',
        "echo 'it\\'s'",
        "printf 'x\\ny'",
        "echo a\\b",
        "echo $HOME",
        "echo `whoami`",
        'echo """x"""',
        "echo '''y'''",
        "echo 'unbalanced",
        'echo "unbalanced"',
    ]
    for command in commands:
        quoted = quote_for_xonsh_subproc(command)
        # The alias receives the unquoted command after xonsh parses the
        # expansion line; simulate that by stripping the wrapping quotes and
        # the trailing space added when the command ends with a quote char.
        assert quoted[0] == quoted[-1]
        body = quoted[1:-1]
        if body.endswith(" "):
            body = body[:-1]
        # Undo the escape rules: quote doubled, backslashes doubled.
        restored = body.replace("\\" + quoted[0], quoted[0]).replace("\\\\", "\\")
        assert restored == command


def test_diff_expansion_parses_as_xonsh_subproc_code():
    # Regression: two adjacent shlex.quote'd strings broke xonsh's
    # subprocess parser ("SyntaxError: code: 'echo '").
    from xonsh.built_ins import XSH

    expansion = diff_expansion(["echo 'foobar'", "echo 'foo'"])
    tree = XSH.execer.parse(expansion, ctx=set(XSH.ctx), mode="exec")
    assert tree is not None


def test_strip_subproc_quote_padding_removes_only_trailing_space():
    assert strip_subproc_quote_padding('echo "dq" ') == 'echo "dq"'
    assert strip_subproc_quote_padding("echo 'foo'") == "echo 'foo'"
    assert strip_subproc_quote_padding("echo spaced ") == "echo spaced"


def test_diff_expansion_requires_two_commands():
    assert diff_expansion(["only one"]) is None


def test_icdiff_labels_do_not_interpolate_braces():
    assert sanitize_icdiff_label("awk '{print $1}'") == "awk '_print $1_'"


def test_quoted_newlines_survive_command_source_round_trip():
    command = 'echo "1\n2\n3"\nprintf done'

    assert restore_quoted_newline_escapes(command) == (
        'echo "1\\n2\\n3"\nprintf done'
    )
    assert sanitize_icdiff_label(command) == 'echo "1\\n2\\n3"\\nprintf done'


def test_pipeline_process_substitution_lives_until_postcommand_cleanup(tmp_path):
    substitutions = ProcessSubstitutionFiles()
    source = (tmp_path / "source").open("wb+")
    source.write(b"hello from stdin\n")
    source.seek(0)

    path = substitutions.from_stream(source)
    assert path.read_bytes() == b"hello from stdin\n"

    substitutions.cleanup()
    assert not path.exists()
    assert substitutions.paths == []


def test_copied_patch_sides_preserve_context_for_visual_diffing():
    patch = " context\n-old\n+new\n more context\n"
    assert copied_patch_sides(patch) == (
        " context\n+new\n more context\n",
        " context\n-old\n more context\n",
    )


def test_diff_rc_uses_xonsh_ptk_event_signature_and_live_command_cache():
    rc = REPO_ROOT / ".config/xonsh/rc.d/diff-specific.py"
    abbreviations = REPO_ROOT / ".config/xonsh/rc.d/abbreviations.xsh"
    command = (
        f"source {abbreviations}; source {rc}; "
        "from prompt_toolkit.key_binding import KeyBindings; "
        "events.on_ptk_create.fire(bindings=KeyBindings()); "
        "assert XSH.commands_cache.locate_binary('icdiff'); "
        "icdiff --version"
    )
    completed = subprocess.run(
        ["xonsh", "--no-rc", "-c", command], capture_output=True, text=True
    )

    assert completed.returncode == 0, completed.stderr
    assert "AttributeError" not in completed.stderr


def test_wes_diff_help_shortcuts():
    rc = REPO_ROOT / ".config/xonsh/rc.d/diff-specific.py"
    command = (
        f"source {rc}; "
        "from wes_abbreviations import XONSH_ABBREVIATIONS; "
        "shortcuts = {entry.trigger: entry.replacement for entry in XONSH_ABBREVIATIONS.abbreviations "
        "if entry.trigger in ('wdh', 'wde')}; "
        "assert shortcuts == {'wdh': 'wes-diff --help', 'wde': 'wes-diff --examples'}"
    )
    completed = subprocess.run(
        ["xonsh", "--no-rc", "-c", command], capture_output=True, text=True
    )

    assert completed.returncode == 0, completed.stderr


def test_diff_command_capture_keeps_output_from_nonzero_command(tmp_path):
    rc = REPO_ROOT / ".config/xonsh/rc.d/diff-specific.py"
    abbreviations = REPO_ROOT / ".config/xonsh/rc.d/abbreviations.xsh"
    output = tmp_path / "failed-command-output"
    command = (
        f"source {abbreviations}; source {rc}; "
        f"path = p'{output}'; "
        "_write_xonsh_command_output("
        "\"sh -c 'printf failed-output; exit 2'\", path); "
        "assert path.read_text() == 'failed-output'; "
        "assert $XONSH_SUBPROC_RAISE_ERROR is True; true"
    )
    completed = subprocess.run(
        ["xonsh", "--no-rc", "-c", command], capture_output=True, text=True
    )

    assert completed.returncode == 0, completed.stderr
    assert "CalledProcessError" not in completed.stderr


def test_diff_command_capture_removes_one_final_newline(tmp_path):
    rc = REPO_ROOT / ".config/xonsh/rc.d/diff-specific.py"
    abbreviations = REPO_ROOT / ".config/xonsh/rc.d/abbreviations.xsh"
    output = tmp_path / "normalized-output"
    command = (
        f"source {abbreviations}; source {rc}; "
        f"path = p'{output}'; "
        "_write_xonsh_command_output("
        "\"sh -c 'echo first; echo \\\"second  \\\"; echo'\", path); "
        "assert path.read_text() == 'first\\nsecond  \\n'"
    )
    completed = subprocess.run(
        ["xonsh", "--no-rc", "-c", command], capture_output=True, text=True
    )

    assert completed.returncode == 0, completed.stderr


def test_diff_two_commands_passes_labeled_outputs_to_wes(tmp_path):
    executable = tmp_path / "wes-diff"
    executable.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$1" "$4" "$5"\n'
        'printf "before=%s\\nafter=%s\\n" "$(cat "$6")" "$(cat "$7")"\n'
    )
    executable.chmod(0o755)
    lib = REPO_ROOT / ".config/xonsh/lib"
    env = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", "PYTHONPATH": str(lib)}
    rc = REPO_ROOT / ".config/xonsh/rc.d/diff-specific.py"
    abbrevs = REPO_ROOT / ".config/xonsh/rc.d/abbreviations.xsh"
    completed = subprocess.run(
        ["xonsh", "--no-rc", "-c", f"source {abbrevs}; source {rc}; diff_two_commands 'printf old' 'printf new'"],
        env=env, capture_output=True, text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.splitlines() == [
        "--side-by-side", "--label-before=printf old", "--label-after=printf new", "before=old", "after=new",
    ]

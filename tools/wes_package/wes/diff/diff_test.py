from pathlib import Path
import re
from subprocess import CompletedProcess, run
import sys
from types import SimpleNamespace

import pytest
import yaml

from wes.diff import render_patch
from wes.diff.__main__ import main
from wes.diff.catalog import BUILTIN_CASES


def test_examples_are_available_with_and_without_the_option_reference(capsys):
    assert main(["--examples"]) == 0
    examples = capsys.readouterr().out
    assert examples.startswith("Wes diff examples")
    assert "usage:" not in examples and "Save and replay cases" in examples
    assert "Git integration examples" in examples
    assert "git log --patch A..B" in examples and "git diff A B" in examples

    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])
    assert exit_info.value.code == 0
    help_text = capsys.readouterr().out
    assert help_text.endswith(examples)
    assert "--compare-case-viewers" in help_text and "--replay-all" not in help_text


def test_examples_highlight_xonsh_commands_and_comments_only(capsys, monkeypatch):
    from wes.syntax import highlighting

    def highlight_source(source, language):
        assert language == "xonsh"
        assert "git log --patch A..B" in source
        assert "# one older commit" in source
        assert "A patch per commit" not in source
        return SimpleNamespace(ansi=lambda: "".join(
            f"\x1b[32m{line}\x1b[0m\n" for line in source.removesuffix("\n").split("\n")
        ))

    monkeypatch.setattr(highlighting, "highlight_source", highlight_source)
    assert main(["--examples", "--color", "never"]) == 0
    plain = capsys.readouterr().out
    assert main(["--examples", "--color", "always"]) == 0
    colored = capsys.readouterr().out
    assert "\x1b[32mgit log --patch A..B\x1b[0m" in colored
    assert re.sub(r"\x1b\[[\d;]*m", "", colored) == plain

    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    with pytest.raises(SystemExit):
        main(["--help"])
    assert capsys.readouterr().out.endswith(colored)


@pytest.mark.parametrize("case_file", sorted(BUILTIN_CASES.glob("*/case.yaml")), ids=lambda path: path.parent.name)
def test_builtin_cases(case_file, capsysbinary):
    from wes.syntax import load_palette

    case = case_file.parent
    patch = (case / "input.patch").read_bytes()
    notes = yaml.safe_load(case_file.read_text())
    assert notes["tool"] and notes["command"] and notes["problem"]
    assert main(["--replay", case.name, "--cases-dir", str(BUILTIN_CASES), "--color", "never"]) == 0
    assert capsysbinary.readouterr().out == patch

    rendered = render_patch(patch)
    assert re.sub(rb"\x1b\[[\d;]*m", b"", rendered) == patch
    if rendered == patch:
        pytest.skip("Neovim diff highlighting unavailable")
    colors = load_palette()
    roles = {"diff.hunk": "diff_hunk", "diff.minus": "diff_delete", "diff.plus": "diff_add"}
    for capture, snippet in notes.get("check", {}).items():
        color = bytes.fromhex(colors[roles[capture]][1:])
        red, green, blue = color
        assert f"\x1b[38;2;{red};{green};{blue}m{snippet}".encode() in rendered


def test_capture_preserves_patch_and_records_repro(tmp_path, capsysbinary, monkeypatch):
    patch = b"--- a/test\r\n+++ b/test\r\n@@ -1 +1 @@\r\n-x\r\n+y"
    source = tmp_path / "input.patch"
    source.write_bytes(patch)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    args = [
        "--capture", "dropped-line-ending", "--tool", "delta", "--command", "git diff | delta",
        "--problem", "Line ending changed.", "--expect", "Preserve the bytes.", str(source),
    ]
    assert main(args) == 0
    saved = Path(capsysbinary.readouterr().out.decode().strip())
    assert saved == tmp_path / "state" / "wes" / "diff" / "cases" / "dropped-line-ending"
    assert (saved / "input.patch").read_bytes() == patch
    assert yaml.safe_load((saved / "case.yaml").read_text()) == {
        "tool": "delta", "command": "git diff | delta",
        "problem": "Line ending changed.", "expect": "Preserve the bytes.",
    }
    source.write_bytes(b"replacement")
    assert main(args) == 2
    assert b"already exists" in capsysbinary.readouterr().err
    assert main(["--replay", saved.name, "--color", "never"]) == 0
    assert capsysbinary.readouterr().out == patch


@pytest.mark.parametrize("flag", ["--compare-case-viewers", "--replay-all"])
def test_compare_case_viewers_renders_the_patch_and_saved_hunks(tmp_path, capsysbinary, monkeypatch, flag):
    from wes.diff import comparison

    case = tmp_path / "demo"
    case.mkdir()
    patch = (b"--- a/demo\n+++ b/demo\n@@ -3 +5 @@ first\n-old\n+new\n"
             b"@@ -20 +22 @@ second\n-x\n+y\n\\ No newline at end of file\n")
    (case / "input.patch").write_bytes(patch)
    excerpts = []

    def run(command, **kwargs):
        if command[0] == "/test/delta":
            assert kwargs["input"] == patch
            assert "--side-by-side" in command and "--width=80" in command
            return CompletedProcess(command, 0, b"\x1b[32mDelta output\x1b[0m\n", b"")
        assert command[0] == "/test/icdiff"
        assert "--whole-file" in command and "--cols=80" in command
        excerpts.append(tuple(path.read_bytes() for path in command[-2:]))
        return CompletedProcess(command, 1, b"icdiff output\n", b"")

    monkeypatch.setattr(comparison.shutil, "which", lambda name: f"/test/{name}")
    monkeypatch.setattr(comparison.subprocess, "run", run)
    assert main([flag, "demo", "--cases-dir", str(tmp_path), "--width", "80", "--color", "never"]) == 0
    output = capsysbinary.readouterr().out
    wes, delta, icdiff = output.split(("─" * 80).encode())
    assert wes.startswith(b"=== Wes ===\n") and b"@@ first" in wes
    assert delta.strip() == b"=== Delta ===\nDelta output"
    assert icdiff.strip().startswith(b"=== icdiff (patch hunks) ===\n") and icdiff.count(b"icdiff output") == 2
    assert excerpts == [(b"old\n", b"new\n"), (b"x\n", b"y")]


def test_compare_paths_obeys_diff_exit_status(tmp_path, capsysbinary):
    before = tmp_path / "old file"
    after = tmp_path / "new file"
    before.write_bytes(b"old")
    after.write_bytes(b"new\n")
    assert main(["--color", "never", "--algorithm", "histogram", str(before), str(after)]) == 1
    assert b"-old\n\\ No newline at end of file\n+new\n" in capsysbinary.readouterr().out
    assert main([str(before), str(before)]) == 0
    assert capsysbinary.readouterr().out == b""
    assert main([str(before), str(tmp_path / "missing")]) == 2
    assert capsysbinary.readouterr().err.startswith(b"wes-diff:")


def test_staged_uses_index_and_accepts_path_filters(tmp_path, capsysbinary, monkeypatch):
    monkeypatch.chdir(tmp_path)
    run(["git", "init", "-q"], check=True)
    for name in ("first file", "second"):
        Path(name).write_text(f"staged {name}\n")
    run(["git", "add", "--", "first file", "second"], check=True)
    Path("first file").write_text("unstaged edit\n")

    assert main(["--staged", "--color", "never"]) == 0
    patch = capsysbinary.readouterr().out
    assert b"+staged first file\n" in patch and b"+staged second\n" in patch
    assert b"unstaged edit" not in patch
    assert main(["--staged", "--color", "never", "--algorithm", "histogram", "--",
                 "first file", "absent", "also absent"]) == 0
    filtered = capsysbinary.readouterr().out
    assert b"+staged first file\n" in filtered and b"+staged second\n" not in filtered

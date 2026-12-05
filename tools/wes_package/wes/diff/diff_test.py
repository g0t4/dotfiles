from pathlib import Path
import re

import pytest
import yaml

from wes.diff import render_patch
from wes.diff.__main__ import main
from wes.diff.catalog import BUILTIN_CASES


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

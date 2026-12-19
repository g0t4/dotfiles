import json
import re

import pytest

from wes.diff.__main__ import main
from wes.diff.structured import analyze_patch
from wes.syntax import load_palette


PATCH = '''--- a/demo.py
+++ b/demo.py
@@ -1,2 +1,2 @@
 def icon():
-\treturn "🍎 red"
+\treturn "🍎 green"
\\ No newline at end of file
'''


def test_json_exposes_both_passes_and_original_unicode_offsets(tmp_path, capsysbinary):
    path = tmp_path / "change.patch"
    path.write_text(PATCH)
    assert main(["--json", "--color", "always", str(path)]) == 0
    result = json.loads(capsysbinary.readouterr().out)
    assert result["version"] == 1 and result["settings"]["algorithm"] is None
    patch, = result["patches"]
    assert patch["patch"] == PATCH
    hunk, = patch["hunks"]
    assert hunk["old_path"] == hunk["new_path"] == "demo.py"
    assert [(r["old"], r["new"]) for r in hunk["git_rows"]] == [(1, 1), (2, None), (None, 2)]
    same, edit = hunk["aligned"]
    assert same["kind"] == "equal" and edit["kind"] == "replace"
    assert edit["new"]["no_newline"] and not edit["old"]["no_newline"]
    for key, word in [("old", "red"), ("new", "green")]:
        line = edit[key]
        (start, end), = line["word_spans"]
        assert line["text"][start:end] == word
        assert PATCH.splitlines()[line["patch_row"]][1:] == line["text"]
        keyword, = (s for s in line["syntax"] if s["token"] == "Token.Keyword")
        assert line["text"][keyword["start"]:keyword["end"]] == "return"
        assert keyword["color"] == load_palette()["keyword"]


def test_json_paths_and_empty_input(tmp_path, capsysbinary):
    paths = [tmp_path / name for name in ("before.py", "after.py")]
    for i, path in enumerate(paths):
        path.write_text(f"n = {i}\n")
    assert main(["--json", "--algorithm", "histogram", "--no-syntax", "--no-word-diff",
                 *map(str, paths)]) == 1
    result = json.loads(capsysbinary.readouterr().out)
    assert result["settings"]["algorithm"] == "histogram"
    line = result["patches"][0]["hunks"][0]["aligned"][0]["new"]
    assert line["syntax"] is None and not line["word_spans"]
    assert main(["--json", str(paths[0]), str(paths[0])]) == 0
    assert json.loads(capsysbinary.readouterr().out)["patches"][0]["hunks"] == []


def test_added_deleted_unknown_and_binary():
    text = ("--- /dev/null\n+++ b/a.py\n@@ -0,0 +1 @@\n+print(1)\n"
            "--- a/a.unknown123\n+++ /dev/null\n@@ -1 +0,0 @@\n-old\n"
            "Binary files a/img and b/img differ\n")
    result = analyze_patch(text.encode())
    assert result["patch"] == text
    add, delete = [h["aligned"][0] for h in result["hunks"]]
    assert add["kind"] == "insert" and add["old"] is None and add["new"]["syntax"]
    assert delete["kind"] == "delete" and delete["new"] is None and delete["old"]["syntax"] == []


@pytest.mark.parametrize("mode", [[], ["-y"]])
def test_syntax_keeps_keyword_colors_word_background_and_plain_output(tmp_path, capsysbinary, mode):
    path = tmp_path / "demo.patch"
    path.write_text(PATCH.replace("\t", "    "))
    args = [*mode, "--width", "100", str(path)]
    assert main(["--syntax", "--color", "always", *args]) == 0
    colored = capsysbinary.readouterr().out
    rgb = ";".join(map(str, bytes.fromhex(load_palette()["keyword"][1:])))
    assert f"38;2;{rgb}mreturn".encode() in colored
    assert b"48;2;" in colored
    if not mode:
        assert re.sub(rb"\x1b\[[0-9;]*m", b"", colored) == path.read_bytes()
    assert main(["--syntax", "--color", "never", *args]) == 0
    plain = capsysbinary.readouterr().out
    assert main(["--color", "never", *args]) == 0
    assert plain == capsysbinary.readouterr().out

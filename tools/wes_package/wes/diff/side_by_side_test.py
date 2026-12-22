import re

import pytest
from rich.cells import cell_len
import yaml

from wes.diff.catalog import BUILTIN_CASES
from wes.diff.side_by_side import Hunk, aligned_lines, patch_sections, render_side_by_side, word_spans


@pytest.mark.parametrize("case_path", sorted(BUILTIN_CASES.glob("*/case.yaml")), ids=lambda path: path.parent.name)
def test_catalog_side_by_side(case_path):
    patch = (case_path.parent / "input.patch").read_bytes()
    notes = yaml.safe_load(case_path.read_text())
    columns = render_side_by_side(patch, width=41, colored=False).decode().splitlines()
    assert any(" │ " in line for line in columns)
    assert all(cell_len(line) <= 41 for line in columns)
    rows = [line for line in columns if line.startswith("    │ ")]
    assert rows
    assert {6 + cell_len(line[6:].split(" │ ", 1)[0]) for line in rows} == {22}
    if "side_by_side" not in notes:
        return

    pairs = [pair for section in patch_sections(patch.decode())
             if isinstance(section, Hunk) for pair in aligned_lines(section)]
    actual = {"indent_pairs": 0, "only_old": [], "only_new": [], "unrelated_pairs": 0}
    paired_edits = []
    for old, new in pairs:
        if old is None:
            actual["only_new"].append(new.text)
        elif new is None:
            actual["only_old"].append(old.text)
        elif old.text != new.text:
            role = "indent_pairs" if old.text.lstrip(" \t") == new.text.lstrip(" \t") else "unrelated_pairs"
            actual[role] += 1
            if role == "unrelated_pairs":
                paired_edits.append([old.text, new.text])
    assert actual == notes["side_by_side"]
    if "paired_edits" in notes:
        assert paired_edits == notes["paired_edits"]


def test_generated_abbreviations_align_by_name():
    patch = (BUILTIN_CASES / "generated-abbreviation-offsets" / "input.patch").read_text()
    pairs = [pair for section in patch_sections(patch)
             if isinstance(section, Hunk) for pair in aligned_lines(section)]
    for name in ("gdlcu", "gd_stat", "grb", "ggf"):
        prefix = f"    abbr('{name}',"
        _, new = next((old, new) for old, new in pairs if old and old.text.startswith(prefix))
        assert new is not None and new.text.startswith(prefix), name


def test_word_diff_uses_backgrounds_without_changing_text(monkeypatch):
    from wes.syntax import load_palette

    monkeypatch.setenv("NO_COLOR", "1")  # Explicit color must still work.
    patch = (BUILTIN_CASES / "show-spaces" / "input.patch").read_bytes()
    words = render_side_by_side(patch, width=90)
    whole_lines = render_side_by_side(patch, width=90, word_diff=False)
    color = bytes.fromhex(load_palette()["diff_text_bg"][1:])
    background = b"48;2;" + b";".join(str(channel).encode() for channel in color)
    assert background in words
    assert background not in whole_lines
    sgr = re.compile(rb"\x1b\[[\d;]*m")
    assert sgr.sub(b"", words) == sgr.sub(b"", whole_lines)


def test_hunk_counts_distinguish_file_headers_from_changed_text():
    patch = "--- old\n+++ new\n@@ -3 +4 @@\n--- actual content\n+++ actual content\n\\ No newline at end of file\n"
    *headers, hunk = patch_sections(patch)
    assert headers == ["--- old", "+++ new"]
    assert (hunk.old[0].number, hunk.old[0].text, hunk.old[0].no_newline) == (3, "-- actual content", False)
    assert (hunk.new[0].number, hunk.new[0].text, hunk.new[0].no_newline) == (4, "++ actual content", True)


def test_same_path_header_shows_one_filename_and_keeps_mode_change():
    patch = (b'diff --git a/a file b/a file\nold mode 100644\nnew mode 100755\nindex 123..456\n'
             b'--- a/a file\t\n+++ b/a file\t\n@@ -1 +1 @@\n-old\n+new\n')
    rows = render_side_by_side(patch, width=80, colored=False).decode().splitlines()
    assert rows[:-1] == ["  a file", "  old mode 100644", "  new mode 100755", "    @@"]


def test_file_headings_group_with_the_first_hunk():
    patch = (b"--- a/first\n+++ b/first\n@@ -1 +1 @@ begin\n-old\n+new\n"
             b"@@ -5 +5 @@ later\n-old\n+new\n"
             b"--- a/second\n+++ b/second\n@@ -2 +2 @@ begin\n-old\n+new\n")
    rows = render_side_by_side(patch, width=80, colored=False).decode().splitlines()
    assert [row for row in rows if not row.startswith("    │ ")] == [
        "  first", "    @@ begin", "", "    @@ later", "", "  second", "    @@ begin",
    ]


@pytest.mark.parametrize("score", [100, 78])
def test_rename_header_uses_git_similarity_and_palette(score):
    from wes.syntax import load_palette

    patch = (f'diff --git a/before name b/after name\nsimilarity index {score}%\n'
             'rename from before name\nrename to after name\n')
    if score < 100:
        patch += 'index 123..456 100644\n--- a/before name\t\n+++ b/after name\t\n@@ -1 +1 @@\n-old\n+new\n'
    # A pure rename can come directly before another file, with no hunk to separate them.
    patch += 'diff --git "a/other\\tfile" "b/other\\tfile"\nold mode 100644\nnew mode 100755\n'
    rendered = render_side_by_side(patch.encode(), width=90).decode()
    red, green, blue = bytes.fromhex(load_palette()["diff_rename"][1:])
    assert rendered.startswith(f"\x1b[38;2;{red};{green};{blue}m  Renamed before name → after name ({score}% similar)\x1b[0m\n")
    rows = re.sub(r"\x1b\[[\d;]*m", "", rendered).splitlines()
    assert rows[-4:] == ["", '  "other\\tfile"', "  old mode 100644", "  new mode 100755"]
    assert len(rows) == (5 if score == 100 else 7)


@pytest.mark.parametrize("old, new, expected", [
    ("a/before", "b/after", "before → after"),
    ("/dev/null", "b/new file", "Added new file"),
    ("a/old file", "/dev/null", "Deleted old file"),
])
def test_file_heading_distinguishes_comparisons_from_additions_and_deletions(old, new, expected):
    patch = f"--- {old}\n+++ {new}\n".encode()
    assert render_side_by_side(patch, width=80, colored=False).decode() == f"  {expected}\n"


def test_file_heading_uses_comparison_labels():
    patch = b"--- a/before\n+++ b/after\n"
    rendered = render_side_by_side(patch, width=80, colored=False, labels=("first command", "second command"))
    assert rendered.decode() == "  first command → second command\n"


def test_binary_deletion_heading_uses_file_mode_when_path_pair_is_absent():
    patch = (b"diff --git a/image.png b/image.png\ndeleted file mode 100644\n"
             b"index 123..000\nBinary files a/image.png and /dev/null differ\n")
    rows = render_side_by_side(patch, width=80, colored=False).decode().splitlines()
    assert rows == ["  Deleted image.png", "  deleted file mode 100644", "  Binary files a/image.png and /dev/null differ"]


def test_row_markers_precede_right_aligned_numbers_and_literal_signs():
    patch = b"@@ -9,2 +99,2 @@\n context\n-- literal minus\n++ literal plus\n"
    _, context, changed = render_side_by_side(patch, width=80, colored=False).decode().splitlines()
    assert [pane.rstrip() for pane in context[4:].split(" │ ")] == ["│     9 context", "   99 context"]
    assert [pane.rstrip() for pane in changed[4:].split(" │ ")] == ["│ -  10 - literal minus", "+ 100 + literal plus"]


def test_colored_rails_replace_signs_even_on_wrapped_rows():
    from wes.syntax import load_palette

    patch = b"@@ -9,2 +99 @@\n context\n-- literal minus and a long continuation\n"
    _, context, *changed = render_side_by_side(patch, width=41).decode().splitlines()
    palette = load_palette()
    red, green, blue = bytes.fromhex(palette["diff_delete"][1:])
    deleted_rail = f"\x1b[38;2;{red};{green};{blue}m    │ "
    red, green, blue = bytes.fromhex(palette["comment"][1:])
    neutral = f"\x1b[38;2;{red};{green};{blue}m"
    assert context.startswith(neutral + "    │ ")
    assert len(changed) > 1
    assert all(row.startswith(deleted_rail) and neutral + "   │ " in row for row in changed)
    first = re.sub(r"\x1b\[[\d;]*m", "", changed[0])
    assert first.startswith("    │ 10 - literal")


def test_added_rail_uses_addition_color():
    from wes.syntax import load_palette

    patch = b"@@ -0,0 +1 @@\n++ literal plus\n"
    _, row = render_side_by_side(patch, width=60).decode().splitlines()
    red, green, blue = bytes.fromhex(load_palette()["diff_add"][1:])
    assert f"\x1b[38;2;{red};{green};{blue}m   │ " in row
    assert re.sub(r"\x1b\[[\d;]*m", "", row).endswith("   │ 1 + literal plus")


def test_side_by_side_hunk_header_shows_only_the_symbol():
    from wes.syntax import load_palette

    header = "@@ -15 +18,0 @@ def render_side_by_side("
    rendered = render_side_by_side((header + "\n").encode(), width=80)
    red, green, blue = bytes.fromhex(load_palette()["diff_hunk"][1:])
    assert rendered == f"\x1b[38;2;{red};{green};{blue}m    @@ def render_side_by_side(\x1b[0m\n".encode()


def test_shifted_logic_edit_has_separate_word_and_whitespace_spans():
    from wes.syntax import load_palette

    patch = (BUILTIN_CASES / "indent-extract-with-edits" / "input.patch").read_bytes()
    row = next(line for line in render_side_by_side(patch, width=180).splitlines() if b"len(positional)" in line)
    palette = load_palette()
    for role, operator in (("diff_delete", b">="), ("diff_add", b">")):
        color = bytes.fromhex(palette[role][1:])
        foreground = b"38;2;" + b";".join(str(channel).encode() for channel in color)
        assert re.search(rb"\x1b\[" + foreground + rb";48;2;[\d;]+m" + operator + rb"\x1b", row)
    assert re.search(rb"\x1b\[38;2;[\d;]+;48;2;[\d;]+m {4}\x1b", row)


@pytest.mark.parametrize("marker, header, populated", [
    ("+", "@@ -0,0 +1,2 @@", 1),
    ("-", "@@ -1,2 +0,0 @@", 0),
])
def test_one_sided_file_keeps_the_other_gutter_empty(marker, header, populated):
    # Adapted from Delta's fitting one-sided line tests. The second line
    # exactly fills the 14 content cells in an 18-cell pane.
    patch = f"{header}\n{marker}one\n{marker}12345678901234\n".encode()
    rows = render_side_by_side(patch, width=45, colored=False).decode().splitlines()[1:]
    assert len(rows) == 2
    for index, (row, content) in enumerate(zip(rows, ("one", "12345678901234")), start=1):
        panes = row.removeprefix("    │ ").split(" │ ")
        assert panes[populated].rstrip() == f"{marker} {index} {content}"
        assert not panes[1 - populated].strip()


@pytest.mark.parametrize("heading", ["abcdef123 Yesterday Update example", "commit abcdef1234567890"])
def test_log_headings_group_commits_with_their_first_file(heading):
    file_patch = (
        "diff --git a/example.py b/example.py\n"
        "--- a/example.py\n+++ b/example.py\n@@ -1 +1 @@ example\n-old\n+new\n"
    )
    patch = f"{heading}\n\n{file_patch}123456abc Earlier change\n\n{file_patch}"
    rows = render_side_by_side(patch.encode(), width=80, colored=False).decode().splitlines()

    assert [row for row in rows if not row.startswith("    │ ")] == [
        heading, "  example.py", "    @@ example", "",
        "123456abc Earlier change", "  example.py", "    @@ example",
    ]


@pytest.mark.parametrize("columns", [False, True])
@pytest.mark.parametrize("syntax", [False, True])
def test_line_tint_and_context_dimming_are_independent(tmp_path, capsysbinary, monkeypatch, columns, syntax):
    from wes.diff.__main__ import main
    from wes.syntax import load_palette

    monkeypatch.setattr("wes.diff.render_patch", lambda patch: patch)
    patch = tmp_path / "example.patch"
    patch.write_text("""--- a/demo.py
+++ b/demo.py
@@ -1,5 +1,5 @@
 def run():
-    before()
     same()
+    after()
     other()
-    return 1
+    return 2
""")
    args = [str(patch), "--width", "100"]
    if columns:
        args.append("-y")
    if syntax:
        args.extend(["--syntax", "--no-changed-bg", "--no-dim-context", "--no-dim-unchanged"])

    def render(*flags, color="always"):
        assert main([*args, "--color", color, *flags]) == 0
        return capsysbinary.readouterr().out.decode().splitlines()

    plain = render(color="never")
    assert render("--dim-context", "--line-bg", color="never") == plain
    word_bg = "48;2;" + ";".join(map(str, bytes.fromhex(load_palette()["diff_text_bg"][1:])))
    for flags in [(), ("--line-bg",), ("--dim-context",), ("--line-bg", "--dim-context")]:
        rows = render(*flags)
        context = next(row for row in rows if "same" in row)
        assert ("\x1b[2;" in context) == ("--dim-context" in flags)
        assert "48;2;" not in context
        for term in ("before", "after"):
            row = next(row for row in rows if term in row)
            assert ("48;2;" in row) == ("--line-bg" in flags)
            assert "\x1b[2;" not in row
        if columns or syntax or "--line-bg" in flags:
            assert all(word_bg in row for row in rows if "return" in row)


@pytest.mark.parametrize("columns", [False, True])
@pytest.mark.parametrize("syntax", [False, True])
def test_dim_unchanged_only_dims_shared_parts_of_paired_edits(columns, syntax, capsys, monkeypatch):
    from rich.console import Console
    from rich.text import Text
    from wes.diff.__main__ import main

    monkeypatch.setattr("wes.diff.render_patch", lambda patch: patch)
    options = ["--color", "always", "--width", "160", "--replay", "line-contrast", "--line-bg"]
    if columns:
        options.append("-y")
    if syntax:
        options.extend(["--syntax", "--no-dim-context"])
    assert main([*options, "--dim-unchanged"]) == 0
    rendered = Text.from_ansi(capsys.readouterr().out)
    console = Console(color_system="truecolor")

    def style(token, offset=0):
        return rendered.get_style_at_offset(console, rendered.plain.index(token) + offset)

    for value in ("retries=2", "retries=5"):
        assert style(value).dim
        assert not style(value, -1 + len(value)).dim
        assert style(value).bgcolor != style(value, len(value) - 1).bgcolor
    for token in ("price", "debug", "send_receipt"):
        assert not style(token).dim
    assert main([*options, "--dim-unchanged", "--no-word-diff"]) == 0
    assert "\x1b[2;" not in capsys.readouterr().out


@pytest.mark.parametrize("columns", [False, True])
@pytest.mark.parametrize("syntax", [False, True])
def test_changed_bg_tints_only_the_change_unless_line_is_unpaired(columns, syntax, capsys, monkeypatch):
    from rich.console import Console
    from rich.text import Text
    from wes.diff.__main__ import main

    monkeypatch.setattr("wes.diff.render_patch", lambda patch: patch)
    options = ["--color", "always", "--width", "160", "--replay", "line-contrast", "--changed-bg"]
    if columns:
        options.append("-y")
    if syntax:
        options.append("--syntax")
    console = Console(color_system="truecolor")

    def background(word, offset=0):
        return rendered.get_style_at_offset(console, rendered.plain.index(word) + offset).bgcolor

    for flags in ([], ["--line-bg", "--dim-unchanged", "--dim-context"]):
        assert main([*options, *flags]) == 0
        rendered = Text.from_ansi(capsys.readouterr().out)
        assert background("retries=2") is None and background("retries=5") is None
        assert background("retries=2", 9) is None
        for word, call, sign in [("retries=2", "log.debug", -1), ("retries=5", "send_receipt", 1)]:
            for bg in (background(word, 8), background(call)):
                rgb = bg.get_truecolor()
                assert (rgb.green - rgb.red) * sign > 0
    assert main([*options, "--no-word-diff"]) == 0
    rendered = Text.from_ansi(capsys.readouterr().out)
    assert background("retries=2") is not None
    assert background("retries=2") != background("log.debug")
    assert background("retries=5") is not None
    assert background("retries=5") != background("send_receipt")


@pytest.mark.parametrize("mode", [[], ["-y"]])
@pytest.mark.parametrize("flag", ["--line-bg", "--changed-bg"])
def test_standalone_lines_use_their_palette_backgrounds(mode, flag, capsys, monkeypatch):
    from rich.console import Console
    from rich.text import Text
    from wes.diff.__main__ import main
    from wes.syntax import load_palette

    monkeypatch.setattr("wes.diff.render_patch", lambda patch: patch)
    assert main([*mode, flag, "--color", "always", "--width", "160", "--replay", "line-contrast"]) == 0
    text = Text.from_ansi(capsys.readouterr().out)
    console = Console(color_system="truecolor")
    colors = load_palette()
    for word, role in (("send_receipt", "diff_text_bg"), ("log.debug", "diff_delete_bg")):
        bg = text.get_style_at_offset(console, text.plain.index(word)).bgcolor
        assert bg.get_truecolor().hex == colors[role]
    for word in ("retries=2", "retries=5"):
        bg = text.get_style_at_offset(console, text.plain.index(word)).bgcolor
        assert bg is None or bg.get_truecolor().hex not in (colors["diff_text_bg"], colors["diff_delete_bg"])


@pytest.mark.parametrize("layout", [[], ["-y"]])
def test_syntax_contrast_defaults_are_scoped_and_overridable(layout, capsysbinary, monkeypatch):
    from wes.diff.__main__ import main

    monkeypatch.setattr("wes.diff.render_patch", lambda patch: patch)

    def render(*flags):
        assert main([*layout, "--replay", "line-contrast", "--color", "always", "--width", "160", *flags]) == 0
        return capsysbinary.readouterr().out

    enabled = ["--changed-bg", "--dim-context", "--dim-unchanged"]
    disabled = ["--no-changed-bg", "--no-dim-context", "--no-dim-unchanged"]
    assert render() == render(*disabled)
    assert render("--syntax") == render("--syntax", *enabled)
    assert render("--syntax", "--line-bg") == render("--syntax", "--line-bg", "--no-changed-bg")
    for flag in disabled:
        assert render("--syntax", flag) != render("--syntax")


@pytest.mark.parametrize("columns", [False, True])
@pytest.mark.parametrize("syntax", [False, True])
@pytest.mark.parametrize("words", [False, True])
def test_dim_changed_keeps_shared_code_bright(columns, syntax, words, capsys, monkeypatch):
    from rich.console import Console
    from rich.text import Text
    from wes.diff.__main__ import main

    monkeypatch.setattr("wes.diff.render_patch", lambda patch: patch)
    args = ["--color", "always", "--width", "160", "--replay", "line-contrast", "--dim-changed"]
    if columns:
        args.append("-y")
    if syntax:
        args.append("--syntax")
    if not words:
        args.append("--no-word-diff")
    assert main(args) == 0
    rendered = Text.from_ansi(capsys.readouterr().out)
    console = Console(color_system="truecolor")

    def dim(token, offset=0):
        return bool(rendered.get_style_at_offset(console, rendered.plain.index(token) + offset).dim)

    assert not dim("price")
    assert dim("debug") and dim("send_receipt")
    for value in ("retries=2", "retries=5"):
        assert dim(value) == (not words)
        assert dim(value, len(value) - 1)


@pytest.mark.parametrize("second_edit", [False, True])
def test_long_paragraph_only_highlights_deleted_phrases(second_edit):
    middle = " ability to read a map. Follow the path." * 16
    tail = " Check the map again." * 15
    first = "’ll gain the"
    second = " you’ll see the tower" if second_edit else ""
    old = "You" + first + middle + second + tail
    new = "You" + middle + tail
    expected = [(3, 3 + len(first))]
    if second_edit:
        start = old.index(second)
        expected.append((start, start + len(second)))
    assert word_spans(old, new) == [expected, []]
    assert word_spans(new, old) == [[], expected]


@pytest.mark.parametrize("before,after,removed", [
    ("red red blue red blue", "red red red blue", ["blue "]),
    ("[1, 1, 2, 1, 2, 1]", "[1, 1, 1, 2, 1]", ["2, "]),
    *[("start extra " + mid + " obsolete end", "start " + mid + " end", ["extra ", " obsolete"])
      for mid in (" ".join(["no", "yes"] * n) for n in (124, 125))],
], ids=["prose", "list", "below-cutoff", "above-cutoff"])
def test_one_sided_edits_never_accent_the_shorter_side(before, after, removed):
    deleted, added = word_spans(before, after)
    assert not added
    assert [before[i:j] for i, j in deleted] == removed
    assert word_spans(after, before) == [[], deleted]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("before,after,keys", [
    (["def first(): return 0", "def last(): return 1"],
     ["class Steps:", "    def first(): return 0", "    def extra(): pass", "    def last(): return 2"],
     ["def first(", "def last("]),
    (["abbr('gd', 'git diff')  # line 10", "abbr('gds', 'git diff --staged')  # line 11"],
     ["abbr('gdic', 'git-icdiff')  # line 11", "abbr('gd', 'git diff')  # line 12",
      "abbr('gds', 'git diff --staged')  # line 13"], ["abbr('gd'", "abbr('gds'"]),
    ([f"abbr('g{i}', 'git log --format=short --grep={topic}')" for i, topic in enumerate(("alpha", "bravo", "delta"))],
     [f"abbr('g{i}', 'git log --format=short --grep={topic}')" for i, topic in enumerate(("other", "alpha", "bravo", "delta"))],
     ["abbr('g0'", "abbr('g1'", "abbr('g2'"]),
], ids=["last-helper", "shifted-references", "shifted-commands"])
def test_pairs_follow_names_in_either_direction(before, after, keys, reverse):
    from difflib import unified_diff
    if reverse:
        before, after = after, before
    patch = "\n".join(unified_diff(before, after, lineterm=""))
    hunk = next(s for s in patch_sections(patch) if isinstance(s, Hunk))
    pairs = list(aligned_lines(hunk))
    assert [a.text for a, b in pairs if a] == before
    assert [b.text for a, b in pairs if b] == after
    rows = render_side_by_side(patch.encode(), width=180, colored=False).decode().splitlines()
    for key in keys:
        assert any(row.count(key) == 2 for row in rows), key


def test_new_table_column_keeps_existing_rows_aligned():
    patch = (BUILTIN_CASES / "markdown-table-column" / "input.patch").read_text()
    hunk = next(s for s in patch_sections(patch) if isinstance(s, Hunk))
    for a, b in aligned_lines(hunk):
        if a and a.text.startswith("|"):
            assert b and b.text.startswith(a.text)


@pytest.mark.parametrize("colored", [False, True])
@pytest.mark.parametrize("reverse", [False, True])
def test_side_by_side_distinguishes_equivalent_tab_and_space_indentation(colored, reverse):
    from rich.text import Text

    a, b = ("    ", "\t") if reverse else ("\t", "    ")
    patch = f"@@ -1,2 +1,2 @@\n \tcontext\n-{a}run()\n+{b}run()\n".encode()
    rows = Text.from_ansi(render_side_by_side(patch, width=80, colored=colored).decode()).plain.splitlines()
    assert "→" not in next(row for row in rows if "context" in row)
    left, right = next(row for row in rows if "run()" in row).split("│")[1:]
    tabs, spaces = (right, left) if reverse else (left, right)
    assert "→   run()" in tabs and "    run()" in spaces and "→" not in spaces


@pytest.mark.parametrize("width", [32, 50, 112])
@pytest.mark.parametrize("token", ["abc", "林", "👋", "a\u0301"])
def test_wrapped_payload_survives_on_both_sides(width, token):
    from rich.text import Text

    left, right = token * 32 + "Old", token * 32 + "New"
    patch = f"@@ -1 +1 @@\n-{left}\n+{right}\n".encode()
    rows = Text.from_ansi(render_side_by_side(patch, width=width).decode()).plain.splitlines()
    panes = [row.split("│")[1:] for row in rows if row.startswith("    │")]
    for side, expected in enumerate((left, right)):
        assert "".join(row[side].strip().removeprefix("1 ").strip() for row in panes) == expected

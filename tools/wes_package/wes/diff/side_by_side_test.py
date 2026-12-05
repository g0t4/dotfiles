import re

import pytest
from rich.cells import cell_len
import yaml

from wes.diff.catalog import BUILTIN_CASES
from wes.diff.side_by_side import Hunk, aligned_lines, patch_sections, render_side_by_side


@pytest.mark.parametrize("case_path", sorted(BUILTIN_CASES.glob("*/case.yaml")), ids=lambda path: path.parent.name)
def test_catalog_side_by_side(case_path):
    patch = (case_path.parent / "input.patch").read_bytes()
    notes = yaml.safe_load(case_path.read_text())
    columns = render_side_by_side(patch, width=41, colored=False).decode().splitlines()
    assert any(" │ " in line for line in columns)
    assert all(cell_len(line) <= 41 for line in columns)
    assert {
        cell_len(line.split(" │ ", 1)[0])
        for line in columns if " │ " in line
    } == {19}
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


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Generated line references hide the abbreviation anchors")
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


@pytest.mark.parametrize("old, new", [("-1,59", "+1,62"), ("-15", "+18,0")])
def test_side_by_side_hunk_header_colors_match_the_columns(old, new):
    from wes.syntax import load_palette

    header = f"@@ {old} {new} @@ rename"
    rendered = render_side_by_side((header + "\n").encode(), width=80)
    palette = load_palette()
    for text, role in ((old, "diff_delete"), (new, "diff_add"), (" @@ rename", "diff_hunk")):
        red, green, blue = bytes.fromhex(palette[role][1:])
        assert f"\x1b[38;2;{red};{green};{blue}m{text}".encode() in rendered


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
    # exactly fills the 15 content cells in a 19-cell pane.
    patch = f"{header}\n{marker}one\n{marker}123456789012345\n".encode()
    rows = render_side_by_side(patch, width=41, colored=False).decode().splitlines()[1:]
    assert len(rows) == 2
    for index, (row, content) in enumerate(zip(rows, ("one", "123456789012345")), start=1):
        panes = row.split(" │ ")
        assert panes[populated].rstrip() == f"{index} {marker} {content}"
        assert not panes[1 - populated].strip()

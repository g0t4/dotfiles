from io import BytesIO
import re
from types import SimpleNamespace

import pytest

import wes.diff
from wes.diff.__main__ import main


GIT_PATCH = b"\x1b[31m-old\x1b[m\n\x1b[32m+new\x1b[m\n"
PLAIN_PATCH = b"-old\n+new\n"
WES_PATCH = b"\x1b[38;2;255;0;0m-old\x1b[39m\n\x1b[38;2;0;255;0m+new\x1b[39m\n"


def test_color_only_replaces_git_colors(monkeypatch, capsysbinary):
    def render(patch):
        assert patch == PLAIN_PATCH
        return WES_PATCH

    monkeypatch.setattr(wes.diff, "render_patch", render)
    monkeypatch.setattr("sys.stdin", SimpleNamespace(buffer=BytesIO(GIT_PATCH), isatty=lambda: False))
    assert main(["--color-only"]) == 0
    assert capsysbinary.readouterr().out == WES_PATCH


@pytest.mark.parametrize("rendered", [PLAIN_PATCH, WES_PATCH + b"\n", b"-modified\n+new\n"])
def test_color_only_keeps_git_output_if_renderer_changes_text_or_has_no_colors(monkeypatch, rendered):
    monkeypatch.setattr(wes.diff, "render_patch", lambda _: rendered)
    assert wes.diff.render_color_only(GIT_PATCH) == GIT_PATCH


def test_color_only_accents_changed_words_without_moving_patch_rows(monkeypatch):
    plain = (b"--- a/demo\n+++ b/demo\n@@ -1,2 +1,2 @@\n"
             b" context\n-\treturn count >= 2\n+\treturn count > 2\n\\ No newline at end of file\n")
    base = plain.replace(b" context", b"\x1b[38;2;100;100;100m context\x1b[39m")
    monkeypatch.setattr(wes.diff, "render_patch", lambda _: base)

    output = wes.diff.render_color_only(plain)
    rows = output.split(b"\n")
    assert re.sub(rb"\x1b\[[\d;]*m", b"", output) == plain
    assert re.search(rb"\x1b\[[\d;]*48;2;[\d;]+m>=\x1b", rows[4])
    assert re.search(rb"\x1b\[[\d;]*48;2;[\d;]+m>\x1b", rows[5])
    assert wes.diff.render_color_only(plain, word_diff=False) == base


def test_compact_headers_keep_the_same_rows_and_only_hide_duplicate_paths(monkeypatch, capsysbinary):
    patch = (
        b'diff --git "a/same name" "b/same name"\n'
        b'\x1b[1m--- "a/same name"\x1b[m\n\x1b[1m+++ "b/same name"\x1b[m\n'
        b'\x1b[36m@@ -67,7 +67,7 @@ def example():\x1b[m\n'
        b'--- a/example\n+++ b/example\n'
        b'diff --git a/old b/new\n--- a/old\n+++ b/new\n@@ -1 +2 @@\n-a\n+b\n'
        b'diff --git a/new b/new\n--- /dev/null\n+++ b/new\n@@ -0,0 +1 @@\n+c\n'
    )
    monkeypatch.setattr(wes.diff, "render_patch", lambda plain: plain)
    monkeypatch.setattr("sys.stdin", SimpleNamespace(buffer=BytesIO(patch), isatty=lambda: False))
    assert main(["--color-only", "--compact-headers"]) == 0
    assert capsysbinary.readouterr().out == (
        b'diff --git "a/same name" "b/same name"\n'
        b'\n\x1b[1m+++ "b/same name"\x1b[m\n'
        b'\x1b[36m@@ def example():\x1b[m\n'
        b'--- a/example\n+++ b/example\n'
        b'diff --git a/old b/new\n--- a/old\n+++ b/new\n@@\n-a\n+b\n'
        b'diff --git a/new b/new\n--- /dev/null\n+++ b/new\n@@\n+c\n'
    )

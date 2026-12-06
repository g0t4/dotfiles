from io import BytesIO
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

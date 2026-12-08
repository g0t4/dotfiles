"""Unit tests for wes.spotlight's pure helpers (no screen interaction)."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import wes.spotlight as spotlight_module
from wes.spotlight import build_hs_lua, lua_string, parse_color

WES_PACKAGE_DIR = Path(__file__).parents[1]


def test_parse_color_variants() -> None:
    assert parse_color("red") == (255, 0, 0)
    assert parse_color("#00ff00") == (0, 255, 0)
    assert parse_color((1, 2, 3)) == (1, 2, 3)


def test_parse_color_rejects_unknown() -> None:
    try:
        parse_color("puce")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")


def test_lua_string_escapes() -> None:
    assert lua_string('say "hi"') == '"say \\"hi\\""'
    assert lua_string("back\\slash") == '"back\\\\slash"'


def test_build_hs_lua_contains_frame_label_and_timer() -> None:
    lua = build_hs_lua((1, 1013, 955, 48), (255, 0, 0), 4, "click here", (255, 255, 255), 10)
    assert "hs.canvas.new({x=1, y=1013, w=955, h=48})" in lua
    assert "strokeWidth=4" in lua
    assert 'text="click here"' in lua
    assert "hs.timer.doAfter(10" in lua


def test_resolve_engine_prefers_hs_when_available(monkeypatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}" if name == "hs" else None)
    assert spotlight_module._resolve_engine("auto") == "hs"
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert spotlight_module._resolve_engine("auto") == "py"


def test_cli_help_runs() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "wes.spotlight", "--help"],
        cwd=WES_PACKAGE_DIR,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "--clear" in result.stdout

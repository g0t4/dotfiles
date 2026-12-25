"""Tests for wes.clippy cross-platform clipboard helpers."""

from __future__ import annotations

import platform
import subprocess
import sys
from pathlib import Path

import pytest

from wes import clippy


WES_PACKAGE_DIR = Path(__file__).parents[1]


def test_detect_backend_on_macos_uses_pbpaste_tools(monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(clippy.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.delenv("SSH_CLIENT", raising=False)
    assert clippy.detect_backend() == "macos"
    assert clippy._copy_command() == ["pbcopy"]
    assert clippy._paste_command() == ["pbpaste"]


def test_remote_prefers_osc(monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    monkeypatch.setenv("SSH_CLIENT", "1.2.3.4 5 6")
    monkeypatch.setattr(clippy.shutil, "which", lambda name: "/usr/bin/osc")
    assert clippy.detect_backend() == "osc52"
    assert clippy._copy_command() == ["osc", "copy"]
    assert clippy._paste_command() == ["osc", "paste"]


def test_local_linux_falls_back_to_wayland_then_x11(monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    monkeypatch.delenv("SSH_CLIENT", raising=False)
    found = {"wl-copy", "wl-paste"}
    monkeypatch.setattr(clippy.shutil, "which", lambda name: "/bin/x" if name in found else None)
    assert clippy._copy_command() == ["wl-copy"]
    assert clippy._paste_command() == ["wl-paste", "--no-newline"]
    found.clear()
    found.add("xclip")
    assert clippy._copy_command() == ["xclip", "-selection", "clipboard"]
    assert clippy._paste_command() == ["xclip", "-selection", "clipboard", "-out"]
    found.clear()
    found.add("xsel")
    assert clippy._paste_command() == ["xsel", "--clipboard", "--output"]


def test_no_backend_raises(monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    monkeypatch.delenv("SSH_CLIENT", raising=False)
    monkeypatch.setattr(clippy.shutil, "which", lambda name: None)
    with pytest.raises(clippy.ClipboardError):
        clippy.detect_backend()
    with pytest.raises(clippy.ClipboardError):
        clippy.copy("hi")


def test_copy_and_paste_roundtrip_with_fake_command(monkeypatch):
    monkeypatch.setattr(clippy, "_copy_command", lambda: [sys.executable, "-c", "import sys; sys.stdin.read()"])
    monkeypatch.setattr(clippy, "_paste_command", lambda: [sys.executable, "-c", "print('hello', end='')"])
    clippy.copy("hello")
    assert clippy.paste() == "hello"


@pytest.mark.skipif(platform.system() != "Darwin", reason="requires macOS pbcopy/pbpaste")
def test_real_clipboard_roundtrip_on_mac():
    original = clippy.paste()
    try:
        clippy.copy("wes.clippy roundtrip ✓")
        assert clippy.paste() == "wes.clippy roundtrip ✓"
    finally:
        clippy.copy(original)


@pytest.mark.skipif(platform.system() != "Darwin", reason="CLI uses pbcopy/pbpaste on macOS")
def test_cli_stdin_and_paste():
    result = subprocess.run(
        [sys.executable, "-m", "wes.clippy", "cli roundtrip"],
        input="", text=True, capture_output=True, cwd=WES_PACKAGE_DIR,
    )
    assert result.returncode == 0
    result = subprocess.run(
        [sys.executable, "-m", "wes.clippy", "--paste"],
        capture_output=True, text=True, cwd=WES_PACKAGE_DIR,
    )
    assert result.stdout == "cli roundtrip"

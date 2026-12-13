"""Exercise the iTerm profile handoff through the real Xonsh argument parser."""

import asyncio
import json
import os
from pathlib import Path
import shlex
import subprocess
from unittest.mock import AsyncMock, patch

import pytest
from terminal_with_filename import open_file

HOOK = Path(__file__).resolve().parents[1] / ".config/xonsh/rc.d/pip-rot.py"


@pytest.mark.parametrize(
    "name",
    [
        "take 07.mp4",
        "take $HOME's ~ $(echo nope).mov",
        "-help",
        "line\nbreak",
        "a\"b'c; & *.py",
        "café\\clip",
    ],
)
def test_prompt(tmp_path, name):
    folder = tmp_path / "folder with $ and '"
    folder.mkdir()
    path = folder / name
    path.touch()
    app = AsyncMock()
    with patch("iterm2.async_get_app", return_value=app):
        asyncio.run(open_file(None, path))
    profile = app.current_window.async_create_tab.call_args.kwargs[
        "profile_customizations"
    ].values
    assert json.loads(profile["Working Directory"]) == str(folder)
    _, assignment, _, _ = shlex.split(json.loads(profile["Command"]))
    key, payload = assignment.split("=", 1)
    command = f"""
import os, runpy
from types import SimpleNamespace
from xonsh.events import events
from xonsh.built_ins import XSH
module = runpy.run_path({str(HOOK)!r})
assert 'PIP_ROT_FILE' not in XSH.env and 'PIP_ROT_FILE' not in os.environ
p = SimpleNamespace(app=SimpleNamespace(pre_run_callables=[]), default_buffer=SimpleNamespace())
fired = events.on_ptk_create.fire(prompter=p)
callback, = p.app.pre_run_callables
callback()
doc = p.default_buffer.document
assert doc.cursor_position == 0 and doc.text.startswith(' ') and '\\n' not in doc.text
print(doc.text)
"""
    result = subprocess.run(
        ["xonsh", "--no-rc", "-c", command],
        cwd=folder,
        check=True,
        env={**os.environ, key: payload},
        capture_output=True,
        text=True,
    )
    line = result.stdout.rstrip("\n")
    actual = subprocess.check_output(
        ["xonsh", "--no-rc", "-c", '/usr/bin/printf "<%s>"' + line], cwd=folder
    )
    assert actual == os.fsencode(
        "<" + ("./" if name.startswith("-") else "") + name + ">"
    )

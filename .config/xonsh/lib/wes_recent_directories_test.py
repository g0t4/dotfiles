"""z-backed argument insertion is ranked, literal, cancellable, and read-only."""

from pathlib import Path
import shlex
from types import SimpleNamespace
from unittest.mock import Mock

from wes_fzf_pickers import apply_path_selection
from wes_recent_directories import pick_recent_directory


def test_shared_frecency_order_and_literal_paths():
    paths = [
        Path("/tmp/source space"),
        Path("/tmp/target $ café"),
        Path("/tmp/colon:dir"),
    ]
    history = Mock()
    history.entries.return_value = [
        SimpleNamespace(path=path, frecency=rank)
        for path, rank in zip(paths, [2, 9, 4])
    ]
    runner = Mock(
        return_value=SimpleNamespace(returncode=0, stdout=str(paths[1]) + "\0")
    )
    cwd = Path.cwd()
    assert pick_recent_directory(history, runner, "tar", cwd) == str(paths[1])
    assert (
        runner.call_args.kwargs["input"]
        == "\0".join(map(str, [paths[1], paths[2], paths[0]])) + "\0"
    )
    assert runner.call_args.kwargs["cwd"] == cwd == Path.cwd()
    assert runner.call_args.args[0][-2:] == ["--query", "tar"]
    history.entries.assert_called_once_with()
    history.record.assert_not_called()
    text, cursor = apply_path_selection("cp source tar", 10, 13, str(paths[1]))
    assert shlex.split(text) == ["cp", "source", str(paths[1])]
    assert cursor == len(text)
    text, _ = apply_path_selection("cp src destination", 3, 6, str(paths[0]))
    assert shlex.split(text) == ["cp", str(paths[0]), "destination"]


def test_empty_history_cancel_and_unrecognized_output():
    history = Mock()
    runner = Mock()
    history.entries.return_value = []
    assert pick_recent_directory(history, runner, "", Path.cwd()) is None
    runner.assert_not_called()
    history.entries.return_value = [SimpleNamespace(path=Path("/tmp/one"), frecency=1)]
    for code, output in [(130, ""), (1, ""), (0, "/tmp/not-a-candidate\0")]:
        runner.return_value = SimpleNamespace(returncode=code, stdout=output)
        assert pick_recent_directory(history, runner, "", Path.cwd()) is None


def test_xonsh_key_handler_inserts_source_and_destination_without_cd(tmp_path):
    import os
    import subprocess
    import sys

    repo = Path(__file__).resolve().parents[3]
    source = tmp_path / "source $ café"
    target = tmp_path / "target with spaces"
    source.mkdir()
    target.mkdir()
    code = f"""
import asyncio
from types import SimpleNamespace
from unittest.mock import Mock
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.document import Document
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
bindings = KeyBindings()
events.on_ptk_create.fire(bindings=bindings)
handler = next(b.handler for b in bindings.bindings if b.keys == (Keys.Escape, 'Z'))
_files_z.entries = Mock(return_value=[SimpleNamespace(path=Path({str(source)!r}), frecency=2), SimpleNamespace(path=Path({str(target)!r}), frecency=1)])
_files_z.record = Mock()
responses = iter([{str(source)!r}, {str(target)!r}, None])
def fake_run(argv, **kwargs):
    chosen = next(responses)
    assert argv[0] == 'fzf' and '--read0' in argv
    return SimpleNamespace(returncode=0 if chosen else 130, stdout=chosen + '\\0' if chosen else '')
_files_run = fake_run
async def terminal(callback):
    return callback()
run_in_terminal = terminal
buffer = Buffer(document=Document('cp src dst', 6))
event = SimpleNamespace(current_buffer=buffer, app=Mock(), key_sequence=[])
cwd = Path.cwd()
asyncio.run(handler(event))
assert buffer.text == 'cp ' + __import__('shlex').quote({str(source)!r}) + ' dst'
buffer.cursor_position = len(buffer.text)
asyncio.run(handler(event))
assert __import__('shlex').split(buffer.text) == ['cp', {str(source)!r}, {str(target)!r}]
before = (buffer.text, buffer.cursor_position)
asyncio.run(handler(event))
assert (buffer.text, buffer.cursor_position) == before
assert Path.cwd() == cwd
_files_z.record.assert_not_called()
_files_z.entries.side_effect = FishZError('history unavailable')
assert _files_run_path_picker('recent_dirs', 'colon:dir', cwd) == (None, None)
_files_z.entries.side_effect = OSError('fzf unavailable')
assert _files_run_path_picker('recent_dirs', '', cwd) == (None, None)
"""
    env = {
        **os.environ,
        "WES_DOTFILES": str(repo),
        "PYTHONPATH": str(Path(__file__).parent) + os.pathsep + str(repo / "xonsh"),
    }
    command = (
        f"source {repo / '.config/xonsh/rc.d/abbreviations.xsh'}; "
        f"source {repo / '.config/xonsh/rc.d/files-specific.xsh'}; exec({code!r})"
    )
    result = subprocess.run(
        [sys.executable, "-m", "xonsh", "--no-rc", "-c", command],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr

import json
import subprocess
import time
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from clanker_mode import run_agent
from clanker_pair_worker import Pair, resolve_editor


@pytest.fixture
def editor(tmp_path):
    source = tmp_path / "wes's example.lua"
    source.write_text("local a = 1\n")
    config = Path(__file__).resolve().parents[2] / ".config/nvim"
    proc = subprocess.Popen(
        [
            "nvim",
            "--headless",
            "-u",
            "NONE",
            "-i",
            "NONE",
            "--cmd",
            f"set runtimepath^={config}",
            str(source),
        ],
        stdin=subprocess.DEVNULL,
    )
    try:
        for _ in range(40):
            try:
                address = resolve_editor(proc.pid)
                break
            except ValueError:
                time.sleep(0.05)
        else:
            pytest.fail("test editor did not start")
        yield Pair(address, tmp_path, None, None), source
    finally:
        proc.terminate()
        proc.wait(timeout=3)


def test_visible_reload_focus_and_pause(shell, editor):
    from clanker_pair_worker import nvim

    pair, source = editor
    assert pair.editor("visible")[0]["lines"] == [[1, "local a = 1"]]
    source.write_text("local newer = 2\nreturn newer\n")
    assert pair.editor("reload")["checked"] == [str(source)]
    assert pair.editor("visible")[0]["lines"][1] == [2, "return newer"]
    nvim(pair.address, "setline(1, 'local dirty = 3')")
    assert pair.editor("reload")["unsaved"] == [str(source)]
    pair.drain = list

    class Focus:
        def bind_tools(self, definitions):
            return self

        def invoke(self, messages):
            assert "Pair mode" in messages[0].content
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "pair_focus",
                        "args": {"path": source.name, "line": 2},
                        "id": "focus",
                    },
                    {
                        "name": "execute_in_current_xonsh",
                        "args": {"code": "acted = True"},
                        "id": "skip",
                    },
                ],
            )

    result = run_agent("show the return", shell, model=Focus(), pair=pair)
    assert "Ready?" in result
    assert "acted" not in shell.ctx
    assert pair.editor("visible")[0]["cursor"] == [2, 0]


def test_review_new_commit_in_place(editor):
    from clanker_pair_worker import nvim

    pair, source = editor

    def git(*args):
        subprocess.run(["git", *args], cwd=pair.root, check=True, capture_output=True)

    def commit(contents):
        source.write_text("".join(f"{line}\n" for line in contents))
        git("add", "--", source.name)
        git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-m", "step")

    def highlights():
        expression = """
            vim.tbl_map(function(mark)
                return { mark[2] + 1, mark[4].line_hl_group }
            end, vim.api.nvim_buf_get_extmarks(0,
                vim.api.nvim_get_namespaces().clanker_pair_review, 0, -1, { details = true }))
        """
        expression = json.dumps(" ".join(expression.split()))
        return json.loads(nvim(pair.address, f"json_encode(luaeval({expression}))"))

    git("init")
    lines = [f"-- line {i}" for i in range(1, 81)]
    commit(lines)
    previous = pair.head()
    assert pair.review_commit(previous) is None

    lines[0] = "-- modified"
    lines.insert(3, "-- added")
    del lines[7]
    lines[-1] = "-- offscreen"
    commit(lines)
    assert pair.review_commit(previous)["offscreen"] == 1
    assert pair.editor("visible")[0]["cursor"] == [1, 0]
    assert highlights() == [
        [1, "ClankerPairModified"],
        [4, "ClankerPairAdded"],
        [80, "ClankerPairModified"],
    ]
    review_hunks = 'json_encode(luaeval("require([[clanker_pair]]).review_hunks(0)"))'
    hunks = json.loads(nvim(pair.address, review_hunks))
    assert hunks[0]["removed"]["lines"] == ["-- line 1"]
    assert hunks[0]["added"]["lines"] == ["-- modified"]
    assert hunks[2]["added"]["lines"] == []

    nvim(pair.address, "cursor(4, 1)")
    forward_view = nvim(pair.address, "json_encode(winsaveview())")
    assert nvim(pair.address, "maparg('<F4>', 'n', 0, 1).desc") == "Flip Clanker review direction"
    assert pair.editor("flip_review") == "before"
    before = pair.editor("visible")[0]
    assert before["lines"][0] == [1, "-- line 1"]
    assert before["path"] == str(source)
    assert before["review_direction"] == "before"
    assert nvim(pair.address, "&modifiable") == "0"
    assert highlights() == [
        [1, "ClankerPairModified"],
        [3],
        [7, "ClankerPairAdded"],
        [80, "ClankerPairModified"],
    ]
    assert source.read_text().startswith("-- modified\n")
    assert pair.editor("flip_review") == "after"
    assert nvim(pair.address, "json_encode(winsaveview())") == forward_view
    assert pair.editor("visible")[0]["path"] == str(source)

    previous = pair.head()
    lines[2] = "-- next step"
    commit(lines)
    assert pair.review_commit(previous)["offscreen"] == 0
    assert highlights() == [[3, "ClankerPairModified"]]

    previous = pair.head()
    nvim(pair.address, "setline(1, '-- unsaved')")
    assert json.loads(nvim(pair.address, review_hunks)) is None
    lines[0] = "-- third commit"
    commit(lines)
    assert pair.review_commit(previous)["unsaved"] == [str(source)]
    assert pair.editor("visible")[0]["lines"][0] == [1, "-- unsaved"]
    assert highlights() == []


def test_step_through_file_history(editor):
    from clanker_pair_worker import nvim

    pair, source = editor

    def git(*args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
            cwd=pair.root,
            text=True,
        ).strip()

    git("init", "-q")
    old = source.with_name("old name.lua")
    old.write_text(source.read_text())
    git("add", old.name)
    git("commit", "-qm", "add file")
    first = pair.head()
    git("mv", "-f", old.name, source.name)
    git("commit", "-qm", "rename file")
    rename = pair.head()
    git("commit", "--allow-empty", "-qm", "unrelated")
    source.write_text("local a = 2\n")
    git("commit", "-qam", "change value")
    latest = pair.head()

    def step(offset):
        return nvim(pair.address, f'luaeval("require([[clanker_pair]]).step_history({offset})")')

    def first_line():
        return pair.editor("visible")[0]["lines"][0][1]

    nvim(pair.address, "execute('runtime lua/non-plugins/keymaps.lua')")
    nvim(pair.address, "setline(1, '-- unsaved')")
    nvim(pair.address, "execute('normal [H')")
    assert first_line() == "local a = 2"
    assert pair.editor("visible")[0]["historical"] is True
    assert pair.editor("flip_review") == "before"
    assert first_line() == "local a = 1"
    assert pair.editor("flip_review") == "after"
    assert first_line() == "local a = 2"
    assert step(1) == rename
    assert step(1) == first
    assert first_line() == "local a = 1"
    assert step(1) == "oldest"
    assert step(-1) == rename
    assert step(-1) == latest
    nvim(pair.address, "execute('normal ]H')")
    assert first_line() == "-- unsaved"
    assert source.read_text() == "local a = 2\n"


def test_steer_during_tool_skips_remaining_batch(shell, tmp_path):
    pair = Pair("", tmp_path, None, None)
    updates = iter([[], ["actually, stop there"], [], []])
    pair.drain = lambda: next(updates)
    shell.ctx["executed"] = []

    class Model:
        def bind_tools(self, definitions):
            return self

        def invoke(self, messages):
            if "stop there" in messages[-1].content:
                assert "Skipped" in messages[-2].content
                return AIMessage(content="Stopped.")
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "execute_in_current_xonsh",
                        "args": {"code": f"executed.append({i})"},
                        "id": str(i),
                    }
                    for i in range(2)
                ],
            )

    assert run_agent("try", shell, model=Model(), pair=pair) == "Stopped."
    assert shell.ctx["executed"] == [0]


def test_voice_during_tool_and_escape_in_running_repl(tmp_path, monkeypatch):
    import asyncio
    import json
    import os
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput
    from rich.console import Console

    from clanker_pair import PairTerminal
    from clanker_voice import voiced_socket_path

    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            requests.append(body)
            content = body["messages"][-1]["content"]
            if content in ("edit", "long tool"):
                code = (
                    "import time; from pathlib import Path; Path('started').touch(); "
                    "time.sleep(1); Path('finished').touch()"
                )
                if content == "long tool":
                    code = "/bin/sh -c 'touch long-started; sleep 2; touch too-late'"
                delta = {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "tool",
                            "type": "function",
                            "function": {
                                "name": "execute_in_current_xonsh",
                                "arguments": json.dumps({"code": code}),
                            },
                        }
                    ],
                }
                reason = "tool_calls"
            else:
                delta, reason = {"role": "assistant", "content": "Done."}, "stop"
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for change, finish in [(delta, None), ({}, reason)]:
                packet = {
                    "id": "chatcmpl-pair",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": "test",
                    "choices": [{"index": 0, "delta": change, "finish_reason": finish}],
                }
                self.wfile.write(b"data: " + json.dumps(packet).encode() + b"\n\n")
            self.wfile.write(b"data: [DONE]\n\n")

        def log_message(self, *args):
            pass

    async def scenario():
        async def wait_for(predicate):
            async with asyncio.timeout(8):
                while not predicate():
                    await asyncio.sleep(0.01)

        owner = asyncio.get_running_loop().create_future()

        async def voice(reader, writer):
            try:
                while line := await reader.readline():
                    kind = json.loads(line)["type"]
                    result = (
                        {"type": "hello", "private_handsfree": 1}
                        if kind == "hello"
                        else {"type": "pair_ack", "command": kind, "state": "armed"}
                    )
                    writer.write(json.dumps(result).encode() + b"\n")
                    if kind == "pair_start":
                        owner.set_result(writer)
            finally:
                writer.close()

        import tempfile

        # macOS sun_path is shorter than pytest's per-test directory names.
        with tempfile.TemporaryDirectory(dir="/tmp") as state:
            monkeypatch.setenv("XDG_STATE_HOME", state)
            path = voiced_socket_path()
            path.parent.mkdir()
            server = await asyncio.start_unix_server(voice, path=path)
            with create_pipe_input() as pipe:
                ui = PairTerminal(Console(), {"input": pipe, "output": DummyOutput()})
                env = dict(
                    os.environ,
                    HOME=str(tmp_path),
                    CLANKER_MODEL="test",
                    CLANKER_PROFILE="deepseek",
                    CLANKER_BASE_URL=f"http://127.0.0.1:{http.server_port}/v1",
                )
                task = asyncio.create_task(ui.run(tmp_path, "/unused", env))
                async with server:
                    try:
                        writer = await asyncio.wait_for(owner, 5)

                        def transcript(text):
                            writer.write(
                                json.dumps(
                                    {
                                        "type": "transcription",
                                        "final": True,
                                        "text": text,
                                    }
                                ).encode()
                                + b"\n"
                            )

                        transcript("edit")
                        await wait_for(lambda: (tmp_path / "started").exists())
                        transcript("stop after this tool")
                        await wait_for(lambda: bool(ui.pending))
                        await wait_for(lambda: not ui.busy)
                        assert (tmp_path / "finished").exists()
                        assert (
                            "stop after this tool"
                            in requests[-1]["messages"][-1]["content"]
                        )
                        pipe.send_text("long tool\r")
                        await wait_for(lambda: (tmp_path / "long-started").exists())
                        pipe.send_bytes(b"\x1b")
                        await wait_for(lambda: not ui.busy)
                        trace = next(tmp_path.rglob("*.jsonl")).read_text()
                        assert '"status":"interrupted"' in trace
                        # Check past the original command's deadline, including its child.
                        await asyncio.sleep(2.1)
                        assert not (tmp_path / "too-late").exists()
                        transcript("another turn")
                        await wait_for(
                            lambda: (
                                requests[-1]["messages"][-1]["content"]
                                == "another turn"
                            )
                        )
                        await wait_for(lambda: not ui.busy)
                    finally:
                        pipe.send_bytes(b"\x04")
                        await asyncio.wait_for(task, 5)

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=http.serve_forever)
    thread.start()
    try:
        asyncio.run(scenario())
    finally:
        http.shutdown()
        http.server_close()
        thread.join()


def test_speech_mutes_capture_through_playback_and_rearms_after_cancellation(
    monkeypatch,
):
    import asyncio

    from clanker_pair_voice import PairVoice

    async def scenario():
        voice = PairVoice(lambda *args: None, lambda: None)
        voice.task = asyncio.create_task(asyncio.sleep(30))
        state = []
        playing = asyncio.Event()

        async def control(command):
            state.append(command)

        class Player:
            returncode = None

            async def communicate(self, data):
                assert data == b"Ready."
                assert state == ["pair_mute"]
                playing.set()
                await asyncio.Future()

            def kill(self):
                self.returncode = -9

            async def wait(self):
                return self.returncode

        async def play(*args, **kwargs):
            return Player()

        monkeypatch.setattr(voice, "control", control)
        monkeypatch.setattr(asyncio, "create_subprocess_exec", play)
        task = asyncio.create_task(voice.speak("Ready."))
        await asyncio.wait_for(playing.wait(), 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert state == ["pair_mute", "pair_arm"]
        await voice.close()

    asyncio.run(scenario())


def test_pair_toolbar_renders_usage_after_done_packet():
    from prompt_toolkit.output import DummyOutput
    from rich.console import Console

    from clanker_pair import PairTerminal

    terminal = PairTerminal(Console(), {"output": DummyOutput(), "input": None})
    assert "Shift-F7 voice" in terminal.toolbar()
    assert "tokens" not in terminal.toolbar()
    terminal.usage = "1,234 tokens"
    assert "1,234 tokens   Shift-F7 voice" in terminal.toolbar()

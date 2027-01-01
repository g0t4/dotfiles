import io

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from rich.console import Console

from clanker_display import TurnDisplay, assistant_panel, tool_panel
from clanker_mode import run_agent
from trace_test_helpers import message_bodies, read_records


def render(panel, width=100):
    stream = io.StringIO()
    Console(file=stream, width=width, color_system=None).print(panel)
    return stream.getvalue()


def test_panels_show_literal_arguments_and_results_with_viewer_style():
    call = {
        "name": "execute_in_current_xonsh",
        "args": {
            "code": 'print("[red]literal[/red]")\nvalue = 42',
            "other": {"key": 1},
        },
    }
    rendered = render(tool_panel(call, 100))
    assert "> print(" in rendered
    assert "[red]literal[/red]" in rendered
    assert "value = 42" in rendered
    assert "other:" in rendered
    assert "├" not in rendered  # Indentation, like TreeWrapper.
    result = render(
        tool_panel(call, 100,
            ToolMessage(
                content="[green]literal output[/green]", name="test", tool_call_id="1"
            ),
        )
    )
    for panel in (rendered, result):
        assert panel.startswith("    🐚 > print(")
        assert "╭" not in panel
        assert call["name"] not in panel
    assert not result.splitlines()[-1].strip()
    assert result.splitlines()[-2].rstrip() == " " * 9 + "[green]literal output[/green]"
    assert "# Heading" in render(assistant_panel("# Heading", 100))


def test_apply_patch_call_embeds_a_borderless_wes_diff():
    call = {
        "name": "apply_patch",
        "args": {
            "patch": (
                "*** Begin Patch\n"
                "*** Add File: /tmp/test_clanker.txt\n"
                "+Hello, Clanker Mode test file!\n"
                "*** Update File: app.py\n"
                "@@\n"
                "-result = count >= 2\n"
                "+result = count > 2\n"
                "*** End Patch\n"
            )
        },
    }
    result = ToolMessage(content="Updated app.py", name="apply_patch", tool_call_id="1")
    rendered = render(tool_panel(call, 100, result))
    assert rendered.splitlines()[0].rstrip() == "    apply_patch"
    assert "╭" not in rendered and "\\n" not in rendered
    assert "Added /tmp/test_clanker.txt" in rendered
    assert "Hello, Clanker Mode test file!" in rendered
    assert "Updated app.py" in rendered
    old_and_new = next(line for line in rendered.splitlines() if "result = count >= 2" in line)
    assert "result = count > 2" in old_and_new
    assert all(len(line) <= 100 for line in rendered.splitlines())

    narrow = render(tool_panel(call, 32), width=32)
    assert "*** Begin Patch" in narrow and "*** End Patch" in narrow
    assert "\\n" not in narrow


def test_progress_precedes_execution_and_does_not_enter_tool_results(
    shell, tmp_path, capsys
):
    events = []

    class Model:
        count = 0

        def bind_tools(self, tools):
            return self

        def invoke(self, messages):
            self.count += 1
            if self.count == 1:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": str(i),
                            "type": "tool_call",
                            "name": "execute_in_current_xonsh",
                            "args": {
                                "code": f'display_probe = {i}\nprint("output {i}")'
                            },
                        }
                        for i in (1, 2)
                    ],
                )
            return AIMessage(content="finished")

    def observe(event, payload):
        events.append(event)
        print(f"UI EVENT: {event}")
        if event == "tool_start":
            assert shell.ctx.get("display_probe", 0) == payload["index"]
            assert payload["total"] == 2
        if event == "tool_result":
            assert payload.content == f"output {shell.ctx['display_probe']}\n"

    assert (
        run_agent("work", shell, model=Model(), trace_dir=tmp_path, on_event=observe)
        == "finished"
    )
    assert events == [
        "thinking",
        "user_message",
        "assistant",
        "tool_start",
        "tool_result",
        "tool_start",
        "tool_result",
        "thinking",
        "assistant",
    ]
    (path,) = tmp_path.glob("*.jsonl")
    tools = [m for m in message_bodies(read_records(path)) if m["role"] == "tool"]
    assert [m["content"] for m in tools] == ["output 1\n", "output 2\n"]
    assert "UI EVENT: tool_start" in capsys.readouterr().out


@pytest.mark.parametrize("failure", [RuntimeError, KeyboardInterrupt])
def test_waiting_status_stops_on_failure(failure):
    class Waiting:
        started = False
        stopped = False

        def start(self):
            self.started = True

        def stop(self):
            self.stopped = True

    waiting = Waiting()

    class FakeConsole:
        def status(self, *args):
            return waiting

    with pytest.raises(failure), TurnDisplay(FakeConsole()) as display:
        display("thinking", None)
        display("thinking", None)
        assert waiting.started
        raise failure()
    assert waiting.stopped


def test_nonterminal_alias_has_no_progress_or_ansi(shell, monkeypatch):
    import clanker_mode

    output, errors = io.StringIO(), io.StringIO()

    def agent(prompt, xsh, on_event):
        assert on_event is None
        return "plain answer"

    monkeypatch.setattr(clanker_mode, "run_agent", agent)
    assert clanker_mode.clank(["help"], stdout=output, stderr=errors) == 0
    assert output.getvalue() == "plain answer\n"
    assert errors.getvalue() == ""


@pytest.mark.parametrize("width", [32, 80, 160, 241])
def test_content_sized_bubbles_use_centered_lane_and_visible_cell_width(width):
    from rich.cells import cell_len

    lane = min(width, 160)
    left = (width - lane) // 2
    short = render(assistant_panel("ok", width), width).splitlines()[0]
    assert len(short) - len(short.lstrip()) == left
    assert cell_len(short.strip()) == min(width, 50)

    call = {"name": "inspect", "args": {"code": "x" * width}}
    nested = render(tool_panel(call, width), width).splitlines()
    assert nested[0].startswith(" " * (left + 4) + "╭")
    assert all(cell_len(line.rstrip()) <= left + lane for line in nested)

    text = "界" * 30
    result = ToolMessage(content=f"\x1b[31m{text}\x1b[0m", tool_call_id="1")
    lines = render(tool_panel(call, width, result), width).splitlines()
    assert lines[0].startswith(" " * (left + 4) + "╭")
    assert all(cell_len(line) <= width and "\x1b" not in line for line in lines)
    assert "".join(lines).count("界") == 30

    call["name"] = "execute_in_current_xonsh"
    shell = render(tool_panel(call, width, result), width).splitlines()
    assert shell[0].startswith(" " * (left + 4) + "🐚 > ")
    assert all(cell_len(line.rstrip()) <= left + lane for line in shell)
    assert "".join(shell).count("界") == 30


def test_console_tracks_output_pane_resize_despite_stale_env(monkeypatch):
    import os
    import termios

    from clanker_display import TerminalConsole

    monkeypatch.setenv("COLUMNS", "400")
    master, slave = os.openpty()
    try:
        with os.fdopen(slave, "w") as output:
            console = TerminalConsole(file=output)
            for width in (210, 42):
                termios.tcsetwinsize(output.fileno(), (24, width))
                assert console.width == width
    finally:
        os.close(master)


def test_partial_box_tracks_latest_lines_and_literal_tool_arguments():
    from langchain_core.messages import AIMessageChunk

    from clanker_display import partial_panel

    console = Console(width=55, height=12)
    chunk = AIMessageChunk(
        content="",
        additional_kwargs={
            "reasoning_content": "earliest\n" + "thinking\n" * 40 + "latest"
        },
        tool_call_chunks=[
            {"index": 0, "name": "shell", "args": '{"code":"[red]lit', "id": "one"}
        ],
    )
    preview = render(partial_panel(chunk, console), width=55)
    assert "· streaming" in preview.splitlines()[0]
    assert 'shell {"code":"[red]lit' in preview
    assert "latest" in preview and "earliest" not in preview
    assert len(preview.splitlines()) <= console.height - 5


def test_user_message_stays_in_scrollback_as_a_literal_right_aligned_box():
    from langchain_core.messages import HumanMessage

    output = io.StringIO()
    with TurnDisplay(Console(file=output, width=100)) as display:
        display("user_message", HumanMessage(content="read [red]this[/red]\nthen stop"))
    lines = output.getvalue().splitlines()
    assert lines[0].startswith(" " * 50 + "╭")
    assert "👤 Wes" in lines[0]
    assert "read [red]this[/red]" in lines[1]
    assert "then stop" in lines[2]


@pytest.mark.parametrize("reasoning, content", [
    ("Inspect the active file.", "# Looking now"),
    ("Inspect the active file.", ""),
    ("", "# Looking now"),
    ("", ""),
])
def test_tool_round_keeps_one_assistant_box_before_call(reasoning, content):
    call = {"name": "inspect", "args": {}, "id": "one"}
    output = io.StringIO()
    previews = []
    with TurnDisplay(Console(file=output, width=100), tool_preview=previews.append) as display:
        display("assistant", AIMessage(content=content, tool_calls=[call],
                                      additional_kwargs={"reasoning_content": reasoning}))
        display("tool_start", {"call": call, "index": 0, "total": 1})
        assert "inspect" in previews[-1] and "inspect" not in output.getvalue()
        display("tool_result", ToolMessage(content="Probe finished", tool_call_id="one"))
    rendered = output.getvalue()
    assert rendered.count("Clanker") == int(bool(reasoning or content))
    assert rendered.count("1 tool call") == 1
    sections = [s for s in (reasoning, content, "inspect", "Probe finished") if s]
    assert rendered.count("inspect") == 1
    positions = [rendered.index(s) for s in sections]
    assert positions == sorted(positions)

@pytest.mark.parametrize("value, title", [(True, "🖕 Clanker 🖕"), ("YES", "🖕 Clanker 🖕"), ("0", "✨ Clanker"), (None, "✨ Clanker")])
def test_assistant_titles_follow_shell_vulgar_setting(shell, value, title):
    from langchain_core.messages import AIMessageChunk

    from clanker_display import partial_panel

    if value is None:
        shell.env.pop("WES_VULGAR", None)
    else:
        shell.env["WES_VULGAR"] = value
    assert assistant_panel("ok", 80).title == title
    preview = partial_panel(AIMessageChunk(content="ok"), Console(width=80))
    assert preview.title == f"{title} · streaming"


@pytest.fixture
def iterm_console(shell, monkeypatch):
    from clanker_display import TerminalConsole

    shell.env["WES_VULGAR"] = True
    monkeypatch.setenv("TERM_PROGRAM", "iTerm.app")
    monkeypatch.setenv("TERM_PROGRAM_VERSION", "3.7.11beta1")
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.delenv("STY", raising=False)
    return TerminalConsole(
        file=io.StringIO(), force_terminal=True, color_system="truecolor",
        no_color=False, width=80, height=24,
    )


def test_emoji_upload_once_and_two_cell_panel_titles(iterm_console, tmp_path, monkeypatch):
    image = tmp_path / "test.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(5000))
    monkeypatch.setattr("clanker_display.CLANKER_IMAGE", image)

    import base64
    import re

    from langchain_core.messages import AIMessageChunk
    from prompt_toolkit.utils import get_cwidth
    from rich.cells import cell_len
    from rich.text import Text

    from clanker_display import (
        CLANKER_IMAGE,
        CLANKER_IMAGE_ID,
        IMAGE_CELLS,
        assistant_title,
        partial_panel,
    )

    console = iterm_console
    title = assistant_title(console)
    assert title.plain == IMAGE_CELLS + " Clanker"
    assert cell_len(IMAGE_CELLS) == get_cwidth(IMAGE_CELLS) == 2
    assert title.get_style_at_offset(console, 0).color.get_truecolor().hex == f"#{CLANKER_IMAGE_ID:06x}"
    assert title.get_style_at_offset(console, 7).color is None
    upload = console.file.getvalue()
    assert assistant_title(console) == title
    assert console.file.getvalue() == upload
    packets = re.findall(r"\x1b_G([^;]+);([^\x1b]*)\x1b\\", upload)
    assert f"a=T,U=1,f=100,i={CLANKER_IMAGE_ID},c=2,r=1," in packets[0][0]
    assert all("q=2,m=1" in header for header, _ in packets[:-1])
    assert packets[-1][0].endswith("q=2,m=0")
    assert all(len(data) <= 4096 for _, data in packets)
    assert base64.b64decode("".join(data for _, data in packets)) == CLANKER_IMAGE.read_bytes()

    for width in (32, 50, 80, 160, 241):
        console.width = width
        for panel in (
            assistant_panel("ok", width, title=title),
            partial_panel(AIMessageChunk(content="ok"), console, title=title),
        ):
            with console.capture() as preview:
                console.print(panel)
            assert "\x1b_G" not in preview.get()
            top, _, bottom = Text.from_ansi(preview.get()).plain.splitlines()
            assert IMAGE_CELLS in top
            assert cell_len(top.strip()) == cell_len(bottom.strip()) == min(width, 50)


@pytest.mark.parametrize("fallback", ["plain", "pipe", "tmux", "older", "other", "missing"])
def test_emoji_is_optional_and_never_written_to_plain_output(
    iterm_console, shell, monkeypatch, tmp_path, fallback
):
    from clanker_display import assistant_title

    if fallback == "plain":
        shell.env["WES_VULGAR"] = False
    elif fallback == "pipe":
        iterm_console = type(iterm_console)(file=io.StringIO(), force_terminal=False)
    elif fallback == "tmux":
        monkeypatch.setenv("TMUX", "mux")
    elif fallback == "older":
        monkeypatch.setenv("TERM_PROGRAM_VERSION", "3.4.0")
    elif fallback == "other":
        monkeypatch.setenv("TERM_PROGRAM", "Apple_Terminal")
    elif fallback == "missing":
        monkeypatch.setattr("clanker_display.CLANKER_IMAGE", tmp_path / "missing.png")

    assert assistant_title(iterm_console) == ("✨ Clanker" if fallback == "plain" else "🖕 Clanker 🖕")
    assert not iterm_console.file.getvalue()


@pytest.mark.parametrize("kept, outcome", [(True, "findings kept"), (False, "exploration discarded")])
def test_investigation_label_only_appears_while_exploring(kept, outcome):
    output = io.StringIO()
    with TurnDisplay(Console(file=output, width=100), title="Clanker") as display:
        for event, value in [("investigation", "model"), ("investigation_end", kept)]:
            display(event, value)
            display("assistant", AIMessage(content="looking", tool_calls=[
                {"name": "inspect", "args": {}, "id": "one"}
            ]))
    assert output.getvalue().count("Clanker · Investigating") == 1
    assert output.getvalue().count(f"✓ Investigation finished · {outcome}") == 1
    assert output.getvalue().count("Investigation · started by Clanker") == 1


@pytest.mark.parametrize("width", [64, 100, 220])
def test_investigation_indents_tool_preview_and_result_then_resets(width):
    output = io.StringIO()
    previews = []
    call = {"name": "inspect", "args": {}, "id": "one"}
    with TurnDisplay(Console(file=output, width=width), tool_preview=previews.append) as display:
        for event, value in [("investigation", "automatic"), ("investigation_end", "answer")]:
            display(event, value)
            display("tool_start", {"call": call})
            display("tool_result", ToolMessage(content="ok", tool_call_id="one"))
    columns = [line.index("╭") for line in output.getvalue().splitlines() if "inspect" in line]
    assert columns[0] == columns[1] + 4
    assert [preview.index("╭") for preview in previews] == columns


def test_tool_only_assistant_marks_each_batch_once():
    output = io.StringIO()
    with TurnDisplay(Console(file=output, width=80)) as display:
        display("investigation", "automatic")
        for size in (2, 1):
            display("assistant", AIMessage(content="", tool_calls=[
                {"name": "inspect", "args": {}, "id": str(i)} for i in range(size)
            ]))
    assert [line.rstrip() for line in output.getvalue().splitlines() if "↳" in line] == [
        "    ↳ Assistant · 2 tool calls", "    ↳ Assistant · 1 tool call"]


def test_messages_show_active_panels_or_json_without_replaying(shell):
    import json
    import clanker_mode as cm
    from langchain_core.messages import HumanMessage, SystemMessage

    session = cm.get_session(shell, cm.TRACE_DIR)
    session.add_message(SystemMessage("system instructions"))
    session.turn = 1
    session.add_message(HumanMessage("look here"))
    session.add_message(AIMessage(content="", tool_calls=[
        dict(name="execute_in_current_xonsh", args={"code": "replayed = True"}, id="a"),
        dict(name="lookup", args={"key": "alpha"}, id="b"),
    ]))
    session.add_message(ToolMessage(content="stored result", tool_call_id="a"))
    session.add_message(ToolMessage(content="other result", tool_call_id="b"))
    session.add_message(AIMessage(content="final answer"))
    session.turn = 2
    session.add_message(HumanMessage("rolled back"))
    session.rollback_previous_turn()
    before = session.path.read_bytes()
    raw = io.StringIO()
    assert cm.clank(["manage", "messages"], stdout=raw) == 0
    assert json.loads(raw.getvalue()) == session.outbound_bodies()
    for args in (["manage", "messages", "--show"], ["--messages", "--show"]):
        output = io.StringIO()
        assert cm.clank(args, stdout=output) == 0
        text = output.getvalue()
        for expected in ("╭", "system instructions", "Wes", "look here", "2 tool calls",
                         "replayed = True", "stored result", "other result", "Clanker", "final answer"):
            assert expected in text
        assert "rolled back" not in text
    assert "replayed" not in shell.ctx
    assert session.path.read_bytes() == before
    assert cm.clank(["manage", "messages", "--unknown"], stderr=io.StringIO()) == 2


def test_compact_shows_only_changed_intents_and_keeps_steering():
    from langchain_core.messages import AIMessageChunk, HumanMessage

    output = io.StringIO()
    previews = []
    call = dict(name="execute_in_current_xonsh", args={"code": "secret_command"}, id="a")
    with TurnDisplay(Console(file=output, width=54), compact=True, tool_preview=previews.append) as display:
        display("investigation", "automatic")
        display.show_queued("use local data")
        display("user_message", HumanMessage(content="use local data"))
        display("assistant_partial", AIMessageChunk(content="unmarked narration"))
        for goal in ["Checking the gallery.", "Checking the gallery.", "", "Testing the fix."]:
            display("assistant", AIMessage(content="Intent: " + goal + "\nextra detail" if goal else "silent narration", tool_calls=[call],
                                            additional_kwargs={"reasoning_content": "hidden"}))
            display("tool_start", {"call": call})
            display("tool_result", ToolMessage(content="sensitive output", tool_call_id="a"))
        display("investigation_end", "answer")
        display("assistant", AIMessage(content="final printed by alias"))
    lines = output.getvalue()
    assert lines.count("Checking the gallery.") == lines.count("Testing the fix.") == 1
    assert lines.count("use local data") == 2
    assert not previews
    for hidden in ["secret_command", "sensitive", "hidden", "extra detail", "narration",
                   "automatic", "final printed by alias"]:
        assert hidden not in lines


def test_compact_intent_guidance_is_turn_local_and_auto_investigation_keeps_trace(shell, monkeypatch):
    import clanker_mode as mode

    monkeypatch.setattr(mode, "get_model", lambda *_: pytest.fail("unexpected inference"))

    class Model:
        def bind_tools(self, definitions):
            shell_def = next(d["function"] for d in definitions
                             if d["function"]["name"] == "execute_in_current_xonsh")
            assert ("# Intent:" in shell_def["description"]) == (len(instructions) == 1)
            for definition in definitions:
                schema = definition["function"]["parameters"]
                assert "intent" not in schema.get("properties", {})
            return self

        def invoke(self, messages):
            instructions.append(messages[0].content)
            if len(instructions) == 2:
                call = dict(name="execute_in_current_xonsh", id="a",
                            args={"code": "# Intent: Checking the result.\nprint(314159)"})
                return AIMessage(content="", tool_calls=[call])
            if len(instructions) == 3:
                assert any(m.type == "tool" and m.content.strip() == "314159" for m in messages)
            return AIMessage(content="done")

    instructions = []
    session = mode.get_session(shell, mode.TRACE_DIR)
    model = Model()
    run_agent("hello", shell, model=model)
    assert mode.clank(["--display", "compact"]) == 0
    assert mode.clank(["--display", "bogus"]) == 1
    assert mode.clank(["--auto-investigate", "on"]) == 0
    assert run_agent("test", shell, model=model) == "done"
    assert mode.clank(["--display", "detailed"]) == 0
    run_agent("next", shell, model=model)
    assert instructions[0] == instructions[3] == session.outbound()[0].content
    assert instructions[1] == instructions[2] and "# Intent:" in instructions[1]
    assert "314159" not in str(session.outbound())
    records = read_records(session.path)
    assert "Checking the result." in str(message_bodies(records))
    assert "314159" in str(message_bodies(records))
    assert any(r["type"] == "context_investigation" for r in records)


def test_compact_masks_tool_details_even_when_intent_is_missing_or_multiline():
    output = io.StringIO()
    with TurnDisplay(Console(file=output, width=28), compact=True) as display:
        call = dict(name="fetch", args={"url": "private"}, id="one")
        display("assistant", AIMessage(content="Intent: Checking input " + "x" * 100, tool_calls=[call]))
        display("assistant", AIMessage(content="", tool_calls=[call]))
        display("tool_result", ToolMessage(content="private", tool_call_id="one", status="error"))
        begin = dict(name="begin_investigation", args={"purpose": "Tracing the caller"}, id="two")
        display("assistant", AIMessage(content="", tool_calls=[begin]))
        display("investigation_end", "failed")
    lines = output.getvalue().splitlines()
    assert lines[0].startswith("› Checking input ") and lines[0].endswith("…")
    assert "› Tracing the caller" in lines
    assert "Tool call failed" in output.getvalue()
    assert "Investigation failed" in output.getvalue()
    assert "private" not in output.getvalue()


def test_compact_shell_intent_stops_before_code_and_ignores_narration():
    output = io.StringIO()
    with TurnDisplay(Console(file=output), compact=True) as display:
        for code in ["# Intent: Comparing vectors\nprint('secret')", "print('secret')"]:
            call = dict(name="execute_in_current_xonsh", args={"code": code}, id="one")
            display("assistant", AIMessage(content="Let me explain this", tool_calls=[call]))
    assert output.getvalue().splitlines() == ["› Comparing vectors"]

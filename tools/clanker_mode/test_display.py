import io

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from rich.console import Console

from clanker_display import TurnDisplay, assistant_panel, tool_panel, tool_result_panel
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
    rendered = render(tool_panel(call, 1, 3, 100))
    assert "Tool call 2/3" in rendered
    assert "execute_in_current_xonsh" in rendered
    assert "[red]literal[/red]" in rendered
    assert "value = 42" in rendered
    assert "other:" in rendered
    assert "├" not in rendered  # Indentation, like TreeWrapper.
    result = render(
        tool_result_panel(
            ToolMessage(
                content="[green]literal output[/green]", name="test", tool_call_id="1"
            ),
            100,
        )
    )
    assert "[green]literal output[/green]" in result
    assert "# Heading" in render(assistant_panel("# Heading", 100))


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
    nested = render(tool_panel(call, 0, 1, width), width).splitlines()
    assert nested[0].startswith(" " * (left + 2) + "╭")
    assert all(cell_len(line.rstrip()) <= left + lane for line in nested)

    text = "界" * 30
    result = ToolMessage(content=f"\x1b[31m{text}\x1b[0m", tool_call_id="1")
    lines = render(tool_result_panel(result, width), width).splitlines()
    assert cell_len(lines[0].rstrip()) == left + lane
    assert cell_len(lines[0].strip()) == min(68, width)
    assert all(cell_len(line) <= width and "\x1b" not in line for line in lines)
    assert "".join(lines).count("界") == 30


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
    assert "Clanker · streaming" in preview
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
    with TurnDisplay(Console(file=output, width=100)) as display:
        display("assistant", AIMessage(content=content, tool_calls=[call],
                                      additional_kwargs={"reasoning_content": reasoning}))
        display("tool_start", {"call": call, "index": 0, "total": 1})
        display("tool_result", ToolMessage(content="ok", tool_call_id="one"))
    rendered = output.getvalue()
    assert rendered.count("✨ Clanker") == int(bool(reasoning or content))
    sections = [s for s in (reasoning, content, "Tool call 1/1", "🔧 Tool result") if s]
    positions = [rendered.index(s) for s in sections]
    assert positions == sorted(positions)

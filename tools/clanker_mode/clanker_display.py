"""Shell scrollback for agent work, styled like the chat trace viewer."""

import os
import re
from dataclasses import dataclass
from typing import ClassVar

from rich.console import Console, ConsoleDimensions, Group
from rich.live import Live
from rich.padding import Padding
from rich.panel import Panel
from rich.pretty import Pretty
from rich.table import Table
from rich.text import Text
from rich.tree import Tree
from wes.syntax import syntax

TERMINAL_CONTROLS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


class TerminalConsole(Console):
    @property
    def size(self):
        # COLUMNS and LINES may still describe the pane before a split.
        try:
            columns, rows = os.get_terminal_size(self.file.fileno())
        except (AttributeError, OSError, ValueError):
            return super().size
        if columns and rows:
            return ConsoleDimensions(columns, rows)
        return super().size


class ToolTree(Tree):
    # The viewer's TreeWrapper uses indentation without visible connector lines.
    TREE_GUIDES: ClassVar = [("    ", "    ", "    ", "    ")]


@dataclass
class MessagePanel:
    content: object
    title: str
    color: str
    width: int
    align: str = "left"
    indent: int = 0

    def __rich_console__(self, console, options):
        width = min(self.width, options.max_width)
        lane = min(width, 160)
        left = (width - lane) // 2
        inset = min(self.indent, max(0, lane - 4))
        left += inset
        lane -= inset
        # Use every available cell in narrow splits. On wider terminals leave
        # room across from each bubble, as in the chat viewer.
        limit = min(lane, max(50, round(lane * 0.9)))
        natural = console.measure(self.content, options=options).maximum
        bubble_width = min(limit, max(50, natural + 4))
        panel = Panel(
            self.content,
            title=Text(self.title, style=self.color),
            title_align=self.align,
            border_style=self.color,
            padding=(0, 1),
            width=bubble_width,
        )
        if self.align == "right":
            left += lane - bubble_width
        yield Padding(panel, (0, 0, 0, left), expand=False)


def assistant_title():
    from xonsh.built_ins import XSH

    env = XSH.env if XSH.env is not None else os.environ
    vulgar = str(env.get("WES_VULGAR", "")).lower() in {"1", "true", "yes"}
    return "🖕 Clanker 🖕" if vulgar else "✨ Clanker"


def assistant_panel(answer, width, *, reasoning=""):
    body = syntax(answer, "markdown", word_wrap=True)
    if reasoning:
        rationale = Text(TERMINAL_CONTROLS.sub("", reasoning), style="italic dim")
        body = Group(rationale, Text(), body) if answer else rationale
    return MessagePanel(body, assistant_title(), "yellow", width)


def tool_panel(call, width, result=None):
    arguments = []
    for name, value in call["args"].items():
        if name == "code" and isinstance(value, str):
            arguments.append(syntax(value, "xonsh", word_wrap=True))
        else:
            node = ToolTree(Text(f"{name}:", style="blue"))
            node.add(Pretty(value))
            arguments.append(node)
    command = Table.grid(padding=(0, 1))
    shell = call["name"] == "execute_in_current_xonsh"
    prompt = Text("🐚 >" if shell else ">", style="cyan")
    command.add_column(width=prompt.cell_len)
    command.add_column(overflow="fold" if shell else "ellipsis")
    command.add_row(prompt, Group(*arguments) if arguments else Text("{}"))
    if shell:
        if result is not None:
            command.add_row("", Text.from_ansi(str(result.content)))
        lane = min(width, 160)
        margin = (width - lane) // 2
        inset = min(4, max(0, lane - prompt.cell_len - 2))
        bottom = 1 if result is not None else 0
        return Padding(command, (0, width - lane - margin, bottom, margin + inset), expand=False)
    body = command
    if result is not None:
        body = Group(command, Text(), Text.from_ansi(str(result.content)))
    return MessagePanel(body, call["name"], "yellow", width, indent=4)


def partial_panel(message, console):
    width = console.width
    lane = min(width, 160)
    inner = max(1, min(lane, max(50, round(lane * 0.9))) - 4)
    rows = max(1, console.height - 7)
    limit = inner * rows
    body = Text()

    def append(value, style=""):
        if value:
            if body:
                body.append("\n")
            # Streamed bytes are untrusted literal text, including unfinished escapes.
            value = TERMINAL_CONTROLS.sub("", value[-limit:])
            body.append(value, style=style)

    append(message.additional_kwargs.get("reasoning_content"), "italic dim")
    append(message.text)
    for call in message.tool_call_chunks:
        append(f"{call['name'] or 'Tool call'} {call['args'] or ''}", "cyan")
    lines = body.wrap(console, inner)
    tail = Text("\n").join(lines[-rows:])
    return MessagePanel(tail, f"{assistant_title()} · streaming", "yellow", width)


class TurnDisplay:
    """Render transient model output and permanent execution boxes."""

    def __init__(self, console, *, tool_preview=None):
        self.tool_preview = tool_preview
        self.active_call = None
        self.console = console
        self.steering = None
        self.preview = None
        self.waiting = None

    def __enter__(self):
        return self

    def stop_waiting(self):
        if self.waiting is not None:
            self.waiting.stop()
            self.waiting = None

    def stop_preview(self):
        if self.preview is not None:
            self.preview.stop()
            self.preview = None
        if self.steering is not None:
            self.steering.preview = ""

    def show_preview(self, panel, update_prompt):
        if update_prompt is not None:
            with self.console.capture() as capture:
                self.console.print(panel)
            update_prompt(capture.get())
        elif self.preview is None:
            self.preview = Live(
                panel,
                console=self.console,
                transient=True,
                auto_refresh=False,
                redirect_stdout=False,
                redirect_stderr=False,
            )
            self.preview.start(refresh=True)
        else:
            self.preview.update(panel, refresh=True)

    def __exit__(self, *error):
        self.stop_waiting()
        self.stop_preview()

    def __call__(self, event, payload):
        if event == "thinking":
            if self.waiting is None:
                self.waiting = self.console.status(
                    Text("Clanker is thinking…", style="dim")
                )
                self.waiting.start()
            return
        if event == "user_message":
            self.console.print(
                MessagePanel(
                    Text(TERMINAL_CONTROLS.sub("", payload.text)),
                    "👤 Wes",
                    "cyan",
                    self.console.width,
                    "right",
                )
            )
            return
        self.stop_waiting()
        if event == "assistant_partial":
            panel = partial_panel(payload, self.console)
            update = self.steering.update_preview if self.steering and not self.steering.exit_requested else None
            self.show_preview(panel, update)
            return
        self.stop_preview()
        if event == "assistant":
            # The final answer is rendered once on stdout by the alias.
            reasoning = payload.additional_kwargs.get("reasoning_content")
            if payload.tool_calls and (payload.text or reasoning):
                self.console.print(
                    assistant_panel(payload.text, self.console.width, reasoning=reasoning)
                )
        elif event == "tool_start":
            self.active_call = payload["call"]
            self.show_preview(tool_panel(self.active_call, self.console.width), self.tool_preview)
        elif event == "tool_result":
            self.console.print(tool_panel(self.active_call, self.console.width, payload))
            self.active_call = None
        elif event == "assistant_intermediate":
            self.console.print(assistant_panel(payload.text, self.console.width))

    def show_queued(self, message):
        line = Text("Queued › ", style="cyan")
        line.append(TERMINAL_CONTROLS.sub("", message), style="default")
        self.console.print(line)

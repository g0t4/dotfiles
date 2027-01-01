"""Shell scrollback for agent work, styled like the chat trace viewer."""

import base64
import os
import re
from functools import cached_property
from pathlib import Path
from typing import ClassVar

from rich.console import Console, ConsoleDimensions, Group
from rich.live import Live
from rich.padding import Padding
from rich.pretty import Pretty
from rich.table import Table
from rich.text import Text
from rich.tree import Tree
from wes.diff.apply_patch import render_apply_patch
from wes.printing.message_panel import MessagePanel, tool_batch_marker, tool_count
from wes.syntax import syntax

TERMINAL_CONTROLS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

# Kitty Unicode placeholders: row 0, columns 0 and 1. The foreground RGB
# identifies the image. Rich and prompt_toolkit each measure this as two cells.
IMAGE_CELLS = "\U0010eeee\u0305\u0305\U0010eeee\u0305\u030d"
CLANKER_IMAGE_ID = 0x8FA71F
CLANKER_IMAGE = Path.home() / ".local/sync/emoji" / "clanker-off-by-one.png"


class TerminalConsole(Console):
    @cached_property
    def clanker_icon(self):
        """Upload once per console, outside the text captured for streaming."""
        version = re.match(r"(\d+)\.(\d+)", os.environ.get("TERM_PROGRAM_VERSION", ""))
        if (
            not self.is_terminal
            or self.no_color
            or self.color_system != "truecolor"
            or os.environ.get("TERM_PROGRAM") != "iTerm.app"
            or not version
            or tuple(map(int, version.groups())) < (3, 7)
            or os.environ.get("TMUX")
            or os.environ.get("STY")
        ):
            return None

        try:
            data = base64.b64encode(CLANKER_IMAGE.read_bytes()).decode("ascii")
        except OSError:
            return None

        # A virtual placement follows the text through redraws. Quiet mode
        # keeps protocol replies out of the interactive prompt.
        header = f"a=T,U=1,f=100,i={CLANKER_IMAGE_ID},c=2,r=1,"
        chunks = []
        for start in range(0, len(data), 4096):
            more = int(start + 4096 < len(data))
            chunks.append(f"\033_G{header}q=2,m={more};{data[start:start+4096]}\033\\")
            header = ""
        self.file.write("".join(chunks))
        self.file.flush()
        return Text(IMAGE_CELLS, style=f"#{CLANKER_IMAGE_ID:06x}")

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


def assistant_title(console: TerminalConsole | None = None) -> str | Text:
    from xonsh.built_ins import XSH

    env = XSH.env if XSH.env is not None else os.environ
    vulgar = str(env.get("WES_VULGAR", "")).lower() in {"1", "true", "yes"}
    if not vulgar:
        return "✨ Clanker"
    icon = console.clanker_icon if console is not None else None
    return Text.assemble(icon, " Clanker") if icon else "🖕 Clanker 🖕"


def assistant_panel(answer, width, *, reasoning="", title=None):
    body = syntax(answer, "markdown", word_wrap=True)
    if reasoning:
        rationale = Text(TERMINAL_CONTROLS.sub("", reasoning), style="italic dim")
        body = Group(rationale, Text(), body) if answer else rationale
    return MessagePanel(body, title or assistant_title(), "yellow", width)


def tool_panel(call, width, result=None):
    shell = call["name"] == "execute_in_current_xonsh"
    patch_call = call["name"] == "apply_patch" and isinstance(call["args"].get("patch"), str)
    prompt = Text("🐚 >" if shell else ">", style="cyan")
    lane = min(width, 160)
    margin = (width - lane) // 2
    inset = min(4, max(0, lane - (1 if patch_call else prompt.cell_len + 2)))

    arguments = []
    for name, value in call["args"].items():
        if name == "code" and isinstance(value, str):
            arguments.append(syntax(value, "xonsh", word_wrap=True))
        elif name == "patch" and patch_call:
            preview = render_apply_patch(value, width=lane - inset)
            if preview is None:
                arguments.append(syntax(value, "apply-patch", word_wrap=True))
            else:
                arguments.append(Text.from_ansi(preview.decode().removesuffix("\n"), overflow="fold"))
        else:
            node = ToolTree(Text(f"{name}:", style="blue"))
            node.add(Pretty(value))
            arguments.append(node)
    if patch_call:
        body = Group(Text("apply_patch", style="cyan"), *arguments)
    else:
        command = Table.grid(padding=(0, 1))
        command.add_column(width=prompt.cell_len)
        command.add_column(overflow="fold" if shell else "ellipsis")
        command.add_row(prompt, Group(*arguments) if arguments else Text("{}"))
        body = command
    if result is not None:
        if shell:
            command.add_row("", Text.from_ansi(str(result.content)))
        else:
            body = Group(body, Text(), Text.from_ansi(str(result.content)))
    if shell or patch_call:
        bottom = 1 if result is not None else 0
        return Padding(body, (0, width - lane - margin, bottom, margin + inset), expand=False)
    return MessagePanel(body, call["name"], "yellow", width, indent=4)


def partial_panel(message, console, *, title=None, width=None):
    width = width or console.width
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
    return MessagePanel(tail, (title or assistant_title()) + " · streaming", "yellow", width)


class TurnDisplay:
    """Render transient model output and permanent execution boxes."""

    def __init__(self, console, *, tool_preview=None, title=None, compact=False):
        self.compact = compact
        self.intent = ""
        self.tool_preview = tool_preview
        self.base_title = title
        self.investigating = False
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

    @property
    def width(self):
        if not self.investigating:
            return self.console.width
        return max(1, min(160, self.console.width) - 8)

    def nested(self, panel):
        if not self.investigating:
            return panel
        # Keep the outer lane centered even on wide terminals.
        spare = self.console.width - self.width
        return Padding(panel, (0, spare - spare // 2, 0, spare // 2), expand=False)

    def show_preview(self, panel, update_prompt):
        panel = self.nested(panel)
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

    @property
    def title(self):
        if self.investigating:
            return (self.base_title or assistant_title()) + " · Investigating"
        return self.base_title

    def show_intent(self, message):
        # Only explicitly public labels are safe to render. Calls may carry private data.
        call = message.tool_calls[0]
        first = message.text.strip().partition("\n")[0]
        intent = first.removeprefix("Intent:").strip() if first.startswith("Intent:") else ""
        if call["name"] == "execute_in_current_xonsh":
            code = call["args"].get("code")
            if isinstance(code, str) and code.startswith("# Intent:"):
                intent = code.partition("\n")[0].removeprefix("# Intent:").strip()
        if not intent and call["name"] == "begin_investigation":
            intent = call["args"].get("purpose")
        if not isinstance(intent, str) or not intent:
            if self.intent:
                return
            intent = {
                "apply_patch": "Editing files",
                "slop_grep": "Searching indexed content",
                "fetch": "Reading a source",
            }.get(call["name"], "Working…")
        intent = " ".join(TERMINAL_CONTROLS.sub(" ", intent).split())
        if intent and intent != self.intent:
            self.intent = intent
            line = Text("› ", style="bold cyan")
            line.append(intent, style="cyan")
            line.truncate(min(120, self.console.width), overflow="ellipsis")
            self.console.print(line)

    def __call__(self, event, payload):
        if self.compact:
            if event == "user_message":
                self.intent = ""
            if event == "assistant":
                self.stop_waiting()
                if payload.tool_calls:
                    self.show_intent(payload)
                return
            if event == "tool_result" and payload.status == "error":
                self.console.print(Text("Tool call failed · see /trace", style="yellow"))
                return
            if event == "investigation_end" and payload == "failed":
                self.stop_waiting()
            elif event not in {"thinking", "steering_start", "user_message"}:
                return
        if event == "investigation":
            self.investigating = True
            origin = {"model": "started by Clanker", "automatic": "automatic"}.get(payload, "started by you")
            self.console.print(Text(f"🔎 Investigation · {origin}", style="bold cyan"))
            return
        if event == "investigation_end":
            self.investigating = False
            outcome = "findings kept" if payload else "exploration discarded"
            if payload == "failed":
                self.console.print(Text("Investigation failed · trace kept · check effects before /retry", style="bold red"))
                return
            if payload == "answer":
                outcome = "answer kept"
            self.console.print(Text(f"✓ Investigation finished · {outcome}", style="bold green"))
            return
        if event == "thinking":
            if self.waiting is None:
                self.waiting = self.console.status(
                    Text("Investigation · thinking…" if self.investigating else "Clanker is thinking…", style="dim")
                )
                self.waiting.start()
            return
        if event == "user_message":
            self.print_nested(
                MessagePanel(
                    Text(TERMINAL_CONTROLS.sub("", payload.text)),
                    "👤 Wes",
                    "cyan",
                    self.width,
                    "right",
                )
            )
            return
        self.stop_waiting()
        if event == "assistant_partial":
            panel = partial_panel(payload, self.console, title=self.title, width=self.width)
            update = self.steering.update_preview if self.steering and not self.steering.exit_requested else None
            self.show_preview(panel, update)
            return
        self.stop_preview()
        if event == "assistant":
            # The final answer is rendered once on stdout by the alias.
            reasoning = payload.additional_kwargs.get("reasoning_content")
            if payload.tool_calls and (payload.text or reasoning):
                self.print_nested(
                    assistant_panel(
                        payload.text, self.width, reasoning=reasoning,
                        title=(self.title or assistant_title()) + " · " + tool_count(len(payload.tool_calls)),
                    )
                )
            elif payload.tool_calls:
                marker = tool_batch_marker(len(payload.tool_calls))
                margin = max(0, (self.width - 160) // 2)
                self.print_nested(Padding(marker, (0, 0, 0, margin), expand=False))
        elif event == "tool_start":
            self.active_call = payload["call"]
            self.show_preview(tool_panel(self.active_call, self.width), self.tool_preview)
        elif event == "tool_result":
            self.print_nested(tool_panel(self.active_call, self.width, payload))
            self.active_call = None
        elif event == "assistant_intermediate":
            self.print_nested(assistant_panel(payload.text, self.width, title=self.title))

    def show_queued(self, message):
        line = Text("Queued › ", style="cyan")
        line.append(TERMINAL_CONTROLS.sub("", message), style="default")
        self.print_nested(line)

    def print_nested(self, panel):
        self.console.print(self.nested(panel))


def show_messages(console, messages):
    """Render active context without live previews or replaying tool execution."""
    if not messages:
        console.print(Text("No active messages.", style="dim"))
        return
    display = TurnDisplay(console, title=assistant_title(console))
    pending = {}
    for message in messages:
        if message.type == "human":
            display("user_message", message)
        elif message.type == "ai":
            if message.tool_calls:
                display("assistant", message)
                pending.update((call["id"], call) for call in message.tool_calls)
            else:
                display("assistant_intermediate", message)
        elif message.type == "tool" and message.tool_call_id in pending:
            call = pending.pop(message.tool_call_id)
            console.print(tool_panel(call, console.width, message))
        else:
            label = getattr(message, "role", message.type).title()
            console.print(MessagePanel(Text(TERMINAL_CONTROLS.sub("", message.text)),
                                       label, "magenta", console.width))
    for call in pending.values():
        console.print(tool_panel(call, console.width))

"""Foreground Xonsh worker for one pair conversation."""

import io
import json
import os
import signal
import socket
import subprocess
import sys
from pathlib import Path

from langchain_core.tools import tool
from rich.console import Console

from clanker_display import TurnDisplay, assistant_panel
from clanker_mode import TRACE_DIR, display_mode, run_agent
from clanker_session import Session


def nvim(address, expression):
    result = subprocess.run(
        ["nvim", "--headless", "--server", address, "--remote-expr", expression],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        text=True,
        timeout=4,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Neovim disconnected")
    return result.stdout.strip()


def resolve_editor(pid):
    root = subprocess.check_output(
        [
            "nvim",
            "--headless",
            "-u",
            "NONE",
            "-i",
            "NONE",
            "+lua io.write(vim.fs.dirname(vim.fn.stdpath('run')))",
            "+qa",
        ],
        text=True,
    )
    candidates = list(Path(root).glob(f"*/nvim.{pid}.0"))
    if os.environ.get("NVIM"):
        candidates.append(Path(os.environ["NVIM"]))
    for address in candidates:
        if nvim(str(address), "getpid()") == str(pid):
            return str(address)
    raise ValueError(f"No listening Neovim for PID {pid}. In Neovim use :echo getpid()")


class Pair:
    def __init__(self, address, root, send, receive):
        self.address = address
        self.root = root
        self.send = send
        self.receive = receive
        self.paused = ""
        self.serial = 0
        self.instructions = f"""
Pair mode with Wes in Git worktree {root}. The shell starts at the repo root.
Inspect pair_visible at the start of each request about the code in view.
If the view reports historical=true, use pair_reload before editing from that
view. Its lines show a Git snapshot.
Start at the active cursor and keep changes local. Re-read the view after a pause.
Reason together with Wes. Assume he knows the codebase well unless he says
otherwise. Favor a small, concrete step that you can check quickly. When a doubt
would change what you do next, name it briefly and give Wes room to weigh in
instead of trying to resolve it alone.
Wes drives. Once he says go, make one small requested change, review and check
it, commit it using the usual Clanker author, and pair_reload. Wes watches git
tail and Neovim. Proceed with clear edits without asking for approval again.
When Wes asks to revert, inspect the actual worktree and commits first.
You own this worktree and may stash or
revert work as requested. Wes may save edits while paused. Interrupts can leave
partial tool effects. Inspect before continuing. Respect queued corrections.
While waiting for go, let Wes finish speaking and use read-only research as
needed. After go, ask briefly if the intended change is still unclear. Use
pair_notify for brief editor cues or pair_speak for a few words. Put detail in
the terminal. When asking Wes a question, give him a cue he can hear or see.
A final answer ends your turn until Wes speaks or
types again. Rarely move the view. pair_focus moves it and ends the turn; wait
for Wes to confirm he is ready before continuing. A request to pause ends the
turn immediately. No unattended sequence of refactors.
"""

    def rpc(self, kind, **payload):
        self.serial += 1
        self.send(kind, serial=self.serial, **payload)
        while True:
            reply = self.receive()
            if reply.get("serial") == self.serial:
                return reply["value"]

    def drain(self):
        return self.rpc("drain")

    def editor(self, operation, **args):
        # Vim single-quoted literals escape apostrophes by doubling them.
        arg = json.dumps(args, ensure_ascii=False).replace("'", "''")
        expr = f"""json_encode(luaeval("require('clanker_pair').{operation}(_A)", json_decode('{arg}')))"""
        return json.loads(nvim(self.address, expr))

    def head(self):
        try:
            result = subprocess.run(
                ["git", "rev-parse", "--verify", "HEAD"],
                cwd=self.root,
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        return result.stdout.strip()

    def review_commit(self, previous):
        if previous is None:
            return
        commit = self.head()
        if commit and commit != previous:
            return self.editor("review_commit", root=str(self.root), commit=commit)

    def tools(self):
        @tool
        def pair_visible() -> str:
            """Read visible windows, numbered buffer lines and active cursor in Wes's Neovim."""
            return json.dumps(self.editor("visible"), ensure_ascii=False)

        @tool
        def pair_reload() -> str:
            """Refresh visible files from disk, reporting buffers with unsaved edits."""
            return json.dumps(self.editor("reload"))

        @tool
        def pair_notify(text: str) -> str:
            """Show a short notification in Wes's editor."""
            return self.editor("notify", text=text)

        @tool
        def pair_focus(path: str, line: int) -> str:
            """Show a repo file and line, then pause until Wes responds."""
            file = (self.root / path).resolve()
            file.relative_to(self.root)
            result = self.editor("focus", path=str(file), line=line)
            self.paused = f"Showing {path} at line {line}. Ready?"
            self.editor("notify", text=self.paused)
            return result

        @tool
        def pair_speak(text: str) -> str:
            """Speak a few words to Wes with private dictation muted during playback."""
            if len(text.split()) > 16:
                return "Shorten the spoken cue to 16 words or fewer."
            return self.rpc("speak", text=text)

        return [pair_visible, pair_reload, pair_notify, pair_focus, pair_speak]


def worker(fd, address, width):
    from xonsh.built_ins import XSH
    from xonsh.main import setup

    setup(shell_type="none", env=dict(os.environ), ctx={})
    # Keep external pipelines in this worker's interruptible process group.
    XSH.env["XONSH_INTERACTIVE"] = False
    sock = socket.socket(fileno=fd)
    # Buffered line reads avoid one syscall per byte for long steering messages.
    reader = sock.makefile("rb")

    def receive():
        line = reader.readline()
        if not line:
            raise EOFError
        return json.loads(line)

    def send(kind, **data):
        packet = json.dumps(dict(kind=kind, **data)).encode() + b"\n"
        sock.sendall(packet)

    signal.signal(signal.SIGINT, signal.SIG_IGN)
    pair = Pair(address, Path.cwd(), send, receive)
    session = Session(TRACE_DIR)
    send("trace", path=str(session.path))
    output = io.StringIO()
    console = Console(file=output, width=width, force_terminal=True)

    class Preview:
        exit_requested = False
        preview = ""

        def update_preview(self, rendered):
            send("preview", text=rendered)

    preview = Preview()
    display = TurnDisplay(console, tool_preview=preview.update_preview, compact=display_mode(XSH) == "compact")
    display.steering = preview

    def event(kind, value):
        if kind in {"thinking", "steering_start"}:
            return
        display(kind, value)
        if output.tell():
            send("output", text=output.getvalue())
            output.seek(0)
            output.truncate()

    while True:
        request = receive()
        if request.get("kind") != "ask":
            continue
        pair.paused = ""
        try:
            signal.signal(signal.SIGINT, signal.default_int_handler)
            previous = pair.head()
            send("started")
            answer = run_agent(
                request["text"], XSH, session=session, pair=pair, on_event=event
            )
            try:
                pair.review_commit(previous)
            except Exception as error:
                send("notice", text=f"Could not highlight the latest commit: {error}")
            console.print(assistant_panel(answer, width))
            send("output", text=output.getvalue())
        except KeyboardInterrupt:
            send(
                "notice",
                text="Turn interrupted. Check the worktree for partial changes.",
            )
        except Exception as error:
            send("notice", text=str(error))
        finally:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            output.seek(0)
            output.truncate()
            send("done", paused=bool(pair.paused), usage=session.usage_line())


if __name__ == "__main__":
    worker(int(sys.argv[1]), sys.argv[2], int(sys.argv[3]))

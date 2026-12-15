"""Voice-first pair REPL. The terminal stays responsive while Xonsh runs tools."""

import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
from pathlib import Path

from prompt_toolkit import PromptSession
from prompt_toolkit.application import run_in_terminal
from prompt_toolkit.formatted_text import ANSI, merge_formatted_text
from prompt_toolkit.key_binding import KeyBindings

from clanker_display import TERMINAL_CONTROLS
from clanker_pair_voice import PairVoice
from clanker_pair_worker import resolve_editor


class PairTerminal:
    def __init__(self, console, prompt_io):
        self.console = console
        self.busy = self.started = self.cancelling = False
        self.pending = []
        self.held = []
        self.preview = ""
        self.usage = None
        self.writer = self.process = self.speech = None
        self.voice = PairVoice(self.submit, self.refresh)
        self.prompt = PromptSession(
            key_bindings=self.bindings(),
            bottom_toolbar=self.toolbar,
            erase_when_done=True,
            **prompt_io,
        )

    def refresh(self):
        self.prompt.app.invalidate()

    def toolbar(self):
        label = "steer" if self.busy else "pair"
        detail = TERMINAL_CONTROLS.sub("", self.voice.state)
        usage = f"{self.usage}   " if self.usage else ""
        return (
            f" {label} · mic {detail}   {usage}Shift-F7 voice   "
            f"Esc discard/stop   F9 exit "
        )

    def message(self):
        partial = TERMINAL_CONTROLS.sub("", self.voice.partial)
        return merge_formatted_text(
            [
                ANSI(self.preview),
                f"🎙 {partial}\n" if partial else "",
                "steer › " if self.busy else "pair › ",
            ]
        )

    def print_above(self, text):
        output = self.prompt.app.output

        def render():
            output.write_raw(text.rstrip("\n") + "\n")
            output.flush()

        return run_in_terminal(render)

    def send(self, **data):
        self.writer.write(json.dumps(data).encode() + b"\n")

    def submit(self, text, *, voice=False):
        text = text.strip()
        if not text:
            return
        if not voice and text in {"/exit", "/quit"}:
            self.prompt.app.exit()
            return
        if self.busy:
            self.pending.append(text)
            self.print_above("Queued › " + TERMINAL_CONTROLS.sub("", text))
        else:
            self.busy = True
            self.started = self.cancelling = False
            self.send(kind="ask", text="\n".join([*self.held, text]))
            self.held.clear()
        self.refresh()

    def interrupt(self):
        if self.busy:
            self.cancelling = True
            if self.started:
                os.killpg(self.process.pid, signal.SIGINT)
                if self.speech:
                    self.speech.cancel()

    def bindings(self):
        keys = KeyBindings()

        @keys.add("enter", eager=True)
        def enter(event):
            self.submit(event.current_buffer.text or ("ready" if not self.busy else ""))
            event.current_buffer.reset()

        @keys.add("f19", eager=True)
        def toggle(event):
            event.app.create_background_task(self.voice.enable(not self.voice.enabled))

        @keys.add("escape", eager=True)
        def escape(event):
            if self.voice.state in {"listening", "finalizing"}:
                self.voice.discard = True
                event.app.create_background_task(self.voice.enable(True))
            elif self.busy:
                self.interrupt()
            else:
                event.current_buffer.reset()

        @keys.add("c-c", eager=True)
        def interrupt(event):
            if self.busy:
                self.interrupt()
            else:
                event.current_buffer.reset()

        @keys.add("f9", eager=True)
        @keys.add("c-d", eager=True)
        def exit_pair(event):
            event.app.exit()

        return keys

    async def playback(self, packet):
        try:
            result = await self.voice.speak(packet["text"])
        except asyncio.CancelledError:
            result = "Speech interrupted"
        except Exception as error:
            result = str(error)
        self.send(serial=packet["serial"], value=result)

    async def events(self, reader):
        try:
            while line := await reader.readline():
                packet = json.loads(line)
                kind = packet["kind"]
                if kind == "preview":
                    self.preview = packet["text"]
                elif kind == "output":
                    self.preview = ""
                    await self.print_above(packet["text"])
                elif kind == "notice":
                    await self.print_above(TERMINAL_CONTROLS.sub("", packet["text"]))
                elif kind == "trace":
                    await self.print_above("Pair trace › " + packet["path"])
                elif kind == "started":
                    self.started = True
                    if self.cancelling:
                        self.interrupt()
                elif kind == "drain":
                    self.send(serial=packet["serial"], value=self.pending)
                    self.pending.clear()
                elif kind == "speak":
                    self.speech = self.prompt.app.create_background_task(
                        self.playback(packet)
                    )
                elif kind == "done":
                    self.busy = self.started = False
                    self.preview = ""
                    self.usage = packet.get("usage")
                    if self.pending:
                        text = "\n".join(self.pending)
                        self.pending.clear()
                        if packet["paused"] or self.cancelling:
                            # A pre-pause utterance cannot acknowledge the new view.
                            self.held.append(text)
                            await self.print_above(
                                "Holding queued input until your next message."
                            )
                        else:
                            self.submit(text)
                self.refresh()
            raise RuntimeError("Pair worker disconnected")
        except Exception as error:
            if not self.prompt.app.is_done:
                self.prompt.app.exit(exception=error)

    async def run(self, root, address, env):
        local, remote = socket.socketpair()
        try:
            self.process = await asyncio.create_subprocess_exec(
                sys.executable,
                str(Path(__file__).with_name("clanker_pair_worker.py")),
                str(remote.fileno()),
                address,
                str(self.console.width),
                cwd=root,
                env=env,
                pass_fds=(remote.fileno(),),
                start_new_session=True,
                stdin=subprocess.DEVNULL,
            )
        finally:
            remote.close()
            if self.process is None:
                local.close()
        try:
            reader, self.writer = await asyncio.open_connection(
                sock=local, limit=16 * 1024 * 1024
            )

            def start():
                app = self.prompt.app
                app.create_background_task(self.events(reader))
                app.create_background_task(self.voice.enable(True))

            await self.prompt.prompt_async(self.message, pre_run=start)
        finally:
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(self.process.wait(), 2)
            except TimeoutError:
                os.killpg(self.process.pid, signal.SIGKILL)
                await self.process.wait()
            if self.writer:
                self.writer.close()
                await self.writer.wait_closed()
            await self.voice.close()


def run_pair(pid, xsh, prompt_io, console):
    git = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        text=True,
        capture_output=True,
        check=False,
    )
    if git.returncode:
        raise ValueError(
            "Start pair mode inside the Git worktree Wes wants Clanker to edit."
        )
    root = Path(git.stdout.strip())
    address = resolve_editor(pid)
    console.print(f"Pairing with Neovim {pid} in {root}", markup=False)
    asyncio.run(PairTerminal(console, prompt_io).run(root, address, xsh.env.detype()))
    return 0

"""One private voiced lease across idle input, model streams and tools."""

import asyncio
import json
import os
import socket
import tempfile
from pathlib import Path

from clanker_voice import voiced_socket_path

VOICED_REPO = Path(__file__).resolve().parents[3] / "ask-openai.nvim"


# Run in the voiced environment. Replacing this process for local playback
# keeps Escape able to stop either speaker through the same subprocess handle.
SPEAK_CUE = """\
import os
import sys
from tools.voiced.tts import TTSClient, speak
if TTSClient().health():
    speak(sys.stdin.read())
else:
    os.execl("/usr/bin/say", "say", "-f", "-")
"""


class PairVoice:
    def __init__(self, submit, refresh):
        self.submit = submit
        self.refresh = refresh
        self.state = "off"
        self.partial = ""
        self.enabled = True
        self.writer = self.reader = self.task = self.process = None
        self.lock = asyncio.Lock()
        self.ack = None
        self.command = None
        self.discard = False

    async def connect(self):
        try:
            self.reader, self.writer = await asyncio.open_unix_connection(
                voiced_socket_path()
            )
        except (FileNotFoundError, ConnectionRefusedError):
            # A private child never creates the global socket or installs PTT.
            repo = VOICED_REPO
            local, remote = socket.socketpair()
            try:
                self.process = await asyncio.create_subprocess_exec(
                    str(repo / ".venv/bin/python"),
                    "-m",
                    "tools.voiced",
                    "--private-fd",
                    str(remote.fileno()),
                    cwd=repo,
                    pass_fds=(remote.fileno(),),
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                self.reader, self.writer = await asyncio.open_connection(sock=local)
            except BaseException:
                local.close()
                raise
            finally:
                remote.close()
        self.write("hello")
        hello = json.loads(await asyncio.wait_for(self.reader.readline(), 45) or b"{}")
        if not hello.get("private_handsfree"):
            raise RuntimeError(
                "Private hands-free unavailable. Check voiced and its microphone, or restart an older daemon."
            )
        self.task = asyncio.create_task(self.events())
        await self.control("pair_start")

    def write(self, kind):
        self.writer.write(json.dumps({"type": kind}).encode() + b"\n")

    async def control(self, command):
        self.discard = True
        self.partial = ""
        self.ack = asyncio.get_running_loop().create_future()
        self.command = command
        self.write(command)
        await asyncio.wait_for(self.ack, 12)

    async def events(self):
        try:
            while line := await self.reader.readline():
                event = json.loads(line)
                if event["type"] == "pair_ack":
                    if event.get("command") != self.command:
                        continue
                    self.state = event["state"]
                    self.discard = self.state == "muted"
                    if self.ack and not self.ack.done():
                        self.ack.set_result(None)
                elif event["type"] == "status":
                    self.state = event["state"]
                elif event["type"] == "transcription" and not self.discard:
                    self.partial = event["text"]
                    if event["final"]:
                        self.submit(self.partial, voice=True)
                        self.partial = ""
                elif event["type"] == "error":
                    raise RuntimeError(event["message"])
                self.refresh()
            raise RuntimeError("voiced disconnected")
        except Exception as error:
            self.state = str(error)
            self.enabled = False
            if self.ack and not self.ack.done():
                self.ack.set_exception(error)
            self.refresh()

    async def enable(self, enabled):
        async with self.lock:
            try:
                self.enabled = enabled
                if self.task is None or self.task.done():
                    await self.close()
                    if enabled:
                        self.enabled = True
                        self.state = "starting"
                        self.refresh()
                        await self.connect()
                else:
                    await self.control("pair_arm" if enabled else "pair_mute")
            except Exception as error:
                await self.close()
                self.state = str(error)
                self.enabled = False
            self.refresh()

    async def speak(self, text):
        async with self.lock:
            if self.task is None or self.task.done():
                return "Private microphone unavailable. Use pair_notify."
            if self.enabled and self.state in {"listening", "finalizing"}:
                return "Wes is speaking. Cue skipped."
            try:
                if self.enabled:
                    await self.control("pair_mute")
                with tempfile.TemporaryDirectory(prefix="clanker-speech-") as temp:
                    proc = await asyncio.create_subprocess_exec(
                        str(VOICED_REPO / ".venv/bin/python"),
                        "-c",
                        SPEAK_CUE,
                        cwd=VOICED_REPO,
                        env={**os.environ, "TMPDIR": temp},
                        stdin=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    )
                    try:
                        _, error = await proc.communicate(text.encode())
                    finally:
                        if proc.returncode is None:
                            proc.kill()
                            await proc.wait()
                    return (
                        "Spoken"
                        if proc.returncode == 0
                        else error.decode(errors="replace")[-800:]
                    )
            finally:
                if self.enabled:
                    await self.control("pair_arm")

    async def close(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
        if self.writer:
            self.writer.close()
            await self.writer.wait_closed()
            self.writer = None
        if self.process:
            if self.process.returncode is None:
                self.process.terminate()
            await self.process.wait()
            self.process = None
        self.state = "off"
        self.partial = ""

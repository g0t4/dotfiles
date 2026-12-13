"""Fill the iTerm first prompt or accept selection changes in Pip Rot's own PTY."""

import os

from xonsh.built_ins import XSH
from xonsh.events import events


def _pip_rot_fill(prompter, paths, cwd):
    from prompt_toolkit.document import Document

    args = []
    for path in paths:
        name = os.path.relpath(path, cwd)
        if name.startswith("-"):
            name = "./" + name
        # Xonsh expands $VAR and ~ even in quotes. Python injection keeps those literal.
        args.append(f"@({name!r})" if "$" in name or "~" in name else repr(name))
    text = "".join(" " + arg for arg in args)
    prompter.default_buffer.document = Document(text, cursor_position=0)


def _install_prefill(payload):
    import base64
    from pathlib import Path

    path = Path(os.fsdecode(base64.urlsafe_b64decode(payload)))

    @events.on_ptk_create
    def _prefill(prompter, **_):
        def fill():
            if path.parent.is_dir() and path.parent.samefile("."):
                _pip_rot_fill(prompter, [path], path.parent)

        prompter.app.pre_run_callables.append(fill)


def _install_pip_rot_prompt(fd):
    import asyncio
    import json
    import socket
    from xonsh.dirstack import cd

    channel = socket.socket(fileno=int(fd))
    channel.set_inheritable(False)

    @events.on_ptk_create
    def _connect(prompter, **_):
        pending = bytearray()
        loop = None

        def receive():
            chunk = channel.recv(65536)
            if not chunk:
                loop.remove_reader(channel)
                channel.close()
                return
            pending.extend(chunk)
            while b"\n" in pending:
                line, _, rest = pending.partition(b"\n")
                pending[:] = rest
                cwd, paths = json.loads(line)
                prompter.default_buffer.reset()
                try:
                    if not os.path.samefile(".", cwd):
                        cd([cwd])
                        if not os.path.samefile(".", cwd):
                            raise OSError("Directory did not change")
                        XSH.env["PROMPT_FIELDS"].reset()
                        prompter.message = XSH.shell.shell.prompt_tokens()
                    _pip_rot_fill(prompter, paths, cwd)
                except OSError:
                    prompter.app.invalidate()
                    channel.sendall(b"error\n")
                    continue
                prompter.app.invalidate()
                channel.sendall(b"filled\n")

        def rendered(app):
            nonlocal loop
            if channel.fileno() < 0:
                return
            if app.is_done and loop:
                loop.remove_reader(channel)
                loop = None
                channel.sendall(b"busy\n")
            elif not app.is_done and not loop:
                loop = asyncio.get_running_loop()
                loop.add_reader(channel, receive)
                channel.sendall(b"ready\n")

        prompter.app.after_render += rendered


_payload = XSH.env.pop("PIP_ROT_FILE", None)
if _payload:
    os.environ.pop("PIP_ROT_FILE", None)
    _install_prefill(_payload)
_fd = XSH.env.pop("PIP_ROT_PROMPT_FD", None)
if _fd:
    os.environ.pop("PIP_ROT_PROMPT_FD", None)
    _install_pip_rot_prompt(_fd)

"""Prefill only the first prompt of a Pip Rot terminal."""

import os

from xonsh.built_ins import XSH
from xonsh.events import events


def _install_prefill(payload):
    import base64
    from pathlib import Path

    from prompt_toolkit.document import Document

    path = Path(os.fsdecode(base64.urlsafe_b64decode(payload)))

    @events.on_ptk_create
    def _prefill(prompter, **_):
        def fill():
            # Refuse a relative argument if startup changed the working directory.
            if not path.parent.is_dir() or not path.parent.samefile("."):
                return
            name = "./" + path.name if path.name.startswith("-") else path.name
            # Xonsh expands $VAR and ~ even in quotes. Python injection keeps those literal.
            argument = f"@({name!r})" if "$" in name or "~" in name else repr(name)
            prompter.default_buffer.document = Document(
                " " + argument, cursor_position=0
            )

        prompter.app.pre_run_callables.append(fill)


_payload = XSH.env.pop("PIP_ROT_FILE", None)
if _payload:
    os.environ.pop("PIP_ROT_FILE", None)
    _install_prefill(_payload)

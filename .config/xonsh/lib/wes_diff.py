"""Reusable pieces for comparing command output in Xonsh."""

from __future__ import annotations

import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterable, Iterator


OutputWriter = Callable[[str, Path], None]


@contextmanager
def psub(commands: Iterable[str], writer: OutputWriter) -> Iterator[tuple[Path, ...]]:
    """Materialize command outputs as paths and remove them afterward.

    This is the deterministic-lifetime Xonsh equivalent of Fish's `psub` for
    Python aliases.  The writer keeps command execution policy outside this
    small, testable resource-management primitive.
    """
    paths: list[Path] = []
    try:
        for command in commands:
            descriptor, raw_path = tempfile.mkstemp(prefix="xonsh-psub-")
            os.close(descriptor)
            path = Path(raw_path)
            paths.append(path)
            writer(command, path)
        yield tuple(paths)
    finally:
        for path in paths:
            path.unlink(missing_ok=True)


# Descriptive alias for callers that do not already know Fish's name.
command_output_files = psub


class ProcessSubstitutionFiles:
    """Track pipeline-backed tempfiles until Xonsh finishes the outer command."""

    def __init__(self):
        self.paths: list[Path] = []

    def from_stream(self, stream) -> Path:
        descriptor, raw_path = tempfile.mkstemp(prefix="xonsh-psub-")
        path = Path(raw_path)
        try:
            with os.fdopen(descriptor, "wb") as output:
                while chunk := stream.read(1024 * 1024):
                    if isinstance(chunk, str):
                        chunk = chunk.encode()
                    output.write(chunk)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        self.paths.append(path)
        return path

    def cleanup(self) -> None:
        paths, self.paths = self.paths, []
        for path in paths:
            path.unlink(missing_ok=True)


def last_commands(history: Iterable[str], count: int = 2) -> tuple[str, ...]:
    commands = [
        command.removesuffix("\n") for command in history if command.strip()
    ]
    return tuple(commands[-count:])


def diff_expansion(history: Iterable[str], suffix: str = "") -> str | None:
    commands = last_commands(history)
    if len(commands) != 2:
        return None
    return "diff_two_commands " + " ".join(
        quote_for_xonsh_subproc(command + suffix) for command in commands
    )


def quote_for_xonsh_subproc(command: str) -> str:
    """Quote a whole command for xonsh's subprocess-mode parser.

    ``shlex.quote``'s adjacent-single-quote dance (``'a'"'"'b'``) is valid
    POSIX but xonsh's subprocess parser chokes on two adjacent quoted
    strings, so wrap in triple quotes instead.  A trailing space keeps a
    command ending in ``"`` from closing the triple quote; the capture side
    strips that one space back off.  When the command contains the triple
    delimiter itself, switch to the other triple-quote style (rare), and
    escape the original delimiter inside it.  Newlines cannot live inside a
    single subprocess-mode token, so they become ``\\n`` escapes that
    ``restore_quoted_newline_escapes`` turns back into real newlines.
    """
    if "\n" in command:
        command = command.replace("\n", "\\n")
    if '"""' in command or "'''" in command:
        quote, delimiter = "'", "'''"
    else:
        quote, delimiter = '"', '"""'
    # Backslashes and the quote character are escape-active inside these
    # tokens, so double them up to survive the round trip verbatim.
    escaped = command.replace("\\", "\\\\").replace(quote, "\\" + quote)
    if escaped.endswith(quote):
        # A trailing quote would close the triple quote early; add a space
        # the capture side strips back off.
        escaped += " "
    return f"{quote}{escaped}{quote}"


def strip_subproc_quote_padding(command: str) -> str:
    """Undo the trailing space ``quote_for_xonsh_subproc`` may have added.

    That space is only added when the command's last character is the same
    quote character that wraps it, so removing a trailing space whenever the
    command ends with one is safe for commands produced by the expansion.
    """
    return command[: -1] if command.endswith(" ") else command


def restore_quoted_newline_escapes(command: str) -> str:
    """Make decoded newlines in quoted arguments safe to parse as Xonsh again."""
    source = []
    quote = None
    escaped = False
    for character in command:
        if character == "\n" and quote is not None:
            source.append("\\n")
            escaped = False
            continue
        source.append(character)
        if escaped:
            escaped = False
        elif character == "\\":
            escaped = True
        elif character in {"'", '"'}:
            quote = None if quote == character else character if quote is None else quote
    return "".join(source)


def sanitize_icdiff_label(command: str) -> str:
    # icdiff treats braces in -L labels as {path}/{basename} interpolation.
    return command.replace("\n", "\\n").replace("{", "_").replace("}", "_")


def copied_patch_sides(patch: str) -> tuple[str, str]:
    """Return apply-patch text without removals and without additions."""
    lines = patch.splitlines(keepends=True)
    return (
        "".join(line for line in lines if not line.startswith("-")),
        "".join(line for line in lines if not line.startswith("+")),
    )

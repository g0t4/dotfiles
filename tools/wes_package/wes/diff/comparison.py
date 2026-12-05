"""Replay one saved patch through multiple side-by-side viewers."""

import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .side_by_side import Hunk, patch_sections, render_side_by_side


_TERMINAL_ESCAPES = re.compile(rb"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\))")


def _run(command, *, patch=None, codes=(0,)) -> bytes:
    env = os.environ.copy()
    env.pop("NO_COLOR", None)
    result = subprocess.run(command, input=patch, stdin=subprocess.DEVNULL if patch is None else None,
                            capture_output=True, env=env)
    if result.returncode not in codes or (result.returncode and result.stderr and not result.stdout):
        message = result.stderr.decode(errors="replace").strip()
        raise ValueError(message or f"exited with status {result.returncode}")
    return result.stdout


def _delta(executable, patch, width):
    return _run([executable, "--side-by-side", "--line-numbers", "--paging=never", f"--width={width}"], patch=patch)


def _icdiff(executable, patch, width):
    output = []
    had_hunk = False
    with TemporaryDirectory(prefix="wes-diff-replay-") as directory:
        before = Path(directory) / "before"
        after = Path(directory) / "after"
        for section in patch_sections(patch.decode("utf-8", errors="surrogateescape")):
            if not isinstance(section, Hunk):
                if section.startswith(("diff --git ", "--- ", "+++ ")):
                    output.append(section.encode("utf-8", errors="surrogateescape"))
                continue
            had_hunk = True
            for path, lines in ((before, section.old), (after, section.new)):
                source = "".join(line.text if line.no_newline else line.text + "\n" for line in lines)
                path.write_bytes(source.encode("utf-8", errors="surrogateescape"))
            output.append(section.header.encode("utf-8", errors="surrogateescape"))
            output.append(_run([executable, "--whole-file", "--no-headers", f"--cols={width}",
                                before, after], codes=(0, 1)).rstrip(b"\n"))
    if not had_hunk:
        output.append(b"No text hunks to compare.")
    return b"\n".join(output)


def render_comparison(patch: bytes, *, width: int, colored: bool, word_diff: bool) -> bytes:
    wes = render_side_by_side(patch, width=width, colored=colored, word_diff=word_diff)
    sections = [b"=== Wes ===\n" + wes.rstrip(b"\n")]
    for name, command, render in (("Delta", "delta", _delta), ("icdiff (saved hunks)", "icdiff", _icdiff)):
        executable = shutil.which(command)
        if executable is None:
            output = f"{command} is not installed.".encode()
        else:
            try:
                output = render(executable, patch, width)
            except (OSError, ValueError) as error:
                output = f"Could not render with {command}. {error}".encode()
        if not colored:
            output = _TERMINAL_ESCAPES.sub(b"", output)
        sections.append(f"=== {name} ===\n".encode() + output.strip(b"\n"))
    separator = f"\n\n{'─' * width}\n\n".encode()
    return separator.join(sections) + b"\n"

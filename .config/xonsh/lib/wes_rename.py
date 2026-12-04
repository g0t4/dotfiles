"""Safe interactive rename helper.

The ``rn`` command lets you rename a file (or directory) by typing the source
path only once.  It shows you the absolute source path, opens your editor with
that path pre-filled so you can edit any part of it (filename, parent
directories, even move it across the filesystem), and then safely moves it:

* If the target already exists, the rename is refused (unless ``--force``).
* Parent directories of the target are created with ``mkdir -p``.
* The target cannot equal the source (no-op) unless ``--force``.

Usage:

    rn foo.txt                  # interactive (editor pre-filled)
    rn foo.txt new/bar.txt      # non-interactive
    rn --force foo.txt exists   # overwrite an existing target
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def absolutize(path: str | Path, *, base: Path | None = None) -> Path:
    """Expand ``~``/env vars and make a path absolute relative to ``base``.

    Symlinks are not resolved; the literal path is kept so the user sees what
    they typed (minus ``~`` expansion and relative-to-base resolution).
    """
    expanded = os.path.expandvars(os.path.expanduser(str(path)))
    candidate = Path(expanded)
    if not candidate.is_absolute():
        candidate = (base or Path.cwd()) / candidate
    return candidate


def renamed_target(source: Path, target: Path, *, force: bool = False) -> Path:
    """Validate a rename request and return the resolved target.

    Raises ``ValueError`` with a human-readable message when the request is
    invalid (source missing, target exists, no-op, directory edge cases).
    """
    if not source.exists():
        raise ValueError(f"source does not exist: {source}")

    target = Path(os.path.expanduser(str(target)))
    if not target.is_absolute():
        # Resolve the target relative to the source's parent so a path like
        # ``rn foo.txt renamed.txt`` stays next to the source.
        target = source.parent / target

    if target == source:
        if not force:
            raise ValueError("target is the same as source (nothing to do)")

    if target.exists() and not force:
        raise ValueError(f"target already exists: {target} (use --force to overwrite)")

    return target


def rename_file(source: Path, target: Path, *, force: bool = False) -> Path:
    """Move ``source`` to ``target``, creating parent directories as needed.

    Returns the resolved target on success.  Raises ``OSError`` on failure.
    """
    target = renamed_target(source, target, force=force)
    # mkdir -p is idempotent; it does nothing when the parent already exists.
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(target))
    return target


def _editor_command(editor: str) -> list[str]:
    """Split $EDITOR into a command while respecting simple quotes."""
    import shlex

    return shlex.split(editor)


def _launch_editor(path: Path, editor: str | None = None, *, err=None) -> int:
    """Launch the user's editor on ``path`` and wait for it to exit."""
    err = err or sys.stderr
    editor = editor or os.environ.get("VISUAL") or os.environ.get("EDITOR") or "vi"
    command = _editor_command(editor) + [str(path)]
    # For nvim/vim, start in insert mode so the pre-filled path is immediately
    # editable without pressing a mode key first.
    if command[0].split("/")[-1] in ("nvim", "vim"):
        command.insert(1, "+startinsert")
    try:
        completed = subprocess.run(command)
    except FileNotFoundError:
        print(f"rn: editor not found: {editor}", file=err)
        return 1
    return completed.returncode


def _prompt_in_editor(
    source: Path, *, editor: str | None = None, err=None
) -> Path | None:
    """Open an editor pre-filled with the absolute source path.

    Returns the edited path, or ``None`` if the edit was cancelled/empty.
    """
    err = err or sys.stderr
    fd, tmp_name = tempfile.mkstemp(suffix=".rn")
    os.close(fd)
    tmp = Path(tmp_name)
    # Use a .txt suffix so nvim does not misdetect the filetype (e.g. Rails .rn).
    os.rename(tmp_name, tmp_name + ".txt")
    tmp = Path(tmp_name + ".txt")
    try:
        tmp.write_text(str(source) + "\n")
        rc = _launch_editor(tmp, editor=editor, err=err)
        if rc != 0:
            print(f"rn: editor exited with status {rc}", file=err)
            return None
        content = tmp.read_text().strip()
    finally:
        tmp.unlink(missing_ok=True)

    if not content:
        print("rn: no new path entered", file=err)
        return None
    return Path(content)


def rn(args: list[str], stdin=None, stdout=None, stderr=None, **_) -> int:
    """Entry point for the ``rn`` alias."""
    out = stdout or sys.stdout
    err = stderr or sys.stderr

    if args and args[0] in ("--help", "-h"):
        print(
            "usage: rn [--force] <source> [<target>]\n\n"
            "Rename a file or directory safely.\n\n"
            "  <source>            the existing file/directory to rename\n"
            "  <target>            optional explicit target path\n"
            "                      (omit to edit the absolute path in $EDITOR)\n"
            "  --force, -f         allow overwriting an existing target\n\n"
            "Without <target>, the absolute source path is opened in your editor;\n"
            "edit any part of it (filename, parent dirs, even move it) and save.\n"
            "Parent directories are created automatically; existing targets are\n"
            "never overwritten unless --force is given.",
            file=out,
        )
        return 0

    force = False
    positional = []
    for arg in args:
        if arg in ("--force", "-f"):
            force = True
        else:
            positional.append(arg)

    if not positional:
        print("usage: rn [--force] <source> [<target>]", file=err)
        return 2

    source = absolutize(positional[0])
    if not source.exists():
        print(f"rn: source does not exist: {source}", file=err)
        return 1

    print(f"source: {source}", file=out)

    if len(positional) >= 2:
        target = Path(positional[1])
    else:
        target = _prompt_in_editor(source, err=err)
        if target is None:
            return 1
        print(f"target: {target}", file=out)

    try:
        result = rename_file(source, target, force=force)
    except ValueError as error:
        print(f"rn: {error}", file=err)
        return 1
    except OSError as error:
        print(f"rn: {error}", file=err)
        return 1

    print(f"renamed to: {result}", file=out)
    return 0

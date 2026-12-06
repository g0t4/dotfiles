"""Generate unified patches and render them through Wes syntax highlighting."""

from collections.abc import Sequence
from os import PathLike
import subprocess


ALGORITHMS = ("myers", "minimal", "patience", "histogram")
PATCH_OPTIONS = ("--no-color", "--no-ext-diff", "--no-textconv")


def git_patch(paths: Sequence[str | PathLike[str]] = (), *, algorithm: str | None = None) -> bytes:
    """Ask Git for the working-tree diff or a comparison of two paths."""
    command = ["git", "--no-pager", "diff", *PATCH_OPTIONS]
    if algorithm is not None:
        command.append(f"--diff-algorithm={algorithm}")
    if paths:
        command.extend(("--no-index", "--", *paths))
    result = subprocess.run(command, capture_output=True)
    compared = paths and result.returncode == 1 and result.stdout
    if result.returncode != 0 and not compared:
        raise ValueError(result.stderr.decode(errors="replace").strip() or "git diff failed")
    return result.stdout


def render_patch(patch: bytes) -> bytes:
    """Add Wes diff colors to a UTF-8 patch when Neovim can highlight it."""
    from wes.syntax.highlighting import highlight_source

    if not patch or b"\0" in patch:
        return patch
    try:
        text = patch.decode("utf-8")
    except UnicodeDecodeError:
        return patch
    rendered = highlight_source(text, "diff")
    if rendered.backend == "neovim":
        return rendered.ansi().encode("utf-8")
    return patch

"""Generate unified patches and render them through Wes syntax highlighting."""

from collections.abc import Sequence
from os import PathLike
import re
import subprocess


ALGORITHMS = ("myers", "minimal", "patience", "histogram")
PATCH_OPTIONS = ("--no-color", "--no-ext-diff", "--no-textconv")


def git_patch(
    paths: Sequence[str | PathLike[str]] = (), *, algorithm: str | None = None,
    staged: bool = False, worktree: bool = False, function_context: bool = False
) -> bytes:
    """Ask Git for a working-tree, staged, or two-path diff."""
    command = ["git", "--no-pager", "diff", *PATCH_OPTIONS]
    if algorithm is not None:
        command.append(f"--diff-algorithm={algorithm}")
    if function_context:
        command.append("--function-context")
    if staged:
        command.extend(("--staged", "--", *paths))
    elif worktree:
        command.extend(("--", *paths))
    elif paths:
        command.extend(("--no-index", "--", *paths))
    result = subprocess.run(command, capture_output=True)
    compared = not (staged or worktree) and paths and result.returncode == 1 and result.stdout
    if result.returncode != 0 and not compared:
        raise ValueError(result.stderr.decode(errors="replace").strip() or "git diff failed")
    return result.stdout


def terminal_style(*, syntax=False, word_diff=True, line_bg=False, changed_bg=None,
                   dim_context=None, dim_unchanged=None, dim_changed=False):
    """Resolve wes-diff CLI defaults for unified and side-by-side terminal renderers."""
    dim_shared = syntax and not dim_changed
    return dict(
        dim_changed=dim_changed, word_diff=word_diff, syntax=syntax, line_bg=line_bg,
        changed_bg=(syntax and not line_bg) if changed_bg is None else changed_bg,
        dim_context=dim_shared if dim_context is None else dim_context,
        dim_unchanged=dim_shared if dim_unchanged is None else dim_unchanged,
    )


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


_SGR = re.compile(rb"\x1b\[[\d;:]*m")
_HUNK_RANGE = re.compile(rb"^((?:" + _SGR.pattern + rb")*@@) -\d+(?:,\d+)? \+\d+(?:,\d+)? @@")


def render_color_only(patch: bytes, *, word_diff: bool = True, compact_headers: bool = False) -> bytes:
    """Style Git's display patch while preserving its row positions."""
    rendered = _recolor_patch(patch, word_diff=word_diff)
    return _compact_patch_headers(rendered) if compact_headers else rendered


def _recolor_patch(patch: bytes, *, word_diff: bool) -> bytes:
    plain = _SGR.sub(b"", patch)
    try:
        rendered = render_patch(plain)
    except (OSError, ValueError):
        return patch
    if rendered == plain or _SGR.sub(b"", rendered) != plain:
        return patch
    if word_diff:
        from .side_by_side import emphasize_patch_words

        try:
            emphasized = emphasize_patch_words(plain, rendered)
        except (OSError, ValueError):
            return rendered
        if _SGR.sub(b"", emphasized) == plain:
            return emphasized
    return rendered


def _compact_patch_headers(patch: bytes) -> bytes:
    lines = patch.split(b"\n")
    in_file_header = False
    for row, line in enumerate(lines):
        plain = _SGR.sub(b"", line)
        if plain.startswith(b"@@ "):
            # Git uses the filter's full display header when it has no range.
            lines[row] = _HUNK_RANGE.sub(rb"\1", line)
            in_file_header = False
        elif plain.startswith(b"diff --git "):
            in_file_header = True
        elif in_file_header and (old := re.fullmatch(rb'--- ("?)a/(.+)', plain)):
            if row + 1 < len(lines) and _SGR.sub(b"", lines[row + 1]) == b"+++ " + old[1] + b"b/" + old[2]:
                lines[row] = b""
            in_file_header = False
    return b"\n".join(lines)

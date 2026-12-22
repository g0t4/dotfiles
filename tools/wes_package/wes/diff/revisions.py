"""Build patches for Git commits and two-dot ranges."""

from collections.abc import Iterator, Sequence
import subprocess

from . import PATCH_OPTIONS


def _git(*args: str) -> bytes:
    result = subprocess.run(["git", "--no-pager", *args], capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip() or f"git {args[0]} failed")
    return result.stdout


def _resolve(ref: str) -> str:
    return _git("rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").decode().strip()


def _commit_patch(commit: str, options: list[str], paths: Sequence[str]) -> tuple[str, bytes]:
    format_options = ("--format=%h %s%x00", "--encoding=UTF-8", "--no-show-signature")
    output = _git("show", *format_options,
                  "--root", "--diff-merges=first-parent",
                  "--patch", *options, commit, "--", *paths)
    if not output:
        output = _git("show", "-s", *format_options, commit, "--")
    label, _, patch = output.partition(b"\0")
    return f"Commit {label.decode(errors='replace')}", patch.lstrip(b"\n")


def revision_patches(
    ref: str | None, *, last: int | None = None, view: str, algorithm: str | None, paths: Sequence[str] = (),
    function_context: bool = False,
) -> Iterator[tuple[str, bytes]]:
    options = [*PATCH_OPTIONS, "--no-relative"]
    if function_context:
        options.append("--function-context")
    if algorithm:
        options.append(f"--diff-algorithm={algorithm}")

    if last is not None:
        commits = _git("rev-list", f"--max-count={last}", "HEAD", "--", *paths)
        for commit in commits.decode().splitlines():
            yield _commit_patch(commit, options, paths)
        return
    assert ref is not None
    start, dots, end = ref.partition("..")
    if not dots:
        yield _commit_patch(_resolve(ref), options, paths)
        return
    if end.startswith(".") or ".." in end:
        raise ValueError("use a two-dot range such as HEAD~3..HEAD")

    start, end = start or "HEAD", end or "HEAD"
    before, after = _resolve(start), _resolve(end)
    if view in ("both", "commits"):
        commits = _git("rev-list", "--reverse", "--topo-order", f"{before}..{after}", "--").decode().splitlines()
        if not commits:
            yield f"Commits in {start}..{end}", b""
        for commit in commits:
            yield _commit_patch(commit, options, paths)
    if view in ("both", "net"):
        yield f"Net diff {start}..{end}", _git("diff", "--patch", *options, before, after, "--", *paths)

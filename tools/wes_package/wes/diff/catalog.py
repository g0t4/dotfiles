"""Store exact patches alongside notes about how they were displayed."""

import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

BUILTIN_CASES = Path(__file__).with_name("cases")
_CASE_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def local_cases() -> Path:
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    return state / "wes" / "diff" / "cases"


def case_path(root: Path, name: str) -> Path:
    if not _CASE_NAME.fullmatch(name):
        raise ValueError("case names use lowercase letters, numbers, and single hyphens")
    return root / name


def replay_names(root: Path | None = None) -> list[str]:
    roots = (root,) if root is not None else (local_cases(), BUILTIN_CASES)
    return sorted({
        patch.parent.name
        for directory in roots
        for patch in directory.glob("*/input.patch")
        if _CASE_NAME.fullmatch(patch.parent.name) and patch.is_file()
    })


def capture_case(
    root: Path,
    name: str,
    patch: bytes,
    *,
    tool: str,
    command: str,
    problem: str,
    expect: str | None = None,
) -> Path:
    import yaml

    if not patch:
        raise ValueError("the patch is empty")
    destination = case_path(root, name)
    root.mkdir(parents=True, exist_ok=True)
    notes = {"tool": tool, "command": command, "problem": problem}
    if expect is not None:
        notes["expect"] = expect

    # Publish the two files together. A concurrent capture of the same name
    # sees a nonempty destination and cannot replace it.
    with TemporaryDirectory(dir=root) as scratch:
        staging = Path(scratch) / name
        staging.mkdir()
        (staging / "input.patch").write_bytes(patch)
        (staging / "case.yaml").write_text(
            yaml.safe_dump(notes, sort_keys=False, allow_unicode=True), encoding="utf-8",
        )
        if destination.exists():
            raise FileExistsError(f"diff case already exists: {destination}")
        staging.rename(destination)
    return destination


def read_case(name: str, root: Path | None = None) -> bytes:
    path = case_path(root if root is not None else local_cases(), name)
    if root is None and not path.exists():
        path = case_path(BUILTIN_CASES, name)
    return (path / "input.patch").read_bytes()

"""toml_query - a jq-like query tool for TOML files.

Given a dotted path into a TOML document it prints the value(s) found. Bare keys
name a TOML table, and a following sequence of keywords acts like a mini query
language for the content of that table (or of a whole file when invoked as
``toml_query .``).

Usage examples:
    toml_query project.scripts pyproject.toml
    toml_query project.dependencies pyproject.toml
    toml_query project pyproject.toml
    toml_query . pyproject.toml

The path uses dots as separators. No implicit "root table" is required; the
first token may be a top-level key, or "." to start from the root.

Output is plain text (one value per line) for scalar values, arrays, and
tables, with TOML-ish rendering suitable for humans and for further piping.
This is a pure-stdlib tool: it reads with ``tomllib`` (Python 3.11+).
"""

from __future__ import annotations

import sys
from typing import Any, Iterator

try:
    import tomllib
except ImportError:  # pragma: no cover - Python < 3.11
    tomllib = None


class TomlQueryError(ValueError):
    """Raised for a bad path, missing key, or unusable file."""


def _load(path: str) -> dict:
    if tomllib is None:
        raise TomlQueryError("tomllib requires Python 3.11+")
    with open(path, "rb") as handle:
        return tomllib.load(handle)


def _split_path(path: str) -> list[str]:
    if path == ".":
        return []
    if not path:
        raise TomlQueryError("empty path; use '.' for the root table")
    parts = path.split(".")
    for part in parts:
        if not part:
            raise TomlQueryError(f"invalid path: {path!r}")
    return parts


def resolve(data: dict, path: str) -> Any:
    """Return the value at ``path`` within ``data``."""
    current: Any = data
    for part in _split_path(path):
        if not isinstance(current, dict):
            raise TomlQueryError(
                f"cannot index {type(current).__name__} with {part!r}"
            )
        try:
            current = current[part]
        except KeyError:
            raise TomlQueryError(f"no such key: {part!r}")
    return current


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, str):
        return value
    return str(value)


def _render_stream(values: Iterator[Any]) -> Iterator[str]:
    """Yield one line per value, following a value into nested collections."""
    for value in values:
        if isinstance(value, dict):
            # A table is rendered as one key = value line per member, so the
            # entries of e.g. ``project.scripts`` come out one per line.
            for key, member in value.items():
                if isinstance(member, (dict, list)):
                    yield f"{key} = {_render_nested(member)}"
                else:
                    yield f"{key} = {_scalar(member)}"
        elif isinstance(value, list):
            yield _render_nested(value)
        else:
            yield _scalar(value)


def _render_nested(value: Any) -> str:
    if isinstance(value, dict):
        return "{" + ", ".join(
            f"{key} = {_render_nested(member) if isinstance(member, (dict, list)) else _scalar(member)}"
            for key, member in value.items()
        ) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(
            _render_nested(item) if isinstance(item, (dict, list)) else _scalar(item)
            for item in value
        ) + "]"
    return _scalar(value)


def query(text: str, path: str) -> list[str]:
    """Run a query against TOML text (not a file), returning rendered lines."""
    import io

    data = tomllib.loads(text)
    value = resolve(data, path)
    if isinstance(value, (dict, list)):
        return list(_render_stream([value]))
    return [_scalar(value)]


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    if argv[0] in ("-v", "--version"):
        print("toml_query 0.1.0")
        return 0
    if len(argv) != 2:
        print("usage: toml_query <path> <file.toml>", file=sys.stderr)
        return 2
    path, filename = argv
    try:
        data = _load(filename)
        value = resolve(data, path)
    except (OSError, TomlQueryError) as error:
        print(f"toml_query: {error}", file=sys.stderr)
        return 1
    for line in _render_stream([value]):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

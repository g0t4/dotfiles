"""toml_query - a jq-like query tool for TOML files.

Given a dotted path into a TOML document it prints the value(s) found. Bare keys
name a TOML table, and a following sequence of keywords acts like a mini query
language for the content of that table (or of a whole file when invoked as
``toml_query .``).

Usage examples:
    toml_query project.scripts pyproject.toml
    toml_query pyproject.toml project.scripts  # flipped: file first, path last
    toml_query project.scripts keys pyproject.toml
    toml_query project.dependencies pyproject.toml
    toml_query project pyproject.toml
    toml_query . pyproject.toml
    cat pyproject.toml | toml_query project.scripts  # read from stdin

The path uses dots as separators. No implicit "root table" is required; the
first token may be a top-level key, "." to start from the root, or a leading
"." to mark the path as literal (so a table key named ``keys`` can be reached
with ``.keys`` rather than the ``keys`` operation).

A trailing ``keys`` (after a space or dot) is a jq-style operation that lists
the key names of the table at the preceding path. ``keys`` alone lists the
root table's keys.

Output is plain text (one value per line) for scalar values, arrays, and
tables, with TOML-ish rendering suitable for humans and for further piping.
Tables and arrays are expanded across indented lines by default so they are
readable; pass ``-c``/``--compact`` to render them on a single line (like
``jq -c``). On a live terminal the output is colorized with wes.syntax's TOML
palette; piped output stays clean for downstream tools.
This is a pure-stdlib tool: it reads with ``tomllib`` (Python 3.11+).
"""

from __future__ import annotations

import sys
import json
from pathlib import Path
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


def _load_stream(stream: Any) -> dict:
    """Parse TOML from a text stream (stdin), returning the root table."""
    if tomllib is None:
        raise TomlQueryError("tomllib requires Python 3.11+")
    return tomllib.loads(stream.read())


def _is_file_path(arg: str) -> bool:
    """Heuristic for whether an argv entry names a TOML file on disk."""
    if arg.endswith(".toml"):
        return True
    path = Path(arg)
    return path.exists()


def _split_path(path: str) -> tuple[list[str], bool]:
    """Return ``(parts, want_keys)`` for a path.

    A leading ``.`` marks the path as literal, so every segment is a key name
    and the ``keys`` operation is disabled (letting you reach a literal ``keys``
    key). Otherwise a trailing ``keys`` token (space-delimited) requests the
    key-names list, e.g. ``project.scripts keys`` or just ``keys``.
    """
    # A bare ``.`` (with or without leading-dot form) is the root.
    if path == ".":
        return [], False
    literal = path.startswith(".")
    if literal:
        path = path[1:]
    tokens = path.split()
    want_keys = False
    if not literal and tokens and tokens[-1] == "keys":
        want_keys = True
        tokens = tokens[:-1]
    if not tokens and want_keys:
        # ``keys`` alone means the root table.
        return [], want_keys
    path = ".".join(tokens)
    if not path:
        raise TomlQueryError("empty path; use '.' for the root table")
    parts = path.split(".")
    for part in parts:
        if not part:
            raise TomlQueryError(f"invalid path: {path!r}")
    return parts, want_keys


def resolve(data: dict, path: str) -> Any:
    """Return the value at ``path`` within ``data``."""
    current: Any = data
    parts, _ = _split_path(path)
    for part in parts:
        if not isinstance(current, dict):
            raise TomlQueryError(
                f"cannot index {type(current).__name__} with {part!r}"
            )
        try:
            current = current[part]
        except KeyError:
            raise TomlQueryError(f"no such key: {part!r}")
    return current


def resolve_keys(data: dict, path: str) -> list[str]:
    """Return the key names of the table at ``path`` (jq-style ``keys``)."""
    parts, want_keys = _split_path(path)
    current = resolve(data, ".".join(parts) if parts else ".")
    if not isinstance(current, dict):
        raise TomlQueryError(f"cannot list keys of {type(current).__name__}")
    return sorted(current.keys())


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, str):
        return json.dumps(value)
    return str(value)


def _render_nested(value: Any, indent: int = 0, compact: bool = False) -> str:
    """Render a nested table/array/scalar, indenting when ``compact`` is false.

    In compact mode the whole value is a single line (TOML-ish, jq's ``-c``).
    Otherwise nested tables and arrays are expanded onto multiple indented
    lines so the output is readable.
    """
    if isinstance(value, dict):
        if not value:
            return "{}"
        if compact:
            inner = ", ".join(
                f"{key} = {_render_nested(member, 0, True)}"
                for key, member in value.items()
            )
            return "{" + inner + "}"
        pad = "  " * indent
        lines = []
        for key, member in value.items():
            rendered = _render_nested(member, indent + 1, compact)
            lines.append(f"{pad}  {key} = {rendered}")
        return "{\n" + "\n".join(lines) + "\n" + pad + "}"
    if isinstance(value, list):
        if not value:
            return "[]"
        if compact:
            inner = ", ".join(_render_nested(item, 0, True) for item in value)
            return "[" + inner + "]"
        pad = "  " * indent
        lines = [
            f"{pad}  {_render_nested(item, indent + 1, compact)}"
            for item in value
        ]
        body = "\n".join(line if i == len(lines) - 1 else line + "," for i, line in enumerate(lines))
        return "[\n" + body + "\n" + pad + "]"
    return _scalar(value)


def _render_stream(values: Iterator[Any], compact: bool = False) -> Iterator[str]:
    """Yield one line per value, following a value into nested collections."""
    for value in values:
        if isinstance(value, dict):
            if compact:
                # A queried table collapses to one compact line, like jq's -c.
                yield _render_nested(value, 0, True)
                continue
            # A table is rendered as one key = value line per member, so the
            # entries of e.g. ``project.scripts`` come out one per line.
            for key, member in value.items():
                if isinstance(member, (dict, list)):
                    yield f"{key} = {_render_nested(member)}"
                else:
                    yield f"{key} = {_scalar(member)}"
        elif isinstance(value, list):
            yield _render_nested(value, 0, compact)
        else:
            yield _scalar(value)


def query(text: str, path: str, compact: bool = False) -> list[str]:
    """Run a query against TOML text (not a file), returning rendered lines."""
    data = tomllib.loads(text)
    parts, want_keys = _split_path(path)
    if want_keys:
        return resolve_keys(data, path)
    value = resolve(data, path)
    if isinstance(value, (dict, list)):
        return list(_render_stream([value], compact=compact))
    return [_scalar(value)]


def main(
    argv: list[str] | None = None,
    stdin: Any = sys.stdin,
    stdout: Any = None,
) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    compact = False
    if "--compact" in argv or "-c" in argv:
        compact = True
        argv = [arg for arg in argv if arg not in ("-c", "--compact")]
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    if argv[0] in ("-v", "--version"):
        print("toml_query 0.1.0")
        return 0
    if len(argv) == 1:
        # Read TOML from stdin when the file argument is omitted.
        path = argv[0]
        filename = None
    elif len(argv) == 2:
        # Allow both `toml_query <path> <file>` and `toml_query <file> <path>`.
        # A leading file (e.g. `pyproject.toml .`) lets you edit the query path
        # without arrowing back over the filename.
        if _is_file_path(argv[0]):
            filename, path = argv
        else:
            path, filename = argv
    else:
        print("usage: toml_query <path> [file.toml]  # omitting file reads stdin", file=sys.stderr)
        return 2
    try:
        data = _load(filename) if filename is not None else _load_stream(stdin)
        parts, want_keys = _split_path(path)
        if want_keys:
            rendered = resolve_keys(data, path)
        else:
            value = resolve(data, path)
            rendered = (
                list(_render_stream([value], compact=compact))
                if isinstance(value, (dict, list))
                else [_scalar(value)]
            )
    except (OSError, TomlQueryError, tomllib.TOMLDecodeError) as error:
        print(f"toml_query: {error}", file=sys.stderr)
        return 1
    emit(rendered, stdout=stdout)
    return 0


def emit(lines: list[str], *, stdout: Any = None) -> None:
    """Print rendered ``lines``, colorizing with wes.syntax when on a terminal."""
    if not lines:
        return
    stream = stdout if stdout is not None else sys.stdout
    text = "\n".join(lines)
    try:
        # Wes's Rich-based syntax colorizer; only on a real terminal so piped
        # output stays clean.
        from rich.console import Console
        from wes.syntax import syntax

        console = Console(file=stream)
        if console.is_terminal:
            highlighted = syntax(text, "toml").highlight(text)
            console.print(highlighted, end="", soft_wrap=True)
            return
    except Exception:
        # The colorizer is an enhancement; fall back to plain text on any
        # import/terminal hiccup (including when stdout is redirected).
        pass
    print(text, file=stream)


def discover_default_toml_file(start: Path | None = None) -> Path | None:
    """Find a likely TOML file to query in the current directory tree."""
    directory = start or Path.cwd()
    prefer = ("pyproject.toml", "Cargo.toml")
    for current in (directory, *directory.parents):
        for name in prefer:
            candidate = current / name
            if candidate.is_file():
                return candidate
        if current == directory:
            toml_files = sorted(current.glob("*.toml"))
            if toml_files:
                return toml_files[0]
    return None


def _toml_resolve(data: dict, path: str) -> Any | None:
    """Return the value at ``path`` when it is a single value (not a stream)."""
    parts, want_keys = _split_path(path)
    if want_keys:
        return None
    try:
        return resolve(data, path)
    except TomlQueryError:
        return None


def _complete_toml_keys(data: dict, prefix: str) -> list[str]:
    """Complete a dotted TOML path against ``data``."""
    prefix = prefix or ""
    if not prefix:
        return sorted(key for key in data)

    if prefix == ".":
        return sorted("." + key for key in data)

    # A trailing ``keys`` operation word (bare or after a space).
    if prefix.endswith(" keys") or prefix == "keys":
        return [prefix]

    # A trailing ``.``: offer the keys of the table at the preceding path.
    if prefix.endswith("."):
        head_expr = prefix[:-1]
        current = _toml_resolve(data, head_expr)
        if isinstance(current, dict):
            return sorted(
                (head_expr + "." + key if head_expr else "." + key)
                for key in current
            )
        return []

    # Split on the last ``.``; the head may be empty (a leading-dot key).
    if "." in prefix:
        dot = prefix.rfind(".")
        head_expr = prefix[:dot]
        partial = prefix[dot + 1 :]
    else:
        head_expr = ""
        partial = prefix

    head_value = _toml_resolve(data, head_expr) if head_expr else data
    if not isinstance(head_value, dict):
        return []

    return sorted(
        (head_expr + "." + key if head_expr else "." + key)
        for key in head_value
        if key.startswith(partial)
    )


def xonsh_complete(ctx: Any) -> list[str]:
    """Entry point for the Xonsh xompletion system (real, module-level)."""
    args_before = [arg.value for arg in ctx.args[1 : ctx.arg_index]]
    prefix = ctx.prefix or ""

    file_path = None
    for arg in args_before:
        if arg in ("-c", "--compact"):
            continue
        if _is_file_path(arg):
            file_path = Path(arg)

    if file_path is None:
        found = discover_default_toml_file()
        if found is not None:
            file_path = found

    # A bare .toml token is the file argument; let the default Xonsh file
    # completer run.
    if prefix.endswith(".toml") and not args_before:
        return []

    if file_path is None:
        return ["keys", "project", "tool"]

    try:
        data = _load(str(file_path))
    except (OSError, TomlQueryError, tomllib.TOMLDecodeError):
        return ["keys", "project", "tool"]

    candidates = _complete_toml_keys(data, prefix)
    return [candidate for candidate in candidates if candidate.startswith(prefix)]


if __name__ == "__main__":
    raise SystemExit(main())

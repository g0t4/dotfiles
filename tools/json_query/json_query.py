"""json_query - a jq-like query tool for JSON files.

Given a jq-style expression it prints the value(s) found. A dotted path
selects keys and array elements, ``[]`` iterates, ``|`` pipes into the next
stage, and a small set of unary operators (``keys``, ``length``, ``type``,
``values``, ``sort``, ...) transforms the current value.

Usage examples:
    json_query .name package.json
    json_query .dependencies.keys package.json
    json_query '.[0].name' data.json
    json_query '.users[] | .name' data.json
    json_query keys package.json
    cat package.json | json_query .scripts
    json_query package.json .scripts   # flipped: file first, path last

The path is dot-separated, jq-style. Use ``.`` for the whole document. Array
access uses ``[index]``, slices use ``[start:end]``, and iteration uses ``[]``
(``.users[]`` expands each array element into the stream). A leading ``.``
is optional for the first key (like ``.name`` or ``name``); a leading ``..``
recurse is not supported (see ``--recurse`` if you actually want it).

Output is plain JSON, one value per line. Nested objects and arrays expand
across indented lines by default so they are readable; pass ``-c``/``--compact``
to render them on a single line (like ``jq -c``). Pass ``-r``/``--raw`` to
emit string scalars without quotes (like ``jq -r``). ``select(...)`` filters
the stream to values matching a boolean condition, e.g.
``.users[] | select(.name == "alice")``. On a live terminal the output is
colorized with wes.syntax's JSON palette; piped output stays clean for
downstream tools.

The expression may be written as one quoted argument or as several bare
arguments (they are joined with spaces). ``sub_key`` at the end of a path
(``.foo keys``, ``.foo | keys``) lists that value's keys.

This is a pure-stdlib tool: it has no third-party dependencies.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Iterator


class JsonQueryError(ValueError):
    """Raised for a bad expression, missing key, or unusable file."""


# -- loading -----------------------------------------------------------------


def _strip_json_comments(text: str) -> str:
    """Remove ``//`` line and ``/* */`` block comments from JSONC text.

    Comments are only stripped outside of string literals, so a URL or path
    like ``"http://..."`` is left intact. A comment marker inside a string is
    never treated as a comment. Trailing commas (a comma before ``]``/``}``)
    are also removed, which JSONC tolerates.
    """
    return _strip_trailing_commas(_strip_comments(text))


def _strip_comments(text: str) -> str:
    """Remove ``//`` and ``/* */`` comments, preserving string literals."""
    out: list[str] = []
    idx = 0
    length = len(text)
    in_string = False
    while idx < length:
        char = text[idx]
        next_char = text[idx + 1] if idx + 1 < length else ""
        if in_string:
            out.append(char)
            if char == '"':
                # Toggle on an unescaped quote (handles ``\\`` runs).
                backslashes = 0
                back = idx - 1
                while back >= 0 and text[back] == "\\":
                    backslashes += 1
                    back -= 1
                if backslashes % 2 == 0:
                    in_string = False
            idx += 1
            continue
        if char == '"':
            in_string = True
            out.append(char)
            idx += 1
            continue
        if char == "/" and next_char == "/":
            # Skip to the end of line.
            idx += 2
            while idx < length and text[idx] not in "\r\n":
                idx += 1
            continue
        if char == "/" and next_char == "*":
            # Skip to the closing ``*/``.
            idx += 2
            while idx + 1 < length and not (text[idx] == "*" and text[idx + 1] == "/"):
                idx += 1
            idx += 2
            continue
        out.append(char)
        idx += 1
    return "".join(out)


def _strip_trailing_commas(text: str) -> str:
    """Remove trailing commas (a comma before ``]``/``}``), which JSONC allows."""
    out: list[str] = []
    idx = 0
    length = len(text)
    in_string = False
    while idx < length:
        char = text[idx]
        next_char = text[idx + 1] if idx + 1 < length else ""
        if in_string:
            out.append(char)
            if char == '"':
                backslashes = 0
                back = idx - 1
                while back >= 0 and text[back] == "\\":
                    backslashes += 1
                    back -= 1
                if backslashes % 2 == 0:
                    in_string = False
            idx += 1
            continue
        if char == '"':
            in_string = True
            out.append(char)
            idx += 1
            continue
        # Trailing comma: a ``,`` whose next non-space character closes a
        # container. Drop it and any whitespace (but keep the newline).
        if char == ",":
            probe = idx + 1
            while probe < length and text[probe] in " \t\r\n":
                probe += 1
            if probe < length and text[probe] in "]}":
                # Skip just this comma; preserve the trailing newline so the
                # closing bracket still starts on its own line.
                idx += 1
                continue
        out.append(char)
        idx += 1
    return "".join(out)


def _load_json_text(text: str) -> Any:
    """Parse ``text`` as JSON, tolerating ``//`` and ``/* */`` comments."""
    return json.loads(_strip_json_comments(text))


def _load(path: str) -> Any:
    with open(path, encoding="utf-8") as handle:
        return _load_json_text(handle.read())


def _load_stream(stream: Any) -> Any:
    return _load_json_text(stream.read())


def _is_file_path(arg: str) -> bool:
    """Heuristic for whether an argv entry names a JSON file on disk."""
    if arg.endswith(".json"):
        return True
    path = Path(arg)
    return path.is_file()


# -- expression engine -------------------------------------------------------


OPERATORS = {
    "keys",
    "values",
    "length",
    "type",
    "sort",
    "reverse",
    "unique",
    "flatten",
    "to_entries",
    "from_entries",
}

COMPLETION_WORDS = OPERATORS | {"select"}


def _typename(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, str):
        return "string"
    if isinstance(value, (int, float)):
        return "number"
    return type(value).__name__


def _as_int(text: str) -> int | None:
    if text == "":
        return None
    return int(text)


def parse_path(path: str) -> list[tuple[str, Any]]:
    """Split a jq-style path into a list of steps.

    Steps are ``("key", name)``, ``("index", i)``, ``("slice", start, end)``,
    or ``("iterate", None)``. A leading ``.`` is optional; a bare ``.`` returns
    an empty step list (the root).
    """
    steps: list[tuple[str, Any]] = []
    if not path:
        return steps
    index = 1 if path.startswith(".") else 0
    while index < len(path):
        char = path[index]
        if char == ".":
            index += 1
            start = index
            while index < len(path) and path[index] not in ".[":
                index += 1
            step = path[start:index]
            if not step:
                raise JsonQueryError("empty key in path")
            steps.append(("key", step))
        elif char == "[":
            end = path.find("]", index)
            if end == -1:
                raise JsonQueryError("unterminated '[' in path")
            content = path[index + 1 : end]
            index = end + 1
            if content == "":
                steps.append(("iterate", None))
            elif content[0] in "\"'":
                key = content[1:-1]
                steps.append(("key", key))
            elif ":" in content:
                left, right = content.split(":", 1)
                steps.append(("slice", _as_int(left), _as_int(right)))
            else:
                steps.append(("index", int(content)))
        else:
            # A key without a leading dot (e.g. ``name`` or ``foo.bar``).
            start = index
            while index < len(path) and path[index] not in ".[":
                index += 1
            step = path[start:index]
            if not step:
                raise JsonQueryError("empty key in path")
            steps.append(("key", step))
    return steps


def resolve_path(value: Any, path: str) -> list[Any]:
    """Evaluate a dotted/bracket path against ``value``, returning a stream."""
    from_scratch: list[Any] = [value]
    for step in parse_path(path):
        kind = step[0]
        nxt: list[Any] = []
        for current in from_scratch:
            if kind == "key":
                if not isinstance(current, dict):
                    raise JsonQueryError(
                        f"cannot index {_typename(current)} with {step[1]!r}"
                    )
                if step[1] not in current:
                    raise JsonQueryError(f"no such key: {step[1]!r}")
                nxt.append(current[step[1]])
            elif kind == "index":
                if not isinstance(current, list):
                    raise JsonQueryError(
                        f"cannot index {_typename(current)} with [{step[1]}]"
                    )
                index = step[1]
                if index < 0 or index >= len(current):
                    raise JsonQueryError("index out of range")
                nxt.append(current[index])
            elif kind == "slice":
                if not isinstance(current, list):
                    raise JsonQueryError(
                        f"cannot slice {_typename(current)}"
                    )
                nxt.extend(current[step[1] : step[2]])
            elif kind == "iterate":
                if isinstance(current, dict):
                    nxt.extend(current.values())
                elif isinstance(current, list):
                    nxt.extend(current)
                elif current is None:
                    continue
                else:
                    raise JsonQueryError(
                        f"cannot iterate {_typename(current)}"
                    )
        from_scratch = nxt
    return from_scratch


def _op_keys(value: Any) -> Any:
    if isinstance(value, dict):
        return sorted(value.keys())
    if isinstance(value, list):
        return list(range(len(value)))
    raise JsonQueryError("keys: not an object or array")


def _op_values(value: Any) -> Any:
    if isinstance(value, dict):
        return list(value.values())
    if isinstance(value, list):
        return value
    raise JsonQueryError("values: not an object or array")


def _op_length(value: Any) -> Any:
    if isinstance(value, dict):
        return len(value)
    if isinstance(value, list):
        return len(value)
    if isinstance(value, str):
        return len(value)
    raise JsonQueryError(f"length: not a string, array, or object ({_typename(value)})")


def _op_type(value: Any) -> Any:
    return _typename(value)


def _op_sort(value: Any) -> Any:
    if not isinstance(value, list):
        raise JsonQueryError("sort: not an array")
    return sorted(value)


def _op_reverse(value: Any) -> Any:
    if isinstance(value, list):
        return list(reversed(value))
    if isinstance(value, str):
        return value[::-1]
    if isinstance(value, dict):
        return dict(reversed(list(value.items())))
    raise JsonQueryError("reverse: not an array, string, or object")


def _op_unique(value: Any) -> Any:
    if not isinstance(value, list):
        raise JsonQueryError("unique: not an array")
    seen: set[str] = set()
    output: list[Any] = []
    for item in value:
        key = json.dumps(item, sort_keys=True, separators=(",", ":"))
        if key not in seen:
            seen.add(key)
            output.append(item)
    return output


def _op_flatten(value: Any) -> Any:
    if not isinstance(value, list):
        raise JsonQueryError("flatten: not an array")
    output: list[Any] = []
    for item in value:
        if isinstance(item, list):
            output.extend(item)
        else:
            output.append(item)
    return output


def _op_to_entries(value: Any) -> Any:
    if not isinstance(value, dict):
        raise JsonQueryError("to_entries: not an object")
    return [{"key": key, "value": member} for key, member in value.items()]


def _op_from_entries(value: Any) -> Any:
    if not isinstance(value, list):
        raise JsonQueryError("from_entries: not an array")
    output: dict[str, Any] = {}
    for entry in value:
        if not isinstance(entry, dict) or "key" not in entry or "value" not in entry:
            raise JsonQueryError("from_entries: elements must have 'key' and 'value'")
        output[entry["key"]] = entry["value"]
    return output


OPERATOR_FUNCS = {
    "keys": _op_keys,
    "values": _op_values,
    "length": _op_length,
    "type": _op_type,
    "sort": _op_sort,
    "reverse": _op_reverse,
    "unique": _op_unique,
    "flatten": _op_flatten,
    "to_entries": _op_to_entries,
    "from_entries": _op_from_entries,
}


def _apply_operator(name: str, value: Any) -> Any:
    return OPERATOR_FUNCS[name](value)


def _iter_current(value: Any) -> Iterator[Any]:
    if isinstance(value, dict):
        yield from value.values()
    elif isinstance(value, list):
        yield from value
    elif value is None:
        return
    else:
        raise JsonQueryError(f"cannot iterate {_typename(value)}")


def _stage_parts(stage: str) -> tuple[str, str | None]:
    """Split a stage into a path and an optional trailing operator word.

    ``.foo keys`` and ``keys`` both yield an operator; ``.foo.keys`` stays a
    path (a literal ``keys`` key). ``.foo | keys`` is handled by pipeline
    splitting before this helper.
    """
    tokens = stage.split()
    if len(tokens) > 1 and tokens[-1] in OPERATORS:
        return " ".join(tokens[:-1]), tokens[-1]
    if stage in OPERATORS or stage == "[]":
        return "", stage
    return stage, None


# -- select / conditions -----------------------------------------------------


def _truthy(value: Any) -> bool:
    """jq truthiness: only ``false`` and ``null`` are falsy."""
    return value is not False and value is not None


def _literal_parse(text: str) -> Any | None:
    """Parse a literal (string, number, bool, null) or ``None`` for a path."""
    text = text.strip()
    if not text:
        return None
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        return text[1:-1].replace("\\'", "'").replace('\\"', '"')
    if text == "true":
        return True
    if text == "false":
        return False
    if text == "null":
        return None
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        pass
    return None


def _find_comparison(cond: str) -> tuple[str, str, str] | None:
    """Find the first top-level comparison operator in ``cond``."""
    operators = ("==", "!=", ">=", "<=", ">", "<")
    depth = 0
    quote: str | None = None
    index = 0
    while index < len(cond):
        char = cond[index]
        if quote is not None:
            if char == quote:
                quote = None
            index += 1
            continue
        if char in "\"'":
            quote = char
            index += 1
            continue
        if char == "[":
            depth += 1
        elif char == "]":
            depth = max(0, depth - 1)
        if depth == 0:
            two = cond[index : index + 2]
            if two in operators:
                return cond[:index], two, cond[index + 2 :]
            if char in "><":
                return cond[:index], char, cond[index + 1 :]
        index += 1
    return None


def _split_logical(cond: str, word: str) -> list[str]:
    """Split ``cond`` on top-level ``word`` (``and``/``or``) tokens."""
    target = f" {word} "
    result: list[str] = []
    start = 0
    index = 0
    depth = 0
    quote: str | None = None
    while index < len(cond):
        char = cond[index]
        if quote is not None:
            if char == quote:
                quote = None
            index += 1
            continue
        if char in "\"'":
            quote = char
            index += 1
            continue
        if char == "[":
            depth += 1
        elif char == "]":
            depth = max(0, depth - 1)
        if depth == 0 and cond[index : index + len(target)] == target:
            result.append(cond[start:index])
            index += len(target)
            start = index
            continue
        index += 1
    result.append(cond[start:])
    return result


def _resolve_side(value: Any, text: str) -> Any:
    """Resolve a condition side: a literal or a path against ``value``."""
    text = text.strip()
    literal = _literal_parse(text)
    if literal is not None:
        return literal
    try:
        resolved = resolve_path(value, text)
    except JsonQueryError:
        return None
    if len(resolved) == 1:
        return resolved[0]
    return resolved if resolved else None


def _compare(left: Any, op: str, right: Any) -> bool:
    if op == "==":
        return left == right
    if op == "!=":
        return left != right
    if left is None or right is None:
        return False
    try:
        if op == "<":
            return left < right
        if op == ">":
            return left > right
        if op == "<=":
            return left <= right
        if op == ">=":
            return left >= right
    except TypeError:
        return False
    return False


def _eval_condition(value: Any, cond: str) -> bool:
    """Evaluate a ``select(...)`` boolean condition against ``value``."""
    cond = cond.strip()
    if not cond:
        return True

    or_parts = _split_logical(cond, "or")
    if len(or_parts) > 1:
        return any(_eval_condition(value, part) for part in or_parts)
    and_parts = _split_logical(cond, "and")
    if len(and_parts) > 1:
        return all(_eval_condition(value, part) for part in and_parts)

    comparison = _find_comparison(cond)
    if comparison is not None:
        left_text, op, right_text = comparison
        return _compare(
            _resolve_side(value, left_text),
            op,
            _resolve_side(value, right_text),
        )
    return _truthy(_resolve_side(value, cond))


def apply_stage(stream: list[Any], stage: str) -> list[Any]:
    """Apply one ``|`` stage to a stream of values."""
    stripped = stage.strip()
    if not stripped:
        raise JsonQueryError("empty expression stage")
    if stripped.startswith("select(") and stripped.endswith(")"):
        condition = stripped[len("select(") : -1]
        return [value for value in stream if _eval_condition(value, condition)]
    path, operator = _stage_parts(stripped)
    if path in ("", "[]"):
        # Bare iterate/operator applies to each current value.
        if operator in OPERATORS:
            return [_apply_operator(operator, value) for value in stream]
        if stripped == "[]":
            output: list[Any] = []
            for value in stream:
                output.extend(_iter_current(value))
            return output
    # Path (possibly with a trailing operator, e.g. ``.foo keys``).
    steps = parse_path(path)
    resolved: list[Any] = []
    for value in stream:
        resolved.extend(resolve_path(value, path))
    if operator in OPERATORS:
        return [_apply_operator(operator, value) for value in resolved]
    return resolved


def _split_top_level(expr: str, separators: str = "|,") -> list[str]:
    """Split ``expr`` on ``separators`` that are not inside brackets/quotes."""
    parts: list[str] = []
    current: list[str] = []
    depth = 0
    quote: str | None = None
    for char in expr:
        if quote is not None:
            if char == quote:
                quote = None
            current.append(char)
            continue
        if char in "\"'":
            quote = char
            current.append(char)
            continue
        if char == "[":
            depth += 1
        elif char == "]":
            depth = max(0, depth - 1)
        if char in separators and depth == 0:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    parts.append("".join(current).strip())
    return [part for part in parts if part]


def evaluate(data: Any, expr: str) -> list[Any]:
    """Evaluate a jq-style expression against ``data``, returning a stream."""
    # A top-level comma means "emit these results in order" (jq parallel).
    sub_expressions = _split_top_level(expr, separators=",")
    output: list[Any] = []
    for sub in sub_expressions:
        stages = _split_top_level(sub, separators="|")
        stream: list[Any] = [data]
        for stage in stages:
            stream = apply_stage(stream, stage)
        output.extend(stream)
    return output


# -- rendering ---------------------------------------------------------------


def _render_nested(value: Any, indent: int = 0, compact: bool = False) -> str:
    if isinstance(value, dict):
        if not value:
            return "{}"
        if compact:
            inner = ", ".join(
                f"{json.dumps(key)}: {_render_nested(member, 0, True)}"
                for key, member in value.items()
            )
            return "{ " + inner + " }"
        pad = "  " * indent
        lines = []
        entries = list(value.items())
        for index, (key, member) in enumerate(entries):
            rendered = _render_nested(member, indent + 1, compact)
            comma = "" if index == len(entries) - 1 else ","
            lines.append(f"{pad}  {json.dumps(key)}: {rendered}{comma}")
        return "{\n" + "\n".join(lines) + "\n" + pad + "}"
    if isinstance(value, list):
        if not value:
            return "[]"
        if compact:
            inner = ", ".join(_render_nested(item, 0, True) for item in value)
            return "[ " + inner + " ]"
        pad = "  " * indent
        items = list(value)
        lines = [
            f"{pad}  {_render_nested(item, indent + 1, compact)}"
            + ("," if index != len(items) - 1 else "")
            for index, item in enumerate(items)
        ]
        body = "\n".join(lines)
        return "[\n" + body + "\n" + pad + "]"
    if isinstance(value, str):
        return json.dumps(value)
    if value is True:
        return "true"
    if value is False:
        return "false"
    if value is None:
        return "null"
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return json.dumps(value)
    return str(value)


def _render_stream(
    values: list[Any], compact: bool = False, raw: bool = False
) -> list[str]:
    lines: list[str] = []
    for value in values:
        if isinstance(value, str) and raw:
            lines.append(value)
        elif isinstance(value, (dict, list)):
            if compact:
                lines.append(_render_nested(value, 0, True))
            else:
                # A top-level object/array renders as indented JSON, but we keep
                # the opening and closing braces on their own lines for a whole
                # document and use compact form for nested members.
                lines.append(_render_nested(value, 0, compact))
        else:
            lines.append(_scalar(value))
    return lines


def _scalar(value: Any) -> str:
    if isinstance(value, str):
        return json.dumps(value)
    if value is True:
        return "true"
    if value is False:
        return "false"
    if value is None:
        return "null"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def query(
    text: str,
    expr: str,
    compact: bool = False,
    raw: bool = False,
) -> list[str]:
    """Run a query against JSON text, returning rendered lines."""
    data = _load_json_text(text)
    values = evaluate(data, expr)
    return _render_stream(values, compact=compact, raw=raw)


# -- completion --------------------------------------------------------------


def discover_default_json_file(start: Path | None = None) -> Path | None:
    """Find a likely JSON file to query in the current directory tree."""
    directory = start or Path.cwd()
    prefer = {
        "package.json",
        "tsconfig.json",
        ".eslintrc.json",
        "jsconfig.json",
        "composer.json",
        "deno.json",
        "deno.jsonc",
        "tsconfig.base.json",
    }
    # Walk up the tree for well-known project manifests, but only glob the
    # current directory for a generic fallback (so we don't surprise the user
    # with an arbitrary JSON from a far-up parent).
    for current in (directory, *directory.parents):
        for name in prefer:
            candidate = current / name
            if candidate.is_file():
                return candidate
        if current == directory:
            json_files = sorted(current.glob("*.json"))
            if json_files:
                return json_files[0]
    return None


def _resolve_root(document: Any, path: str) -> Any | None:
    """Return the value at ``path`` when it is a single value (not a stream)."""
    values = resolve_path(document, path)
    if len(values) != 1:
        return None
    return values[0]


def _complete_bracket(document: Any, prefix: str) -> list[str]:
    """Complete a ``["partial...`` inside a bracket access."""
    marker = '["'
    if marker not in prefix:
        return []
    head, tail = prefix.split(marker, 1)
    if '"]' in tail:
        return []
    # Find the opening bracket path: everything before the marker, possibly
    # including a leading dot that belongs to the key segment.
    base = head.strip(".")
    parent = _resolve_root(document, base)
    if not isinstance(parent, dict):
        return []
    candidates = []
    for key in parent:
        if key.startswith(tail):
            candidates.append(f"{head}{marker}{key}\"]")
    return sorted(candidates)


def _evaluate_prefix(document: Any, prefix: str) -> list[Any]:
    """Evaluate the complete part of ``prefix`` to get an incoming stream."""
    # Prefix may contain a ``|`` (inside a quoted expression); the completion
    # applies to the last stage, so the incoming stream comes from the stages
    # before it. Drop any trailing incomplete selector.
    pieces = _split_top_level(prefix, separators="|")
    base = " | ".join(pieces[:-1] if len(pieces) > 1 else pieces)
    return _safe_evaluate(document, base)


def _safe_evaluate(document: Any, expr: str) -> list[Any]:
    """Evaluate ``expr``, returning ``[]`` on any query error.

    Used for completion: a partially-typed expression should never raise when
    the completer is probing it, only produce fewer (or no) candidates.
    """
    try:
        return evaluate(document, expr)
    except (JsonQueryError, TypeError, ValueError):
        return []


def _stream_keys(stream: list[Any]) -> list[str]:
    """Union of object keys across a stream, sorted (empty if none is an object)."""
    keys: set[str] = set()
    for value in stream:
        if isinstance(value, dict):
            keys.update(value.keys())
    return sorted(keys)


def _stream_array_info(stream: list[Any]) -> list[str] | None:
    """Suggest array completions if any stream element is a list."""
    for value in stream:
        if isinstance(value, list):
            return [f"[]"]
    return None


def complete_full(document: Any, prefix: str) -> list[str]:
    """Complete a jq-style expression prefix against ``document``.

    ``prefix`` is the text in the current token before the cursor. It may
    contain ``|`` and ``[`` (a quoted expression is one token in the shell).
    The completer evaluates the complete part of the prefix and offers:
      - object keys after ``.`` or while completing a key,
      - ``[]`` iteration / indices inside ``[``,
      - the operator words at a fresh token (after ``|`` or when empty).
    Candidates are full-expression strings (the ``this`` from ``.|...|``), so
    xonsh can replace the prefix with them directly.
    """
    prefix = prefix or ""
    if not prefix:
        if not isinstance(document, dict):
            return sorted(COMPLETION_WORDS)
        return sorted(COMPLETION_WORDS) + sorted("." + key for key in document)

    if prefix == ".":
        if not isinstance(document, dict):
            return sorted(COMPLETION_WORDS)
        return sorted("." + key for key in document)

    # Isolate the tail being completed (after the last pipe) and the base that
    # must be re-emitted so a quoted ``... | tail`` becomes a full candidate.
    is_pipe = "|" in prefix
    if is_pipe:
        parts = prefix.split("|")
        tail = parts[-1]
        leading_ws = tail[: len(tail) - len(tail.lstrip())]
        base = "|".join(parts[:-1]) + "|" + leading_ws
        incoming = _evaluate_prefix(document, prefix)
    else:
        tail = prefix
        base = ""
        incoming = [document]

    return sorted(base + candidate for candidate in _complete_tail(document, incoming, tail))


def _complete_tail(document: Any, incoming: list[Any], tail: str) -> list[str]:
    """Complete the token after the last ``|`` (or the whole expression)."""
    tail = (tail or "").strip()

    # A flush token after a pipe: offer the incoming stream's keys + operators.
    if not tail:
        keys = _stream_keys(incoming)
        result = [word for word in COMPLETION_WORDS if word != "[]"]
        result += ["." + key for key in keys]
        return sorted(set(result))

    # Inside a bracket: complete an array index or ``[]`` iteration.
    if "[" in tail and not tail.endswith("]") and tail.split("[")[-1] == "":
        # ``.users[`` → indices + iteration, using the array at that point.
        head_expr = "".join(tail.split("[")[:-1])
        base_incoming = _safe_evaluate(document, head_expr) if head_expr else incoming
        candidates: list[str] = []
        for value in base_incoming:
            if isinstance(value, list):
                for index in range(len(value)):
                    candidates.append(f"{head_expr}[{index}]")
                candidates.append(f"{head_expr}[]")
        return sorted(set(candidates))

    if '["' in tail:
        return _complete_bracket(document, tail)

    # Completing a key after ``.`` (i.e. ``.foo.`` or ``.`` empty).
    if tail.endswith("."):
        stem_expr = tail[:-1]
        stem_values = _safe_evaluate(document, stem_expr) if stem_expr else [document]
        return ["." + key for key in _stream_keys(stem_values)]

    # Partial key at the end (``.fo``, ``.users[0].na``).
    if "." in tail:
        dot = tail.rfind(".")
        head_expr = tail[:dot]
        partial = tail[dot + 1 :]
        head_values = _safe_evaluate(document, head_expr) if head_expr else [document]
        keys = _stream_keys(head_values)
        return ["." + key for key in keys if key.startswith(partial)]

    # A bare operator keyword (``ke`` → ``keys``) or complete operator.
    op_matches = [op for op in COMPLETION_WORDS if op.startswith(tail)]
    return sorted(op_matches)


def xonsh_complete(ctx: Any) -> list[str]:
    """Entry point for the Xonsh xompletion system.

    ``ctx`` is a ``CommandContext``-like object. It returns full candidate
    strings (the completer replaces the current prefix with the candidate).
    """
    args_before = [arg.value for arg in ctx.args[1 : ctx.arg_index]]
    prefix = ctx.prefix or ""

    file_path: Path | None = None
    for arg in args_before:
        if arg in ("-c", "--compact"):
            continue
        if arg in ("-r", "--raw"):
            continue
        if _is_file_path(arg):
            file_path = Path(arg)

    if file_path is None:
        found = discover_default_json_file()
        if found is not None:
            file_path = found

    # A bare .json token is the file argument; let the default file completer run.
    if prefix.endswith(".json") and not args_before:
        return []

    if file_path is None:
        return sorted(COMPLETION_WORDS)

    try:
        document = _load(str(file_path))
    except (OSError, json.JSONDecodeError):
        return sorted(COMPLETION_WORDS)

    candidates = complete_full(document, prefix)
    return [candidate for candidate in candidates if candidate.startswith(prefix)]
# -- CLI ---------------------------------------------------------------------


def emit(lines: list[str], *, stdout: Any = None) -> None:
    """Print rendered ``lines``, colorizing with wes.syntax when on a terminal."""
    if not lines:
        return
    stream = stdout if stdout is not None else sys.stdout
    text = "\n".join(lines)
    try:
        from rich.console import Console
        from wes.syntax import syntax

        console = Console(file=stream)
        if console.is_terminal:
            highlighted = syntax(text, "json").highlight(text)
            console.print(highlighted, end="", soft_wrap=True)
            return
    except Exception:
        pass
    print(text, file=stream)


def main(
    argv: list[str] | None = None,
    stdin: Any = sys.stdin,
    stdout: Any = None,
) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    compact = False
    raw = False
    filtered: list[str] = []
    for arg in argv:
        if arg in ("-c", "--compact"):
            compact = True
        elif arg in ("-r", "--raw"):
            raw = True
        elif arg in ("-h", "--help"):
            print(__doc__.strip())
            return 0
        elif arg in ("-v", "--version"):
            print("json_query 0.1.0")
            return 0
        else:
            filtered.append(arg)
    argv = filtered

    if not argv:
        print(__doc__.strip())
        return 0

    # Determine which argument is the file. ``json_query <path> <file>`` and
    # ``json_query <file> <path>`` both work; the file (or stdin if absent)
    # supplies the document and the rest is the expression.
    file_arg: str | None = None
    expression_args: list[str] = []
    for arg in argv:
        if file_arg is None and _is_file_path(arg):
            file_arg = arg
        else:
            expression_args.append(arg)
    expr = " ".join(expression_args) or "."

    try:
        if file_arg is not None:
            data = _load(file_arg)
        else:
            data = _load_stream(stdin)
        values = evaluate(data, expr)
        lines = _render_stream(values, compact=compact, raw=raw)
    except (OSError, JsonQueryError, json.JSONDecodeError) as error:
        print(f"json_query: {error}", file=sys.stderr)
        return 1
    emit(lines, stdout=stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

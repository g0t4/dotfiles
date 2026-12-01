"""Resolve Tree-sitter captures to Wes palette roles."""

from collections.abc import Iterator
from heapq import heappop, heappush
from pathlib import Path
import re

from tree_sitter import Language, Parser, Query, QueryCursor
import tree_sitter_lua
import tree_sitter_python


CAPTURE_ROLES = {
    "comment": "comment",
    "boolean": "keyword",
    "conditional": "keyword",
    "constant.builtin": "builtin",
    "decorator": "decorator",
    "embedded": "text",
    "error": "error",
    "escape": "escape",
    "function": "function",
    "function.builtin": "builtin",
    "function.call": "function_call",
    "function.method.call": "function_call",
    "keyword": "keyword",
    "method": "function",
    "method.call": "function_call",
    "number": "number",
    "operator": "operator",
    "punctuation": "punctuation",
    "punctuation.special": "escape",
    "preproc": "decorator",
    "repeat": "keyword",
    "string": "string",
    "string.escape": "escape",
    "string.documentation": "comment",
    "string.interpolation": "escape",
    "type": "type",
}

# On the same bytes, a builtin call is more specific than a generic call,
# and a decorator takes precedence over either.
CAPTURE_PRIORITY = {"function.builtin": 1, "decorator": 2}
DOCSTRING_START = re.compile(rb"""[rRuU]?['"]""")


def highlighted_spans(source: str, language: str) -> Iterator[tuple[str, str, str]]:
    """Yield capture, palette role, and text in source order."""
    grammar = {"lua": tree_sitter_lua, "python": tree_sitter_python}[language]
    parser_language = Language(grammar.language())
    raw = source.encode("utf-8")
    tree = Parser(parser_language).parse(raw)
    query_source = grammar.HIGHLIGHTS_QUERY
    roles = CAPTURE_ROLES
    if language == "python":
        query_source += "\n" + Path(__file__).with_name("python_highlights.scm").read_text()
    else:
        query_source += "\n(ERROR) @error"
        roles = {**roles, "constructor": "punctuation"}
    query = Query(parser_language, query_source)
    starts = {}
    boundaries = {0, len(raw)}
    for pattern, captures in QueryCursor(query).matches(tree.root_node):
        for capture, nodes in captures.items():
            role = roles.get(capture, roles.get(capture.split(".")[0], "text"))
            for node in capture_nodes(capture, nodes, raw):
                start, end = node.byte_range
                if start == end:
                    continue
                # Inner spans win, then explicit capture priority and query order.
                rank = (end - start, -CAPTURE_PRIORITY.get(capture, 0), -pattern)
                starts.setdefault(start, []).append((rank, end, capture, role))
                boundaries.update((start, end))

    active = []
    ordered = sorted(boundaries)
    for start, end in zip(ordered, ordered[1:]):
        for match in starts.get(start, ()):
            heappush(active, match)
        while active and active[0][1] <= start:
            heappop(active)
        capture, role = active[0][2:] if active else ("text", "text")
        yield capture, role, raw[start:end].decode("utf-8")


def capture_nodes(capture, nodes, raw):
    if capture != "string.documentation":
        yield from nodes
        return
    for node in nodes:
        literals = (
            [child for child in node.named_children if child.type == "string"]
            if node.type == "concatenated_string"
            else [node]
        )
        if all(DOCSTRING_START.match(raw, literal.start_byte) for literal in literals):
            yield from literals


def render(
    source: str, language: str, colors: dict[str, str], *, line_numbers: bool = False
) -> str:
    def foreground(color: str) -> str:
        red, green, blue = (int(color[i:i + 2], 16) for i in (1, 3, 5))
        return f"\x1b[38;2;{red};{green};{blue}m"

    codes = {role: foreground(color) for role, color in colors.items()}
    codes.setdefault("function_call", codes["function"])
    rendered = "".join(
        "\n".join(f"{codes[role]}{part}\x1b[39m" if part else "" for part in value.split("\n"))
        for _, role, value in highlighted_spans(source, language)
    )
    if line_numbers:
        lines = rendered.removesuffix("\n").split("\n") if rendered else []
        width = len(str(len(lines)))
        numbered = "\n".join(f"{number:{width}} {line}" for number, line in enumerate(lines, 1))
        return numbered + ("\n" if rendered.endswith("\n") else "")
    return rendered

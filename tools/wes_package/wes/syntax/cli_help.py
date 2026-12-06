"""Render shell snippets inside plain-text CLI examples."""

from itertools import islice
import re


_SHELL_SNIPPET = re.compile(r"^```xonsh\n(.*?)^```(?:\n|$)|`([^`\n]+)`", re.MULTILINE | re.DOTALL)
_SGR = re.compile(r"\x1b\[[\d;:]*m")


def render_shell_examples(text: str, *, colored: bool) -> str:
    """Format Xonsh fences and inline code, preserving the surrounding prose."""
    snippets = [match[1] or match[2] or "" for match in _SHELL_SNIPPET.finditer(text)]
    rendered = iter(_color_snippets(snippets) if colored and snippets else snippets)
    return _SHELL_SNIPPET.sub(lambda _: next(rendered), text)


def _color_snippets(snippets: list[str]) -> list[str]:
    from .highlighting import highlight_source

    source = "\n".join(snippet.removesuffix("\n") for snippet in snippets) + "\n"
    try:
        marked = highlight_source(source, "xonsh").ansi()
    except (OSError, ValueError):
        return snippets
    if _SGR.sub("", marked) != source:
        return snippets

    lines = iter(marked.split("\n"))
    return [
        "\n".join(islice(lines, snippet.removesuffix("\n").count("\n") + 1))
        + ("\n" if snippet.endswith("\n") else "")
        for snippet in snippets
    ]

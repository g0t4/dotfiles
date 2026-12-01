import re
import subprocess
import sys

from wes.syntax import load_palette


def highlight(*args: str, source: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "tools.highlight", *args, "-"],
        input=source,
        capture_output=True,
        text=True,
    )


def test_python_calls_have_a_separate_palette_role() -> None:
    code = (
        'def café():\n    """Résumé."""\n    asyncio.to_thread(len("é"), café())\n'
        "    ref = asyncio.to_thread"
    )
    result = highlight("--tokens", source=code)
    assert result.returncode == 0, result.stderr

    spans = [line.split(maxsplit=2) for line in result.stdout.splitlines()]
    assert ["@function", "function", "'café'"] in spans
    assert ["@function.call", "function_call", "'café'"] in spans
    assert ["@function.builtin", "builtin", "'len'"] in spans
    assert ["@function.method.call", "function_call", "'to_thread'"] in spans
    assert ["@property", "text", "'to_thread'"] in spans
    assert ["@string.documentation", "comment", repr('"""Résumé."""')] in spans

    colored = highlight("--force-color", source=code)
    assert colored.returncode == 0, colored.stderr
    assert re.sub(r"\x1b\[[0-9;]*m", "", colored.stdout) == code
    color = load_palette()["function_call"].removeprefix("#")
    rgb = ";".join(str(int(color[i:i+2], 16)) for i in (0, 2, 4))
    assert f"\x1b[38;2;{rgb}mto_thread\x1b[39m" in colored.stdout


def test_tree_sitter_preview_rejects_other_languages() -> None:
    result = highlight("--tree-sitter", "-l", "yaml", source="value: 1\n")
    assert result.returncode == 2
    assert "--tree-sitter currently supports Python and Lua" in result.stderr


def test_lua_calls_and_definitions_use_distinct_roles() -> None:
    code = 'function Worker:run() print("a\\nb") end\nWorker:run()\n'
    result = highlight("-l", "lua", "--tokens", source=code)
    assert result.returncode == 0, result.stderr

    spans = [line.split(maxsplit=2) for line in result.stdout.splitlines()]
    assert ["@method", "function", "'run'"] in spans
    assert ["@method.call", "function_call", "'run'"] in spans
    assert ["@function.builtin", "builtin", "'print'"] in spans
    assert ["@string.escape", "escape", repr("\\n")] in spans


def test_pygments_override_for_python_and_lua() -> None:
    for language in ("python", "lua"):
        result = highlight("-l", language, "--tokens", "--pygments", source="hello()")
        assert result.returncode == 0, result.stderr
        assert "Token.Name" in result.stdout
        assert "@function.call" not in result.stdout


def test_python_docstrings_require_plain_strings_in_docstring_position() -> None:
    from wes.syntax.tree_sitter_highlight import highlighted_spans

    code = """# Header
"module " "doc"
"ordinary"
def greet():
    f"hello {name}"
def read():
    b"bytes"
"""
    assert [
        value for _, role, value in highlighted_spans(code, "python")
        if role == "comment" and not value.startswith("#")
    ] == ['"module "', '"doc"']

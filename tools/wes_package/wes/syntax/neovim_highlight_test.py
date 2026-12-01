import json
import re

import pytest

from tools.highlight.__main__ import main
from wes.syntax.neovim_highlight import highlighted_spans


def test_neovim_capture_priority_and_order():
    result = {"spans": [
        [0, 6, 100, "function.call", "#7181f4"],
        [0, 6, 100, "constructor", "#ff8faf"],
        [0, 6, 99, "variable", "#cecece"],
    ]}
    assert list(highlighted_spans("Result()", {"text": "#cecece"}, result)) == [
        ("constructor", "#ff8faf", "Result"),
        ("text", "#cecece", "()"),
    ]


@pytest.mark.parametrize("language", ["python", "go", "json"])
def test_highlight_diagnostics_use_neovim_by_default(language, tmp_path, monkeypatch, capsys):
    from wes.syntax import neovim_highlight

    query = str(tmp_path / "queries" / language / "highlights.scm")

    def inspect_source(source, selected_language, colors, *, filename):
        assert selected_language == language
        return {"language": language, "query_files": [query], "spans": []}

    monkeypatch.setattr(neovim_highlight, "inspect_source", inspect_source)
    assert main(["--diagnostics", "-l", language]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "backend": "neovim", "language": language, "query_files": [query],
    }


def test_fallback_renders_then_fails_with_a_colored_warning(tmp_path, monkeypatch, capsys):
    source = tmp_path / "sample.py"
    source.write_text("print('hello')\n")
    monkeypatch.setenv("PATH", "")
    assert main(["--force-color", str(source)]) == 2
    captured = capsys.readouterr()
    assert re.sub(r"\x1b\[[0-9;]*m", "", captured.out) == source.read_text()
    assert "\x1b[1;91m🍑🍆" in captured.err
    assert "Neovim executable unavailable" in captured.err

    assert main(["--diagnostics", str(source)]) == 2
    diagnostic = json.loads(capsys.readouterr().out)
    assert diagnostic["backend"] == "pygments"
    assert diagnostic["fallback_reason"] == "Neovim executable unavailable"

    assert main(["--pygments", "--diagnostics", str(source)]) == 0
    explicit = capsys.readouterr()
    assert json.loads(explicit.out)["lexer_file"].endswith("pygments/lexers/python.py")
    assert explicit.err == ""

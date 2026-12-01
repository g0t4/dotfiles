import json

from tools.highlight.__main__ import main
from wes.syntax.neovim_highlight import highlighted_spans


def test_neovim_preview_resolves_priorities_and_then_capture_order():
    result = {"spans": [
        [0, 6, 100, "function.call", "#7181f4"],
        [0, 6, 100, "constructor", "#ff8faf"],
        [0, 6, 99, "variable", "#cecece"],
    ]}
    assert list(highlighted_spans("Result()", {"text": "#cecece"}, result)) == [
        ("constructor", "#ff8faf", "Result"), ("text", "#cecece", "()"),
    ]


def test_diagnostics_show_bundled_queries_when_neovim_is_unavailable(monkeypatch, capsys):
    monkeypatch.setenv("PATH", "")
    assert main(["--neovim", "--diagnostics", "-l", "python"]) == 0
    diagnostic = json.loads(capsys.readouterr().out)
    assert diagnostic["backend"] == "tree-sitter"
    assert diagnostic["fallback_reason"] == "Neovim executable unavailable"
    assert [name.rsplit("/", 1)[-1] for name in diagnostic["query_files"]] == [
        "highlights.scm", "python_highlights.scm",
    ]


def test_diagnostics_identify_pygments_lexer_when_requested(capsys):
    assert main(["--pygments", "--diagnostics", "-l", "python"]) == 0
    diagnostic = json.loads(capsys.readouterr().out)
    assert diagnostic["backend"] == "pygments"
    assert diagnostic["lexer"] == "pygments.lexers.python.PythonLexer"
    assert diagnostic["lexer_file"].endswith("pygments/lexers/python.py")

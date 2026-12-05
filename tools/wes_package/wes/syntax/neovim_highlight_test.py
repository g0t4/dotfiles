import re

import pytest
import yaml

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


def test_rgb_background_renders_in_ansi_and_rich():
    from wes.syntax.highlighting import HighlightedSource

    source = "'#abcdef'\n"
    view = HighlightedSource(source, "yaml", {"text": "#cecece"}, False, neovim={"spans": [
        [0, 9, 100, "string", "#acd095"],
        [1, 8, 200, "rgb", "#000000", "#abcdef"],
    ]})
    ansi = view.ansi()
    assert "\x1b[48;2;171;205;239m#abcdef\x1b[39;49m" in ansi
    assert re.sub(r"\x1b\[[0-9;]*m", "", ansi) == source
    rich = view.rich()
    assert rich.plain == source
    assert (rich.spans[1].start, rich.spans[1].end, rich.spans[1].style) == (1, 8, "#000000 on #abcdef")


@pytest.mark.parametrize("language", ["python", "go", "json"])
def test_highlight_diagnostics_use_neovim_by_default(language, tmp_path, monkeypatch, capsys):
    from wes.syntax import neovim_highlight

    query = str(tmp_path / "queries" / language / "highlights.scm")

    def inspect_source(source, selected_language, colors, *, filename):
        assert selected_language == language
        return {"language": language, "query_files": [query], "spans": []}

    monkeypatch.setattr(neovim_highlight, "inspect_source", inspect_source)
    assert main(["--diagnostics", "-l", language]) == 0
    assert yaml.safe_load(capsys.readouterr().out) == {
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
    diagnostic = yaml.safe_load(capsys.readouterr().out)
    assert diagnostic["backend"] == "pygments"
    assert diagnostic["fallback_reason"] == "Neovim executable unavailable"

    assert main(["--pygments", "--diagnostics", str(source)]) == 0
    explicit = capsys.readouterr()
    assert yaml.safe_load(explicit.out)["lexer_file"].endswith("pygments/lexers/python.py")
    assert explicit.err == ""


def test_list_languages_highlights_yaml_only_when_colored(monkeypatch, capsys):
    from wes.syntax import neovim_highlight

    languages = {"python": {"query_files": ["/queries/python/highlights.scm"]}}
    monkeypatch.setattr(neovim_highlight, "inventory", lambda: {"languages": languages})
    requested = []

    def inspect_source(source, language, colors, *, filename):
        requested.append(language)
        assert yaml.safe_load(source) == languages
        return {"language": "yaml", "query_files": [], "spans": []}

    monkeypatch.setattr(neovim_highlight, "inspect_source", inspect_source)
    assert main(["--list-languages"]) == 0
    plain = capsys.readouterr().out
    assert yaml.safe_load(plain) == languages
    assert requested == []

    assert main(["--list-languages", "--force-color"]) == 0
    colored = capsys.readouterr().out
    assert requested == ["yaml"]
    assert "\x1b[38;2;" in colored
    assert re.sub(r"\x1b\[[0-9;]*m", "", colored) == plain


def test_api_reuses_neovim_after_a_missing_parser(monkeypatch):
    from wes.syntax import neovim_highlight
    from wes.syntax.highlighting import highlight_source

    processes = []
    start = neovim_highlight.subprocess.Popen

    def track_process(*args, **kwargs):
        process = start(*args, **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr(neovim_highlight.subprocess, "Popen", track_process)
    with neovim_highlight.NeovimSession() as session:
        first = highlight_source("Path('hi')\n", "python", session=session)
        if first.backend != "neovim":
            pytest.skip(first.neovim["reason"])
        unknown = highlight_source("plain", "no-such-parser", session=session)
        source = "print('你好')\n"
        last = highlight_source(source, "python", session=session)
        assert unknown.backend == "plain"
        assert last.backend == "neovim"
        assert last.rich().plain == source
        assert re.sub(r"\x1b\[[0-9;]*m", "", last.ansi()) == source
        assert len(processes) == 1

    assert processes[0].returncode == 0

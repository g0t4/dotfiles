from pathlib import Path

from tools.highlight.__main__ import main
from wes.syntax import load_palette, neovim_highlight
from wes.syntax.highlighting import highlight_source


def prepare_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    runtime = tmp_path / "runtime"
    query = runtime / "queries" / "python" / "highlights.scm"
    parser = runtime / "parser" / "python.so"
    config = tmp_path / "config"
    for path in (query, parser, config / "init.lua"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    monkeypatch.setattr("wes.syntax.span_cache.shutil.which", lambda *a, **kw: str(parser))
    calls = []

    def run(request):
        calls.append(request)
        return {
            "language": "python",
            "query_files": [str(query)],
            "spans": [[0, 1, 100, "variable", "#7181f4"]],
            "cache_dependencies": {
                "files": [str(query), str(parser)],
                "languages": ["python"],
                "runtime": [str(runtime)],
                "config": [str(config)],
            },
        }

    monkeypatch.setattr(neovim_highlight, "run_bridge", run)
    return calls, query, parser, config


def test_disk_cache_shares_explicit_language_spans_and_refreshes(tmp_path, monkeypatch, capsys):
    calls, _, _, _ = prepare_cache(tmp_path, monkeypatch)
    path = tmp_path / "example.py"
    path.write_text("x\n")

    first = highlight_source("x\n", "python").ansi()
    cli = ["--force-color", "--language", "python", str(path)]
    assert main(cli) == 0
    assert capsys.readouterr().out == first
    assert len(calls) == 1

    assert main([*cli, "--refresh-cache"]) == 0
    assert capsys.readouterr().out == first
    assert len(calls) == 2
    assert highlight_source("x\n", "python").ansi() == first
    assert len(calls) == 2


def test_span_cache_invalidates_on_source_theme_and_neovim_changes(tmp_path, monkeypatch):
    calls, query, parser, config = prepare_cache(tmp_path, monkeypatch)
    source = "x"
    colors = load_palette()

    def highlight():
        return highlight_source(source, "python", colors=colors, filename=Path("example.py"))

    highlight()
    highlight()
    assert len(calls) == 1
    source = "y"
    highlight()
    assert len(calls) == 2
    colors["keyword"] = "#123456"
    highlight()
    assert len(calls) == 3

    new_query = query.with_name("injections.scm")
    for count, path in enumerate((query, parser, config / "init.lua", new_query), start=4):
        path.write_text("new content")
        highlight()
        highlight()
        assert len(calls) == count


def test_neovim_failures_are_not_cached(tmp_path, monkeypatch):
    prepare_cache(tmp_path, monkeypatch)
    calls = []

    def fail(request):
        calls.append(request)
        return {"reason": "No parser", "query_files": []}

    monkeypatch.setattr(neovim_highlight, "run_bridge", fail)
    for _ in range(2):
        assert highlight_source("x", "python").backend == "pygments"
    assert len(calls) == 2

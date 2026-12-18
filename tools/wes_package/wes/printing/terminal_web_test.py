from bs4 import BeautifulSoup

from wes.printing.terminal_web import main, terminal_fragment


def test_colors_do_not_change_terminal_columns():
    line = "    │ 10  \x1b[38;2;166;227;161;48;2;45;71;79mjson\x1b[0m=payload,"
    plain = "    │ 10  json=payload,"
    html = terminal_fragment(f"{line}\n\n{line}\n")
    page = BeautifulSoup(html, "html.parser")
    assert page.code.get_text() == f"{plain}\n\n{plain}\n"
    assert page.span.string == "json"
    assert "color: #a6e3a1" in page.style.string
    assert "background-color: #2d474f" in page.style.string


def test_untrusted_text_and_links_are_inert():
    link = '\x1b]8;;javascript:alert(1)\x1b\\label\x1b]8;;\x1b\\'
    page = BeautifulSoup(terminal_fragment(f"<script> & {link}"), "html.parser")
    assert not page.select("script, a")
    assert page.code.get_text() == "<script> & label"


def test_open_writes_page_before_launch(monkeypatch, tmp_path):
    import io
    from pathlib import Path
    from urllib.parse import urlsplit, unquote

    paths = []
    monkeypatch.setattr("sys.stdin", io.StringIO("first\nsecond"))
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.setattr("webbrowser.open", lambda url: paths.append(url) or True)
    main(["--open"])
    page = Path(unquote(urlsplit(paths[0]).path)).read_text()
    assert page.startswith("<!doctype html>")
    assert "first\nsecond" in page

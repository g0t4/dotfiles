import re
from html import unescape

from . import load_palette
from .web import source_html


def test_source_html():
    source = '\n\tdef test():\n\t\treturn "<script>&"\n\n'
    result = source_html(source, "test.py")
    palette = load_palette()
    assert result["background"] == palette["background"]
    assert result["text"] == palette["text"]
    assert palette["keyword"] in result["html"]
    assert "<script>" not in result["html"]
    assert unescape(re.sub("<[^>]*>", "", result["html"])) == source
    for line in result["html"].split("\n"):
        assert line.count("<span") == line.count("</span>")


def test_unknown_extension():
    assert source_html("<b>&", "example.wesunknown")["html"] == "&lt;b&gt;&amp;"


def test_xonsh():
    assert "<span" in source_html("def f(): pass", "aliases.xsh")["html"]

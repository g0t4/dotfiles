import asyncio
from types import SimpleNamespace

from prompt_toolkit.document import Document
from prompt_toolkit.lexers import SimpleLexer

import wes_prompt_highlight as prompt


def test_command_fragments_preserve_lines_and_backgrounds(monkeypatch):
    from wes.syntax import highlighting

    worker = object()
    monkeypatch.setattr(prompt, "shell_highlight", SimpleNamespace(session=lambda _: worker))
    monkeypatch.setattr(prompt, "shell_palette", lambda: {"text": "#cecece"})

    def highlight(source, language, *, colors, session):
        assert (source, language, colors, session) == (
            "echo\n#abcdef\n", "xonsh", {"text": "#cecece"}, worker,
        )
        return SimpleNamespace(backend="neovim", spans=lambda: iter([
            ("function", "#82b0df", "echo\n"),
            ("rgb", "#000000 on #abcdef", "#abcdef\n"),
        ]))

    monkeypatch.setattr(highlighting, "highlight_source", highlight)
    lines = prompt.command_fragments("echo\n#abcdef\n", dict)
    assert ["".join(text for _, text in line) for line in lines] == ["echo", "#abcdef", ""]
    assert ("#000000 bg:#abcdef", "#abcdef") in lines[1]


def test_live_lexer_skips_superseded_input_and_keeps_native_fallback(monkeypatch):
    class Env(dict):
        def detype(self):
            return dict(self)

    calls = []

    def fragments(source, environment):
        calls.append(source)
        return [[("#7181f4", source)]]

    monkeypatch.setattr(prompt, "command_fragments", fragments)

    async def run():
        native = SimpleLexer("class:native")
        env = Env(WES_XONSH_LIVE_HIGHLIGHT=True, COLOR_INPUT=True)
        buffer = SimpleNamespace(text="e")
        redraw = asyncio.Event()
        app = SimpleNamespace(create_background_task=asyncio.create_task, invalidate=redraw.set)
        lexer = prompt.WesInputLexer(buffer, native, env)
        try:
            lexer.before_render(app)
            buffer.text = "echo"
            lexer.before_render(app)
            document = Document("echo")
            assert lexer.lex_document(document)(0) == [("class:native", "echo")]
            revision = lexer.invalidation_hash()

            await asyncio.wait_for(redraw.wait(), timeout=3)
            assert calls == ["echo"]
            assert lexer.invalidation_hash() != revision
            assert lexer.lex_document(document)(0) == [("#7181f4", "echo")]
            assert lexer.lex_document(Document("echo x"))(0) == [("class:native", "echo x")]

            env["WES_XONSH_LIVE_HIGHLIGHT"] = False
            lexer.before_render(app)
            assert lexer.lex_document(document)(0) == [("class:native", "echo")]
        finally:
            lexer._executor.shutdown()

    asyncio.run(run())

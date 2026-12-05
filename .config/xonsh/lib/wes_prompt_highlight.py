"""Apply Wes syntax spans after the Prompt Toolkit input buffer settles."""

import asyncio
from concurrent.futures import ThreadPoolExecutor

from prompt_toolkit.formatted_text.utils import split_lines
from prompt_toolkit.lexers import Lexer

from wes_shell_highlight import shell_highlight, shell_palette


def command_fragments(source, environment):
    from wes.syntax.highlighting import highlight_source

    view = highlight_source(source, "xonsh", colors=shell_palette(), session=shell_highlight.session(environment))
    if view.backend != "neovim":
        return None
    fragments = []
    for _, color, text in view.spans():
        foreground, _, background = color.partition(" on ")
        style = f"{foreground} bg:{background}" if background else foreground
        fragments.append((style, text))
    return list(split_lines(fragments))


class WesInputLexer(Lexer):
    def __init__(self, buffer, fallback, env):
        self._buffer = buffer
        self._fallback = fallback
        self._env = env
        # Prompt Toolkit runs a fresh event loop per command. Its default
        # executor would wait on an in-flight request before running Enter.
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wes-prompt")
        self._enabled = False
        self._pending = None
        self._task = None
        self._rendered = None
        self._revision = 0

    def before_render(self, app):
        self._enabled = (
            self._env["WES_XONSH_LIVE_HIGHLIGHT"]
            and self._env.get("COLOR_INPUT")
            and "NO_COLOR" not in self._env
        )
        self._request(app, self._buffer.text if self._enabled else "")

    def _request(self, app, source):
        if source == self._pending and (self._task is None or not self._task.cancelled()):
            return
        if self._task is not None:
            self._task.cancel()
        self._pending = source
        self._task = None
        if source.strip() and (self._rendered is None or self._rendered[0] != source):
            self._task = app.create_background_task(self._update(app, source))

    async def _update(self, app, source):
        try:
            await asyncio.sleep(0.06)
            environment = self._env.detype()
            lines = await asyncio.get_running_loop().run_in_executor(
                self._executor, command_fragments, source, lambda: environment,
            )
        except (ImportError, OSError, ValueError):
            return
        if lines is not None and self._pending == source:
            self._rendered = source, lines
            self._revision += 1
            app.invalidate()

    def invalidation_hash(self):
        return self._fallback.invalidation_hash(), self._enabled, self._revision

    def lex_document(self, document):
        if self._enabled and self._rendered is not None and self._rendered[0] == document.text:
            lines = self._rendered[1]
            return lambda lineno: lines[lineno] if lineno < len(lines) else []
        return self._fallback.lex_document(document)

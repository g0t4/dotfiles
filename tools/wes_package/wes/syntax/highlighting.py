"""Source highlighting shared by the CLI and Rich applications."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import sys

from . import load_palette, make_style, neovim_highlight, source_lexer, style_for_lexer


@dataclass
class HighlightedSource:
    source: str
    language: str
    colors: dict[str, str]
    grayscale: bool
    neovim: dict | None = None
    lexer: object | None = None
    lexer_error: str | None = None

    @property
    def backend(self) -> str:
        if self.neovim is not None and "spans" in self.neovim:
            return "neovim"
        return "pygments" if self.lexer is not None else "plain"

    def spans(self):
        """Iterate over winning Neovim captures, when available."""
        if self.neovim is None or "spans" not in self.neovim:
            return iter(())
        return neovim_highlight.highlighted_spans(
            self.source, self.colors, self.neovim, grayscale=self.grayscale,
        )

    def ansi(self, *, line_numbers: bool = False) -> str:
        if self.backend == "neovim":
            return neovim_highlight.render_spans(self.spans(), line_numbers=line_numbers)
        if self.lexer is None:
            return self.source

        from pygments import highlight
        from pygments.formatters import TerminalTrueColorFormatter

        style = style_for_lexer(self.lexer, self.colors, make_style(self.colors))
        return highlight(self.source, self.lexer, TerminalTrueColorFormatter(style=style, linenos=line_numbers))

    def report_fallback(self, *, force_color=False, stdout=None, stderr=None) -> int:
        """Report a failed Neovim attempt after writing the fallback output."""
        if self.neovim is None or "reason" not in self.neovim:
            return 0

        stdout = sys.stdout if stdout is None else stdout
        stderr = sys.stderr if stderr is None else stderr
        stdout.flush()
        used = "plain text" if self.backend == "plain" else "Pygments"
        message = (
            f"🍑🍆 highlight: Neovim could not highlight {self.language}: {self.neovim['reason']}\n"
            f"Used {used} instead."
        )
        if self.lexer_error:
            message += f" {self.lexer_error}"
        if force_color or (stderr.isatty() and "NO_COLOR" not in os.environ):
            message = f"\x1b[1;91m{message}\x1b[0m"
        print(message, file=stderr)
        return 2

    def rich(self, *, word_wrap: bool = True, line_numbers: bool = False):
        from rich.text import Text

        if self.backend == "neovim":
            if line_numbers:
                return Text.from_ansi(self.ansi(line_numbers=True), no_wrap=not word_wrap)
            text = Text(no_wrap=not word_wrap)
            for _, color, value in self.spans():
                text.append(value, style=color)
            return text
        if self.lexer is None:
            return Text(self.source, no_wrap=not word_wrap)

        from rich.syntax import PygmentsSyntaxTheme, Syntax

        style = style_for_lexer(self.lexer, self.colors, make_style(self.colors))
        return Syntax(
            self.source, self.lexer, theme=PygmentsSyntaxTheme(style), background_color="default",
            line_numbers=line_numbers, word_wrap=word_wrap, padding=0,
        )


def highlight_source(
    source: str,
    language: str | None = None,
    *,
    filename: str | Path = "-",
    colors: dict[str, str] | None = None,
    grayscale: bool = False,
    use_neovim: bool = True,
    session: neovim_highlight.NeovimSession | None = None,
    refresh_cache: bool = False,
) -> HighlightedSource:
    """Resolve highlights for source text without reading or writing streams."""
    if colors is None:
        colors = load_palette(grayscale=grayscale)
    path = Path(filename)
    label = language or (str(path) if path != Path("-") else "stdin")
    result = HighlightedSource(source, label, colors, grayscale)
    if use_neovim:
        options = {"session": session} if session is not None else {}
        if refresh_cache:
            options["refresh_cache"] = True
        result.neovim = neovim_highlight.inspect_source(source, language, colors, filename=path, **options)
        result.language = result.neovim.get("language", label)
        if "spans" in result.neovim:
            return result
    try:
        result.lexer = source_lexer(language or ("python" if path == Path("-") else None), filename=path)
    except ValueError as error:
        if not use_neovim:
            raise
        result.lexer_error = str(error)
    return result


def source_spans(lines: list[str], filename: str, colors: dict[str, str]):
    """Return per-line source ranges without normalizing tabs or line endings."""
    from bisect import bisect_right
    from pygments.util import ClassNotFound

    result = [[] for _ in lines]
    if not lines:
        return result
    try:
        lexer = source_lexer(filename=filename)
    except ClassNotFound:
        return result
    style = style_for_lexer(lexer, colors, make_style(colors))
    source = "\n".join(lines) + "\n"
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line) + 1)
    for start, token, value in lexer.get_tokens_unprocessed(source):
        end = start + len(value)
        row = bisect_right(starts, start) - 1
        try:
            color = style.style_for_token(token)["color"]
        except KeyError:
            # A lexer can emit a token the custom style never defines
            # (e.g. YAML's Literal.Scalar.Plain); fall back to plain text
            # instead of crashing the whole render.
            color = None
        while row < len(lines) and starts[row] < end:
            left = max(start - starts[row], 0)
            right = min(end - starts[row], len(lines[row]))
            if left < right:
                result[row].append(dict(start=left, end=right, token=str(token),
                                        color=f"#{color}" if color else colors["text"]))
            row += 1
    return result

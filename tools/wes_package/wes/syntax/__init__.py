"""Personal Pygments palette and Rich source rendering, shared with wes_package."""

import json
from pathlib import Path
import re

import yaml

DEFAULT_PALETTE = Path(__file__).with_name("palette.yaml")

PALETTE_ROLES = (
    "background",
    "text",
    "comment",
    "keyword",
    "func",
    "type",
    "string",
    "number",
    "builtin",
    "decorator",
    "operator",
    "punctuation",
    "escape",
    "error",
)

# Roles for coloring filesystem entries (wes.treeify), kept separate from the
# syntax PALETTE_ROLES above so fs coloring tasks get distinct names. Themes
# mirror these values; the loader passes unknown theme keys through, so a
# palette missing any of them simply leaves that entry type uncolored.
FS_PALETTE_ROLES = (
    "fs_directory",
    "fs_symlink",
    "fs_executable",
    "fs_special",
)

# Roles for comment annotations in Neovim (the @comment_* captures in
# .config/nvim/queries/*/highlights.scm). Kept separate from the syntax
# PALETTE_ROLES because an annotation must out-shout code colors while staying
# in the same chroma family. Applied by the Lua side (wes_syntax_colors.lua);
# listed here so tooling can validate themes ship them.
COMMENT_PALETTE_ROLES = (
    "comment_todo",     # TODO       (amber)
    "comment_section",  # ***        (orchid)
    "comment_fyi",      # PRN / FYI  (mint green)
    "comment_warning",  # ! and !!!  (rose red)
    "comment_question", # ? and ???  (sky blue)
)


def source_lexer(language=None, *, filename=None):
    if language in ("apply-patch", "apply_patch"):
        from .patch import ApplyPatchLexer
        return ApplyPatchLexer()
    # Normalize Jinja aliases and .jinja filenames
    if language is None and filename:
        fname = str(filename).lower()
        if fname.endswith(".jinja"):
            language = "jinja"
    if language in ("jinja", "jinja2", "jinja-template"):
        # Pygments maps 'jinja' to DjangoLexer (HTML+Django/Jinja)
        # Use html+jinja for plain-text Jinja templates
        language = "html+jinja"
    from pygments.lexers import get_lexer_by_name, get_lexer_for_filename
    lexer = get_lexer_by_name(language) if language is not None else get_lexer_for_filename(str(filename))
    if lexer.name == "Markdown":
        from .markdown import SourceMarkdownLexer
        return SourceMarkdownLexer()
    if "xonsh" in lexer.aliases:
        from .lexers import SourceXonshLexer
        return SourceXonshLexer()
    if lexer.name == "Bash":
        from .lexers import SourceBashLexer
        return SourceBashLexer()
    return lexer

def grayscale_color(color):
    """Remove chroma while preserving linear sRGB relative luminance."""
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    luminance = sum(c * weight for c, weight in zip(linear, (0.2126, 0.7152, 0.0722)))
    gray = 12.92 * luminance if luminance <= 0.0031308 else 1.055 * luminance ** (1 / 2.4) - 0.055
    channel = round(gray * 255)
    return f"#{channel:02x}{channel:02x}{channel:02x}"


class PaletteColorError(ValueError):
    def __init__(self, role, path):
        self.role = role
        super().__init__(f"{role}: expected a six-digit RGB hex color in {path}")


def _read_palette(path, data=None):
    try:
        if data is None:
            data = path.read_text(encoding="utf-8")
        if path.suffix.lower() in (".yaml", ".yml"):
            # Palette scalars are strings, including all-digit RGB values.
            return yaml.load(data, Loader=yaml.BaseLoader)
        return json.loads(data)
    except yaml.YAMLError as error:
        raise ValueError(f"Invalid palette YAML in {path}: {error}") from error


def load_palette(path=None, *, theme=None, grayscale=False):
    path = Path(path) if path is not None else DEFAULT_PALETTE
    return _palette_colors(_read_palette(path), path, theme=theme, grayscale=grayscale)


def _palette_colors(colors, path, *, theme=None, grayscale=False):
    if isinstance(colors, dict) and "themes" in colors:
        if theme is None:
            theme = colors.get("default_theme", "default")
            if not isinstance(theme, str) or not theme:
                raise ValueError(f"default_theme: expected a theme name in {path}")
        themes = colors["themes"]
        colors = themes.get(theme) if isinstance(themes, dict) else None
        if colors is None:
            raise ValueError(f"Unknown palette theme {theme!r} in {path}")
    elif theme not in (None, "default"):
        raise ValueError(f"Unknown palette theme {theme!r} in {path}")

    if not isinstance(colors, dict):
        raise ValueError(f"Expected a palette mapping in {path}")
    normalized = {}
    for key in dict.fromkeys((*PALETTE_ROLES, *colors)):
        color = colors.get(key)
        if not isinstance(color, str) or not re.fullmatch(r"#?[0-9a-fA-F]{6}", color):
            raise PaletteColorError(key, path)
        normalized[key] = "#" + color.removeprefix("#")
    colors = normalized
    if grayscale:
        colors = {role: grayscale_color(color) for role, color in colors.items()}

    return colors


def load_style(path=None, *, theme=None, grayscale=False):
    colors = load_palette(path, theme=theme, grayscale=grayscale)
    return colors, make_style(colors)


def make_style(colors):
    from pygments.style import Style
    from pygments.token import Comment, Error, Generic, Keyword, Name, Number, Operator, Punctuation, String, Token

    class WesDark(Style):
        """ legacy pygment token to color mapping, prefer treesitter """
        background_color = colors["background"]
        styles = {
            Token: colors["text"],
            Comment: colors["comment"],
            Comment.Preproc: colors["decorator"],
            Keyword: colors["keyword"],
            Keyword.Type: colors["type"],
            Name: colors["text"],
            Name.Function: colors["func"],
            Name.Class: colors["type"],
            Name.Builtin: colors["builtin"],
            Name.Builtin.Pseudo: colors["text"],
            Name.Decorator: colors["decorator"],
            Name.Exception: colors["type"],
            Number: colors["number"],
            String: colors["string"],
            String.Doc: colors["comment"],
            String.Escape: colors["escape"],
            String.Interpol: colors["escape"],
            Operator: colors["operator"],
            Operator.Word: colors["keyword"],
            Punctuation: colors["punctuation"],
            Error: colors["error"],
            Token.Generic: colors["text"],
            Generic.Inserted: colors["string"],
            Generic.Deleted: colors["error"],
            Generic.Heading: colors["func"],
            Generic.Subheading: colors["builtin"],
        }

    return WesDark


def style_for_yaml(colors, base_style):
    from pygments.token import Literal, Token

    class WesYAML(base_style):
        """ legacy pygment token to color mapping, prefer treesitter """
        styles = {
            **base_style.styles,
            # Unquoted YAML values (e.g. `default_theme: default`) lex as
            # Literal.Scalar.Plain, which Pygments' STANDARD_TYPES omits, so
            # Style._styles has no entry for it and style_for_token raises
            # KeyError. Plain scalars read as ordinary text.
            Literal.Scalar: colors["text"],
            Literal.Scalar.Plain: colors["text"],
            Token.Name.Tag: colors["func"],
            Token.Name.Label: colors["builtin"],
            Token.Name.Variable: colors["keyword"],
            # Token.Literal.String: colors["string"],
        }

    return WesYAML

def style_for_markdown(colors, base_style):
    from pygments.token import Generic, Name, String

    class WesMarkdown(base_style):
        """ legacy pygment token to color mapping, prefer treesitter """
        styles = {
            **base_style.styles,
            Generic.Heading: colors["keyword"],
            Generic.Subheading: colors["keyword"],
            Generic.Strong: colors["type"],
            Generic.Emph: colors["builtin"],
            Generic.Deleted: colors["comment"],
            String.Backtick: colors["builtin"],
            Name.Tag: colors["func"],
            Name.Attribute: colors["comment"],
            Name.Label: colors["func"],
            Name.Entity: colors["func"],
        }

    return WesMarkdown


def style_for_diff(colors, base_style):
    from pygments.token import Generic

    class WesDiff(base_style):
        styles = {
            **base_style.styles,
            Generic.Inserted: colors.get("diff_add", colors["string"]),
            Generic.Deleted: colors.get("diff_delete", colors["error"]),
            Generic.Heading: colors.get("diff_header", colors["func"]),
            Generic.Subheading: colors.get("diff_hunk", colors["builtin"]),
        }

    return WesDiff


def style_for_jinja(colors, base_style):
    class WesJinja(base_style):
        """ legacy pygment token to color mapping, prefer treesitter """
        styles = {
            **base_style.styles,
            # Token.Comment.Preproc: colors.get("jinja_delim", colors["decorator"]),
        }
    return WesJinja


def style_for_lexer(lexer, colors, base_style):
    if "Django/Jinja" in lexer.name or lexer.name == "HTML+Django/Jinja":
        return style_for_jinja(colors, base_style)
    if lexer.name == "YAML":
        return style_for_yaml(colors, base_style)

    if lexer.name == "Markdown":
        return style_for_markdown(colors, base_style)
    if lexer.name in ("Diff", "Apply Patch"):
        return style_for_diff(colors, base_style)

    return base_style


def syntax(source, language="python", *, palette=None, theme=None, grayscale=False, **options):
    """Return a Rich Syntax renderable using the current palette.

    Palette edits apply at each call. Options are forwarded to Rich Syntax.
    """
    from rich.syntax import PygmentsSyntaxTheme, Syntax

    colors, base = load_style(palette, theme=theme, grayscale=grayscale)
    lexer = source_lexer(language) if isinstance(language, str) else language
    style = style_for_lexer(lexer, colors, base)
    options.setdefault("background_color", "default")
    return Syntax(source, lexer, theme=PygmentsSyntaxTheme(style), **options)

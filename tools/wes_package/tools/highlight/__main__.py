"""Preview source with Wes's syntax palette without running it."""

# PYTHON_ARGCOMPLETE_OK

from __future__ import annotations

import argparse
from collections.abc import Iterable, Sequence
from pathlib import Path


WES_PACKAGE_DIR = Path(__file__).resolve().parents[2]
LANGUAGE_COMPLETIONS = ("bash", "jinja", "lua", "markdown", "python", "xonsh", "yaml")
TREE_SITTER_ALIASES = dict.fromkeys(("python", "py", "python3", "py3", "pyi"), "python") | {"lua": "lua"}
TREE_SITTER_SUFFIXES = dict.fromkeys((".py", ".pyw", ".pyi"), "python") | dict.fromkeys((".lua", ".wlua"), "lua")


def complete_languages(**kwargs: object) -> Iterable[str]:
    """Suggest the curated palette languages without restricting the parser."""
    prefix = str(kwargs.get("prefix") or "")
    xonsh_completer = kwargs.get("completer")
    if not prefix and xonsh_completer is not None:
        prefix = str(xonsh_completer.command.prefix)
    yield from (
        language for language in LANGUAGE_COMPLETIONS if language.startswith(prefix)
    )


def add_explorer_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--sweep",
        choices=("background", "background-tint", "hue-shuffle", "vision", "blur"),
    )
    parser.add_argument(
        "--steps",
        type=int,
        default=7,
        help="variants for background/hue/blur sweeps (includes original for hue)",
    )
    parser.add_argument(
        "--columns",
        type=int,
        help="grid columns; default fits sample width to terminal columns",
    )
    parser.add_argument(
        "--sample-lines",
        type=int,
        default=0,
        help="excerpt length for sweeps; 0 uses entire file",
    )
    parser.add_argument(
        "--blur",
        type=float,
        nargs="?",
        const=2.0,
        help="Gaussian radius in image pixels; saves PNG (default 2)",
    )
    parser.add_argument(
        "--vision",
        choices=("protan", "deutan", "tritan"),
        help="protan: red, deutan: green, tritan: blue/yellow discrimination simulation",
    )
    parser.add_argument(
        "--severity",
        type=float,
        default=100,
        help="Machado simulation severity, 0..100",
    )
    parser.add_argument("--hue-shuffle", action="store_true")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--background", help="one-off #RRGGBB background")
    parser.add_argument(
        "--bg-span",
        type=float,
        default=0.21,
        help="total OKLab lightness span, centered on current background",
    )
    parser.add_argument("--output", type=Path, help="PNG output; implies image view")
    parser.add_argument("--font-size", type=int, default=16)
    parser.add_argument("--font", type=Path, help="monospace TTF/TTC for image views")
    parser.add_argument(
        "--export-dir",
        type=Path,
        help="save numbered palette JSON variants for later testing",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="highlight", description=__doc__)
    parser.add_argument(
        "file", nargs="?", help="source file, or - for stdin; defaults to Python demo"
    )
    language = parser.add_argument(
        "--language", "-l", help="source language, e.g. python, lua, or yaml"
    )
    language.completer = complete_languages  # type: ignore[attr-defined]
    parser.add_argument("--palette", type=Path, help="palette YAML or JSON file")
    parser.add_argument("--theme", help="override the palette's default theme")
    parser.add_argument(
        "--grayscale",
        action="store_true",
        help="remove chroma, preserving relative luminance",
    )
    parser.add_argument(
        "--swatches",
        action="store_true",
        help="show palette and contrast against configured background",
    )
    parser.add_argument(
        "--tokens",
        action="store_true",
        help="inspect lexer tokens or Tree-sitter captures instead of coloring",
    )
    parser.add_argument("--renderer", choices=("pygments", "rich"), help="use a Pygments-based renderer")
    parser.add_argument("--diagnostics", action="store_true", help="show the selected backend and its query or lexer files")
    backend = parser.add_mutually_exclusive_group()
    backend.add_argument("--tree-sitter", action="store_true", help="use Tree-sitter (default for Python and Lua)")
    backend.add_argument("--neovim", action="store_true", help="preview Python using the installed Neovim queries")
    backend.add_argument("--pygments", action="store_true", help="use the Pygments lexer")
    parser.add_argument("--pad-tables", action="store_true", help="align Markdown pipe tables in the output")
    parser.add_argument("--width", type=int, help="maximum padded table width in terminal columns")
    parser.add_argument("--line-numbers", action="store_true")
    parser.add_argument(
        "--force-color",
        action="store_true",
        help="preserve ANSI when piping to less -R",
    )
    add_explorer_arguments(parser)
    return parser


def enable_argcomplete(parser: argparse.ArgumentParser) -> None:
    try:
        import argcomplete
    except ImportError:
        return
    argcomplete.autocomplete(parser)


def contrast(foreground: str, background: str) -> float:
    def luminance(color: str) -> float:
        channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [
            channel / 12.92
            if channel <= 0.04045
            else ((channel + 0.055) / 1.055) ** 2.4
            for channel in channels
        ]
        return sum(
            channel * weight
            for channel, weight in zip(linear, (0.2126, 0.7152, 0.0722), strict=True)
        )

    light, dark = sorted((luminance(foreground), luminance(background)))
    return (dark + 0.05) / (light + 0.05)


def run(args: argparse.Namespace) -> int:
    import inspect
    import json
    import os
    import sys

    from rich.console import Console

    from wes.syntax import DEFAULT_PALETTE, load_palette

    palette = args.palette or DEFAULT_PALETTE
    colors = load_palette(palette, theme=args.theme, grayscale=args.grayscale)
    colored = args.force_color or (sys.stdout.isatty() and "NO_COLOR" not in os.environ)
    console = Console(
        color_system="truecolor" if colored else None,
        force_terminal=colored,
        no_color=not colored,
        highlight=False,
    )
    if args.swatches:
        if args.diagnostics:
            print(json.dumps({"backend": "palette", "palette": str(palette)}, indent=2))
            return 0
        console.print(
            f"Palette: {palette}\n"
            f"Background reference: {colors['background']} "
            "(terminal background is preserved)"
        )
        for role, color in colors.items():
            if role != "background":
                ratio = contrast(color, colors["background"])
                console.print(
                    f"{role:12} {color}  {ratio:4.1f}:1  AaBb 0123 # sample",
                    style=color,
                )
        return 0

    examples = {
        "lua": "sample.lua",
        "md": "sample.md",
        "markdown": "sample.md",
        "xonsh": "sample.xsh",
        "xsh": "sample.xsh",
        "yaml": "sample.yaml",
        "yml": "sample.yaml",
    }
    example = examples.get(args.language, "sample.py")
    path = (
        Path(args.file)
        if args.file and args.file != "-"
        else WES_PACKAGE_DIR / "examples" / example
    )
    explorer = (
        args.sweep
        or args.blur is not None
        or args.vision
        or args.hue_shuffle
        or args.background
        or args.output
        or args.export_dir
    )
    language = (
        TREE_SITTER_ALIASES.get(args.language.lower())
        if args.language is not None
        else TREE_SITTER_SUFFIXES.get(path.suffix.lower())
    )
    use_pygments = args.pygments or args.renderer is not None or explorer
    if args.tree_sitter and language is None:
        raise ValueError("--tree-sitter currently supports Python and Lua")
    if args.neovim and language != "python":
        raise ValueError("--neovim currently supports Python only")
    if (args.tree_sitter or args.neovim) and use_pygments:
        raise ValueError("--tree-sitter and --neovim support terminal coloring and --tokens")

    code = "" if args.diagnostics else (
        sys.stdin.read() if args.file == "-" else path.read_text()
    )
    if language is not None and not use_pygments:
        from wes.syntax.tree_sitter_highlight import highlighted_spans, query_files, render, render_spans

        diagnostic = {"backend": "tree-sitter", "language": language, "query_files": query_files(language)}
        if args.neovim and (colored or args.tokens or args.diagnostics):
            from wes.syntax import neovim_highlight

            result = neovim_highlight.inspect_source(code, language, colors)
            if "spans" in result:
                diagnostic.update(backend="neovim", query_files=result["query_files"])
                if not args.diagnostics:
                    spans = neovim_highlight.highlighted_spans(code, colors, result)
                    if args.tokens:
                        for capture, color, value in spans:
                            if value.strip():
                                print(f"@{capture:31} {color}  {value!r}")
                    else:
                        sys.stdout.write(render_spans(spans, line_numbers=args.line_numbers))
                    return 0
            else:
                diagnostic.update(fallback_reason=result["reason"], neovim_query_files=result["query_files"])

        if args.diagnostics:
            print(json.dumps(diagnostic, indent=2))
            return 0

        if args.tokens:
            for capture, role, value in highlighted_spans(code, language):
                if value.strip():
                    print(f"@{capture:31} {role:14} {value!r}")
        else:
            sys.stdout.write(
                render(code, language, colors, line_numbers=args.line_numbers) if colored else code
            )
        return 0

    from pygments import highlight as pygments_highlight
    from pygments import lex
    from pygments.formatters import TerminalTrueColorFormatter
    from rich.syntax import PygmentsSyntaxTheme, Syntax

    from wes.syntax import make_style, source_lexer, style_for_lexer

    lexer = source_lexer(args.language, filename=path)
    if args.diagnostics:
        print(json.dumps({
            "backend": "pygments",
            "language": lexer.name,
            "lexer": f"{type(lexer).__module__}.{type(lexer).__qualname__}",
            "lexer_file": inspect.getfile(type(lexer)),
            "renderer": "explorer" if explorer else args.renderer or "pygments",
        }, indent=2))
        return 0
    if args.pad_tables and lexer.name == "Markdown":
        from wes.syntax.markdown_tables import pad_tables

        max_width = args.width
        if max_width is None and sys.stdout.isatty():
            max_width = console.width
        code = pad_tables(code, max_width=max_width)
    if explorer:
        from explorer import explore

        explore(args, code, lexer, colors, console)
        return 0

    style = style_for_lexer(lexer, colors, make_style(colors))
    if args.tokens:
        for token, value in lex(code, lexer):
            if value.strip():
                print(f"{str(token):32} {value!r}")
    elif not colored:
        sys.stdout.write(code)
    elif args.renderer == "rich":
        console.print(
            Syntax(
                code,
                lexer,
                theme=PygmentsSyntaxTheme(style),
                background_color="default",
                line_numbers=args.line_numbers,
                word_wrap=False,
                padding=0,
            )
        )
    else:
        sys.stdout.write(
            pygments_highlight(
                code,
                lexer,
                TerminalTrueColorFormatter(style=style, linenos=args.line_numbers),
            )
        )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    enable_argcomplete(parser)
    args = parser.parse_args(argv)
    try:
        return run(args)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BrokenPipeError:
        raise SystemExit(0) from None

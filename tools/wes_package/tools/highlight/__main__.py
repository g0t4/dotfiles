"""Preview source with Wes's syntax palette without running it."""

# PYTHON_ARGCOMPLETE_OK

from __future__ import annotations

import argparse
import yaml
from collections.abc import Iterable, Sequence
from pathlib import Path


WES_PACKAGE_DIR = Path(__file__).resolve().parents[2]
LANGUAGE_COMPLETIONS = ("bash", "jinja", "lua", "markdown", "python", "xonsh", "yaml")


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
    parser.add_argument("--diagnostics", action="store_true", help="show the backend and its query or lexer files")
    parser.add_argument("--list-languages", action="store_true", help="list Neovim parsers and highlight query files")
    backend = parser.add_mutually_exclusive_group()
    backend.add_argument("--neovim", "--tree-sitter", action="store_true", help="use Neovim's queries (default)")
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

    from wes.syntax import DEFAULT_PALETTE, load_palette, source_lexer

    if args.list_languages:
        from wes.syntax.neovim_highlight import inventory

        result = inventory()
        if "reason" in result:
            raise ValueError(result["reason"])
        print(yaml.dump(result["languages"], indent=2))
        return 0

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
            print(yaml.dump({"backend": "palette", "palette": str(palette)}, indent=2))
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
    use_pygments = args.pygments or args.renderer is not None or explorer
    if args.neovim and use_pygments:
        raise ValueError("--neovim supports terminal coloring and --tokens")

    if args.diagnostics and (not args.file or args.file == "-"):
        code = ""
    else:
        code = sys.stdin.read() if args.file == "-" else path.read_text()

    lexer = source_lexer(args.language, filename=path) if args.pad_tables else None
    if lexer and lexer.name == "Markdown":
        from wes.syntax.markdown_tables import pad_tables

        max_width = args.width
        if max_width is None and sys.stdout.isatty():
            max_width = console.width
        code = pad_tables(code, max_width=max_width)

    fallback = None
    language = args.language or (str(path) if args.file != "-" else "stdin")
    if not use_pygments:
        from wes.syntax.neovim_highlight import highlighted_spans, inspect_source, render_spans

        if not (colored or args.tokens or args.diagnostics or args.language or args.neovim):
            sys.stdout.write(code)
            return 0
        result = inspect_source(code, args.language, colors, filename=Path("-") if args.file == "-" else path)
        language = result.get("language", language)
        if "reason" in result:
            fallback = result
        else:
            if args.diagnostics:
                diagnostic = {
                    "backend": "neovim", "language": language, "query_files": result["query_files"],
                }
                if result.get("injected_query_files"):
                    diagnostic["injected_query_files"] = result["injected_query_files"]
                print(yaml.dump(diagnostic, indent=2))
            else:
                spans = highlighted_spans(code, colors, result, grayscale=args.grayscale)
                if args.tokens:
                    for capture, color, value in spans:
                        if value.strip():
                            print(f"@{capture:31} {color}  {value!r}")
                elif colored:
                    sys.stdout.write(render_spans(spans, line_numbers=args.line_numbers))
                else:
                    sys.stdout.write(code)
            return 0

    from pygments import highlight as pygments_highlight
    from pygments import lex
    from pygments.formatters import TerminalTrueColorFormatter
    from rich.syntax import PygmentsSyntaxTheme, Syntax

    from wes.syntax import make_style, style_for_lexer

    try:
        lexer = lexer or source_lexer(args.language, filename=path)
    except ValueError as error:
        if not fallback:
            raise
        if args.diagnostics:
            print(yaml.dump({
                "backend": "plain", "language": language, "fallback_reason": fallback["reason"],
                "neovim_query_files": fallback["query_files"], "lexer_error": str(error),
            }, indent=2))
        elif not args.tokens:
            sys.stdout.write(code)
        return report_fallback(fallback, language, args.force_color, used="plain text", detail=str(error))
    if args.diagnostics:
        diagnostic = {
            "backend": "pygments",
            "language": lexer.name,
            "lexer": f"{type(lexer).__module__}.{type(lexer).__qualname__}",
            "lexer_file": inspect.getfile(type(lexer)),
            "renderer": "explorer" if explorer else args.renderer or "pygments",
        }
        if fallback:
            diagnostic.update(fallback_reason=fallback["reason"], neovim_query_files=fallback["query_files"])
        print(yaml.dump(diagnostic, indent=2))
        return report_fallback(fallback, language, args.force_color) if fallback else 0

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
    return report_fallback(fallback, language, args.force_color) if fallback else 0


def report_fallback(fallback, language, force_color, *, used="Pygments", detail=None) -> int:
    import os
    import sys

    sys.stdout.flush()
    message = (
        f"🍑🍆 highlight: Neovim could not highlight {language}: {fallback['reason']}\n"
        f"Used {used} instead."
    )
    if detail:
        message += f" {detail}"
    if force_color or (sys.stderr.isatty() and "NO_COLOR" not in os.environ):
        message = f"\x1b[1;91m{message}\x1b[0m"
    print(message, file=sys.stderr)
    return 2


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

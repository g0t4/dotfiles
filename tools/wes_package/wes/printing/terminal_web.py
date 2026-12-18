"""Turn a stream of ANSI-colored text into a self-contained browser view."""

import argparse
from html import escape
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
import webbrowser

from rich.console import Console
from rich.segment import Segment
from rich.terminal_theme import MONOKAI
from rich.text import Text

from wes.syntax import load_palette


def terminal_fragment(ansi: str) -> str:
    """Preserve columns and colors without interpreting links or markup from stdin."""
    palette = load_palette()
    text = Text.from_ansi(ansi)
    styles = {}
    parts = []
    for segment in Segment.simplify(text.render(Console())):
        content = escape(segment.text, quote=False)
        rule = segment.style.get_html_style(MONOKAI) if segment.style else ""
        if rule:
            name = styles.setdefault(rule, f"t{len(styles)}")
            content = f'<span class="{name}">{content}</span>'
        parts.append(content)
    if ansi.endswith("\n"):
        parts.append("\n")
    rules = "\n".join(f".wes-terminal .{name} {{{rule}}}" for rule, name in styles.items())
    return (
        f'<style>\n{rules}\n</style>\n'
        f'<pre class="wes-terminal" style="color:{palette["text"]};background:{palette["background"]}">'
        f'<code>{"".join(parts)}</code></pre>'
    )


def terminal_page(ansi: str) -> str:
    background = load_palette()["background"]
    return f"""<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Terminal output</title>
<style>
body {{ margin: 0; background: {background}; }}
.wes-terminal {{ margin: 0; padding: 1em; overflow: auto; }}
.wes-terminal code {{ font: 16px/1.45 ui-monospace, Menlo, Consolas, monospace; }}
</style>
{terminal_fragment(ansi)}
"""


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  wes-diff --side-by-side --color always before.py after.py | terminal-to-web --open
  git log --color=always --oneline -10 | terminal-to-web > history.html
  git diff --color=always | terminal-to-web --fragment > changes.html""",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--open", action="store_true", help="Open a temporary HTML file in the default browser")
    mode.add_argument("--fragment", action="store_true", help="Emit just the styled preformatted block")
    args = parser.parse_args(argv)
    source = sys.stdin.read()
    if args.fragment:
        print(terminal_fragment(source))
    elif args.open:
        with NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".html", delete=False) as output:
            output.write(terminal_page(source))
        print(output.name, file=sys.stderr)
        if not webbrowser.open(Path(output.name).as_uri()):
            parser.error("Could not open the browser. Open the file above manually.")
    else:
        sys.stdout.write(terminal_page(source))


if __name__ == "__main__":
    main()

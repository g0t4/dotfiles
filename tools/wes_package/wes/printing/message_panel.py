from dataclasses import dataclass

from rich.padding import Padding
from rich.panel import Panel
from rich.text import Text

from wes.printing.print import console


def tool_count(count: int) -> str:
    return f"{count} tool call{'s' if count != 1 else ''}"


def tool_batch_marker(count: int, *, number: int | None = None) -> Text:
    """One model request can produce several consecutive tool result rows."""
    label = f"{number} · " if number is not None else ""
    marker = Text(f"↳ {label}Assistant · ", style="dim cyan")
    marker.append(tool_count(count), style="bold cyan")
    return marker


@dataclass
class MessagePanel:
    content: object
    title: str | Text | None
    color: str
    width: int
    align: str = "left"
    indent: int = 0

    def __rich_console__(self, console, options):
        width = min(self.width, options.max_width)
        lane = min(width, 160)
        left = (width - lane) // 2
        inset = min(self.indent, max(0, lane - 4))
        left += inset
        lane -= inset
        # Use every available cell in narrow splits. On wider terminals leave
        # room across from each bubble, as in the chat viewer.
        limit = min(lane, max(50, round(lane * 0.9)))
        natural = console.measure(self.content, options=options).maximum
        bubble_width = min(limit, max(50, natural + 4))
        title = Text(self.title, style=self.color) if isinstance(self.title, str) else self.title
        panel = Panel(
            self.content,
            title=title,
            title_align=self.align,
            border_style=self.color,
            padding=(0, 1),
            width=bubble_width,
        )
        if self.align == "right":
            left += lane - bubble_width
        yield Padding(panel, (0, 0, 0, left), expand=False)


def show_message(
    title: str | None = None, text: str | None = None, color: str = "yellow"
) -> None:
    """Print a box as show_message(text) or show_message(title, text, color)."""
    if text is None:
        title, text = None, title
    console.print(MessagePanel(Text(text or ""), title, color, console.width))

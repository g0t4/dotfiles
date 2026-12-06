from dataclasses import dataclass

from rich.padding import Padding
from rich.panel import Panel
from rich.text import Text


@dataclass
class MessagePanel:
    content: object
    title: str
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
        panel = Panel(
            self.content,
            title=Text(self.title, style=self.color),
            title_align=self.align,
            border_style=self.color,
            padding=(0, 1),
            width=bubble_width,
        )
        if self.align == "right":
            left += lane - bubble_width
        yield Padding(panel, (0, 0, 0, left), expand=False)

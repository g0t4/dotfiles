"""Compare display settings on one patch, with a shared scroll position."""

import os
import re
import select
import shlex
import sys
import termios
import tty

from rich.cells import cell_len, set_cell_size

from .side_by_side import MIN_WIDTH, render_side_by_side


_SGR = re.compile(r"\x1b\[[0-9;:]*m")


def variants(args):
    base = dict(syntax=bool(args.syntax), word_diff=args.word_diff,
                line_bg=args.line_bg, changed_bg=args.changed_bg, dim_context=args.dim_context, dim_unchanged=args.dim_unchanged,
                dim_changed=args.dim_changed)
    contrasts = [key for key in ("line_bg", "changed_bg", "dim_context", "dim_changed") if base[key]]
    if not args.variant and contrasts:
        title = " ".join("--" + key.replace("_", "-") for key in contrasts)
        return [("Baseline", dict(base, line_bg=False, changed_bg=False, dim_context=False, dim_changed=False)), (title, base)]
    if not args.variant:
        return [(label, dict(base, line_bg=bg, dim_context=dim)) for label, bg, dim in (
            ("Baseline", False, False), ("--line-bg", True, False),
            ("--dim-context", False, True), ("Both", True, True),
        )]
    if len(args.variant) > 4:
        raise ValueError("use up to four --variant options")
    result = []
    specs = args.variant if len(args.variant) > 1 else ["base", *args.variant]
    for spec in specs:
        options = base.copy()
        flags = [] if spec == "base" else shlex.split(spec)
        for flag in flags:
            key = flag.removeprefix("--").removeprefix("no-").replace("-", "_")
            if key not in base or flag not in ("--" + key.replace("_", "-"), "--no-" + key.replace("_", "-")):
                raise ValueError(f"unsupported --variant flag: {flag!r}")
            options[key] = not flag.startswith("--no-")
        result.append(("Base" if options == base else " ".join(flags), options))
    return result


def layout(patches, choices, width, colored, labels):
    columns = 2 if width >= 2 * MIN_WIDTH + 3 else 1
    pane = (width - 3 * (columns - 1)) // columns
    if pane < MIN_WIDTH:
        raise ValueError(f"playground requires at least {MIN_WIDTH} columns")
    panels = []
    for title, options in choices:
        rows = []
        for heading, patch in patches:
            if heading:
                rows.append(set_cell_size("".join(c for c in heading if c.isprintable()), pane))
            output = render_side_by_side(patch, width=pane, colored=colored, labels=labels, **options)
            rows.extend(output.decode().splitlines() or ["No changes."])
        panels.append((title, rows))
    groups = []
    for pos in range(0, len(panels), columns):
        group = panels[pos:pos + columns]
        header = "   ".join(f" {title} "[:pane].ljust(pane, "─") for title, _ in group)
        if colored:
            header = f"\033[1;36m{header}\033[0m"
        lines = []
        for i in range(max(len(rows) for _, rows in group)):
            cells = []
            for _, rows in group:
                row = rows[i] if i < len(rows) else ""
                cells.append(row + " " * max(0, pane - cell_len(_SGR.sub("", row))))
            lines.append(" │ ".join(cells))
        groups.append((header, lines))
    return groups


def show(patches, args, width, colored, labels=None):
    choices = variants(args)
    patches = list(patches)
    if not sys.stdout.isatty():
        for header, lines in layout(patches, choices, width, colored, labels):
            print(header, *lines, sep="\n")
        return

    with open("/dev/tty", "rb", buffering=0) as keys:
        fd = keys.fileno()
        saved = termios.tcgetattr(fd)
        offset = 0
        previous = None
        try:
            tty.setcbreak(fd)
            print("\033[?1049h\033[?25l", end="")
            while True:
                size = os.get_terminal_size(sys.stdout.fileno())
                if size != previous:
                    groups = layout(patches, choices, min(args.width or size.columns, size.columns), colored, labels)
                    previous = size
                height = max(1, (size.lines - 1) // len(groups) - 1)
                length = max(len(lines) for _, lines in groups)
                offset = max(0, min(offset, length - height))
                screen = []
                for title, lines in groups:
                    screen.append(title)
                    visible = lines[offset:offset + height]
                    screen.extend(visible)
                    screen.extend([""] * (height - len(visible)))
                footer = f" {offset+1}–{min(length, offset+height)}/{length}   ↑↓ scroll   Space page   b back   q quit"
                screen.append(footer[:size.columns - 1])
                print("\033[H" + "\033[K\r\n".join(screen[:size.lines]) + "\033[J", end="", flush=True)
                while not select.select([fd], [], [], 0.2)[0]:
                    if size != os.get_terminal_size(sys.stdout.fileno()):
                        break
                else:
                    key = os.read(fd, 1)
                    if key == b"\033" and select.select([fd], [], [], 0.04)[0]:
                        key += os.read(fd, 2)
                    if key in (b"q", b"\033", b""):
                        return
                    if key in (b"j", b"\033[B"):
                        offset += 1
                    elif key in (b"k", b"\033[A"):
                        offset -= 1
                    elif key in (b" ", b"b"):
                        offset += height if key == b" " else -height
        except KeyboardInterrupt:
            pass
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)
            print("\033[?25h\033[?1049l", end="", flush=True)

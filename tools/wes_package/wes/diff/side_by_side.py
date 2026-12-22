"""Lay out Git hunks with line numbers and optional intra-line emphasis."""

from dataclasses import dataclass
from difflib import SequenceMatcher
from io import StringIO
from itertools import zip_longest
from os.path import commonprefix
import re

from rich.console import Console
from rich.text import Text

from wes.syntax import load_palette


_HUNK = re.compile(r"^@@ (?P<old>-\d+(?:,\d+)?) (?P<new>\+\d+(?:,\d+)?) @@")
_COMMIT = re.compile(r"^(?:commit [0-9a-f]{7,64}(?: |$)|[0-9a-f]{7,64} )")
_WORDS = re.compile(r"\w+|[=!<>]=|[^\w\s]|\s+")
_CONTROLS = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f]")
_NO_NEWLINE = r"\ No newline at end of file"
_SAME_GIT_PATH = re.compile(r'diff --git (?P<quote>"?)a/(?P<path>.+)(?P=quote) (?P=quote)b/(?P=path)(?P=quote)')
MIN_WIDTH = 30


@dataclass
class Line:
    number: int
    text: str
    patch_row: int
    no_newline: bool = False
    syntax: list[dict] | None = None


@dataclass
class Hunk:
    header: str
    old: list[Line]
    new: list[Line]
    old_path: str | None = None
    new_path: str | None = None


@dataclass(frozen=True)
class FileHeading:
    text: str
    role: str = "diff_header"


def patch_sections(patch: str, *, syntax=False):
    """Yield metadata and hunks. Counts keep file markers out of hunk bodies."""
    hunk = None
    old_path = new_path = None
    colors = load_palette() if syntax else None

    def finish(section):
        if syntax:
            from wes.syntax.highlighting import source_spans

            for lines, path in ((section.old, section.old_path), (section.new, section.new_path)):
                if path and lines:
                    ranges = source_spans([line.text for line in lines], path, colors)
                    for line, spans in zip(lines, ranges):
                        line.syntax = spans
        return section

    for row, text in enumerate(patch.removesuffix("\n").split("\n")):
        match = _HUNK.match(text)
        if match:
            if hunk is not None:
                yield finish(hunk)
            ranges = [value[1:].partition(",") for value in match.groups()]
            numbers = [int(start) for start, _, _ in ranges]
            remaining = [int(count or "1") for _, _, count in ranges]
            hunk = Hunk(text, [], [], old_path, new_path)
            previous = ()
            continue
        if hunk is not None:
            if text == _NO_NEWLINE and previous:
                for line in previous:
                    line.no_newline = True
                continue
            sides = {" ": (0, 1), "-": (0,), "+": (1,)}.get(text[:1], ())
            if sides and all(remaining[side] for side in sides):
                previous = tuple(Line(numbers[side], text[1:], patch_row=row) for side in sides)
                for side, line in zip(sides, previous):
                    (hunk.old if side == 0 else hunk.new).append(line)
                    remaining[side] -= 1
                    numbers[side] += 1
                continue
            yield finish(hunk)
            hunk = None
        if text.startswith("diff --git ") or _COMMIT.match(text):
            old_path = new_path = None
        elif text.startswith("--- "):
            old_path = _patch_path(text, "a/")
            new_path = None
        elif text.startswith("+++ "):
            new_path = new_patch_path(text)
        yield text
    if hunk is not None:
        yield finish(hunk)


def _indent(text: str) -> str:
    return text[:len(text) - len(text.lstrip(" \t"))]


def _indent_shift(old: Line, new: Line) -> int:
    return len(_indent(new.text).expandtabs(4)) - len(_indent(old.text).expandtabs(4))


def _anchor_shift(hunk: Hunk, opcode, *, reverse: bool = False) -> int | None:
    change, start, end, new_start, _ = opcode
    if change != "equal":
        return None
    offsets = range(end - start)
    for offset in reversed(offsets) if reverse else offsets:
        old = hunk.old[start + offset]
        if old.text.strip():
            return _indent_shift(old, hunk.new[new_start + offset])
    return None


def _shifted_edit(old: list[Line], new: list[Line], shift: int):
    """Pair one changed line in a shifted block with its closest counterpart."""
    single, choices = (old, new) if len(old) == 1 else (new, old)
    reference = _WORDS.findall(single[0].text.lstrip(" \t"))
    best_score, best_index = .6, None
    for index, choice in enumerate(choices):
        before, after = (single[0], choice) if len(old) == 1 else (choice, single[0])
        if _indent_shift(before, after) != shift:
            continue
        candidate = _WORDS.findall(choice.text.lstrip(" \t"))
        score = SequenceMatcher(None, reference, candidate).ratio()
        if score > best_score:
            best_score, best_index = score, index
        elif score == best_score:
            best_index = None
    if best_index is None:
        return zip_longest(old, new)
    if len(old) == 1:
        return ((single[0] if index == best_index else None, line) for index, line in enumerate(new))
    return ((line, single[0] if index == best_index else None) for index, line in enumerate(old))


def _similar_rows(short, long):
    """Find an ordered placement for every shorter-side row or decline the block."""
    extra = len(long) - len(short)
    if not (short and 1 <= extra <= 4 and len(long) <= 64):
        return None
    if any(len(line.text) > 200 for line in short + long):
        return None

    # A shifted command body can be more similar than its own edited version.
    # Respect unique leading keys such as "def last" or "abbr gd".
    def key(line):
        return re.findall(r"\w+", line.text)[:2]

    keys = [key(line) for line in long]
    # State k means k rows of the longer side have been skipped so far.
    # Keep the best complete path to each state. Never cross earlier matches.
    paths = {0: (0, [])}
    for i, line in enumerate(short):
        next_paths = {}
        identity = key(line)
        unique = len(identity) == 2 and keys.count(identity) == 1
        for skipped in range(extra + 1):
            j = i + skipped
            if unique and keys[j] != identity:
                continue
            previous = [path for k, path in paths.items() if k <= skipped]
            if not previous:
                continue
            score = SequenceMatcher(None, line.text.strip(), long[j].text.strip(), autojunk=False).ratio()
            if score >= 0.8:
                total, positions = max(previous, key=lambda path: path[0])
                next_paths[skipped] = (total + score, positions + [j])
        if not next_paths:
            return None
        paths = next_paths
    _, positions = max(paths.values(), key=lambda path: path[0])
    by_index = dict(zip(positions, short))
    return [(by_index.get(j), line) for j, line in enumerate(long)]


def aligned_lines(hunk: Hunk):
    """Pair the two sides within a Git hunk using indentation-insensitive anchors."""
    old_text = [line.text.lstrip(" \t") for line in hunk.old]
    new_text = [line.text.lstrip(" \t") for line in hunk.new]
    large_hunk = len(old_text) * len(new_text) > 1_000_000
    matcher = SequenceMatcher(None, old_text, new_text, autojunk=large_hunk)
    opcodes = matcher.get_opcodes()
    for index, (change, start_old, end_old, start_new, end_new) in enumerate(opcodes):
        old, new = hunk.old[start_old:end_old], hunk.new[start_new:end_new]
        ambiguous = min(len(old), len(new)) == 1 and 1 < max(len(old), len(new)) <= 32
        if change == "replace" and ambiguous and 0 < index < len(opcodes) - 1:
            before = _anchor_shift(hunk, opcodes[index - 1], reverse=True)
            after = _anchor_shift(hunk, opcodes[index + 1])
            if before and before == after:
                yield from _shifted_edit(old, new, before)
                continue
        if change == "replace" and len(old) != len(new):
            reverse = len(old) > len(new)
            pairs = _similar_rows(new, old) if reverse else _similar_rows(old, new)
            if pairs:
                for a, b in pairs:
                    yield (b, a) if reverse else (a, b)
                continue
        yield from zip_longest(old, new)


def _visible(text):
    return _CONTROLS.sub(lambda match: f"\\x{ord(match[0]):02x}", text)


def _deletions(long, short, offset):
    """Prove the shorter token sequence can be obtained by deletion alone."""
    spans = []
    cursor = 0
    for token in long:
        end = offset + len(token)
        if cursor < len(short) and token == short[cursor]:
            cursor += 1
        elif spans and spans[-1][1] == offset:
            spans[-1] = (spans[-1][0], end)
        else:
            spans.append((offset, end))
        offset = end
    return spans if cursor == len(short) else None


def word_spans(old, new):
    """Half-open character ranges for each side of a paired edit."""
    indents = (_indent(old), _indent(new))
    shared = commonprefix(indents)
    old_words, new_words = (_WORDS.findall(text[len(indent):]) for text, indent in zip((old, new), indents))
    changes = [[], []]
    offsets = [len(indent) for indent in indents]
    # Popular words and spaces can disappear as anchors in long paragraphs.
    # Lock in identical edges before matching just the remaining tokens.
    if max(len(old_words), len(new_words)) >= 200:
        prefix = commonprefix([old_words, new_words])
        start = len(prefix)
        old_words, new_words = old_words[start:], new_words[start:]
        suffix = len(commonprefix([old_words[::-1], new_words[::-1]]))
        if suffix:
            old_words, new_words = old_words[:-suffix], new_words[:-suffix]
        shared_chars = sum(map(len, prefix))
    else:
        shared_chars = 0
    # Keep the fast path for genuinely large, repetitive middles.
    matcher = SequenceMatcher(
        None, old_words, new_words, autojunk=len(old_words) * len(new_words) > 250_000,
    )
    for side, offset in enumerate(offsets):
        if offset > len(shared):
            changes[side].append((len(shared), offset))
        offsets[side] += shared_chars
    # Keep the matcher's grouping unless it invents a second direction of edit.
    opcodes = matcher.get_opcodes()
    if len(old_words) != len(new_words) and (
        any(op in ("replace", "delete") for op, *_ in opcodes)
        and any(op in ("replace", "insert") for op, *_ in opcodes)
    ):
        longer = int(len(new_words) > len(old_words))
        a, b = (new_words, old_words) if longer else (old_words, new_words)
        spans = _deletions(a, b, offsets[longer])
        if spans is not None:
            changes[longer].extend(spans)
            return changes
    for change, lo, hi, start, end in opcodes:
        for side, words in enumerate((old_words[lo:hi], new_words[start:end])):
            left = offsets[side]
            offsets[side] += sum(map(len, words))
            if change != "equal" and words:
                changes[side].append((left, offsets[side]))
    return changes


def _word_panels(old, new, colors, dim_unchanged=False, changed_bg=False, dim_changed=False):
    texts = [Text(old, style=colors["text"]), Text(new, style=colors["text"])]
    for text, spans, role in zip(texts, word_spans(old, new), ("diff_delete", "diff_add")):
        bg = _tint(colors, role, 0.32) if changed_bg else colors.get("diff_text_bg", "#2d474f")
        style = ("dim " if dim_changed else "") + f"{colors[role]} on {bg}"
        cursor = 0
        for start, end in spans:
            if dim_unchanged and cursor < start:
                text.stylize("dim", cursor, start)
            text.stylize(style, start, end)
            cursor = end
        if dim_unchanged and cursor < len(text):
            text.stylize("dim", cursor, len(text))
    return texts


def _panels(old, new, colors, word_diff, dim_unchanged=False, changed_bg=False, dim_changed=False):
    panels = _diff_panels(old, new, colors, word_diff, dim_unchanged, changed_bg, dim_changed)
    for line, panel in zip((old, new), panels):
        if line and line.syntax and panel.plain == line.text:
            for span in line.syntax:
                panel.stylize(span["color"], span["start"], span["end"])
    return panels


def _diff_panels(old, new, colors, word_diff, dim_unchanged, changed_bg, dim_changed):
    old_text = _visible(old.text) if old is not None else ""
    new_text = _visible(new.text) if new is not None else ""
    if old is not None and new is not None and old_text == new_text:
        return Text(old_text, style=colors["text"]), Text(new_text, style=colors["text"])
    if word_diff and old is not None and new is not None:
        return _word_panels(old_text, new_text, colors, dim_unchanged, changed_bg, dim_changed)
    prefix = "dim " if dim_changed else ""
    return Text(old_text, style=prefix + colors["diff_delete"]), Text(new_text, style=prefix + colors["diff_add"])


def _diff_colors():
    palette = load_palette()
    return {
        **palette,
        "diff_add": palette.get("diff_add", palette["string"]),
        "diff_delete": palette.get("diff_delete", palette["error"]),
        "diff_annotation": palette.get("diff_annotation", palette["type"]),
        "diff_hunk": palette.get("diff_hunk", palette["builtin"]),
        "diff_header": palette.get("diff_header", palette["func"]),
        "diff_rename": palette.get("diff_rename", palette["number"]),
    }


def emphasize_patch_words(source: bytes, colored: bytes) -> bytes:
    """Apply the side-by-side word accents to the original unified rows."""
    patch = source.decode("utf-8")
    rows = patch.split("\n")
    output = colored.decode("utf-8").split("\n")
    colors = _diff_colors()
    console = Console(color_system="truecolor")
    for section in patch_sections(patch):
        if not isinstance(section, Hunk):
            continue
        for old, new in aligned_lines(section):
            if old is None or new is None or old.text == new.text:
                continue
            if not rows[old.patch_row].startswith("-") or not rows[new.patch_row].startswith("+"):
                continue
            panels = _word_panels(old.text, new.text, colors)
            for line, panel, marker, role in zip(
                (old, new), panels, ("-", "+"), ("diff_delete", "diff_add"),
            ):
                if panel.plain != line.text:
                    continue
                text = Text(marker, style=colors[role])
                text.append(panel)
                output[line.patch_row] = "".join(
                    segment.style.render(segment.text) if segment.style else segment.text
                    for segment in text.render(console)
                )
    return "\n".join(output).encode("utf-8")


def _without_git_prefix(path: str, prefix: str) -> str:
    if path.startswith(f'"{prefix}'):
        return '"' + path[len(prefix) + 1:]
    return path.removeprefix(prefix)


def _file_header(lines: list[str], labels: tuple[str, str] | None):
    """Build a display heading from Git rename metadata or the unified path pair."""
    prefixes = ("rename from ", "rename to ", "similarity index ", "--- ", "+++ ")
    fields = {prefix.rstrip(): line[len(prefix):] for line in lines
              for prefix in prefixes if line.startswith(prefix)}
    if "rename from" in fields and "rename to" in fields:
        score = fields.get("similarity index")
        suffix = f" ({score} similar)" if score else ""
        return f"Renamed {fields['rename from']} → {fields['rename to']}{suffix}", "diff_rename"
    if "---" in fields and "+++" in fields:
        old, new = (fields[marker].split("\t", 1)[0] for marker in ("---", "+++"))
        old = _without_git_prefix(old, "a/")
        new = _without_git_prefix(new, "b/")
        if old == "/dev/null":
            return f"Added {labels[1] if labels else new}", "diff_add"
        if new == "/dev/null":
            return f"Deleted {labels[0] if labels else old}", "diff_delete"
        old, new = labels or (old, new)
        return (old if old == new else f"{old} → {new}"), "diff_header"
    for line in lines:
        if match := _SAME_GIT_PATH.fullmatch(line):
            quote, path = match.groups()
            path = f"{quote}{path}{quote}"
            if any(line.startswith("new file mode ") for line in lines):
                return f"Added {path}", "diff_add"
            if any(line.startswith("deleted file mode ") for line in lines):
                return f"Deleted {path}", "diff_delete"
            return path, "diff_header"
    return None


def new_patch_path(header):
    return _patch_path(header, "b/")


def _patch_path(header, prefix):
    path = header[4:].split("\t", 1)[0]
    if path.startswith('"'):
        import ast
        try:
            path = ast.literal_eval(path)
            path = path.encode("latin-1").decode("utf-8")
        except (SyntaxError, ValueError):
            pass
    return path.removeprefix(prefix)


def added_lines(patch):
    """Yield new-file paths and inserted lines with their Git line numbers."""
    text = patch.decode("utf-8", errors="replace")
    path = None
    for section in patch_sections(text):
        if isinstance(section, str) and section.startswith("+++ "):
            path = new_patch_path(section)
        elif isinstance(section, Hunk) and path:
            context_rows = {old.patch_row for old in section.old}
            for line in section.new:
                if line.patch_row not in context_rows:
                    yield path, line


def _tint(colors, role, amount):
    background = bytes.fromhex(colors["background"][1:])
    accent = bytes.fromhex(colors[role][1:])
    tint = bytes(round(base + (rgb - base) * amount) for base, rgb in zip(background, accent))
    return "#" + tint.hex()


def _row_styles(colors, line_bg, dim_context):
    styles = {" ": "dim"} if dim_context else {}
    if line_bg:
        styles["-"] = "on " + _tint(colors, "diff_delete", 0.14)
        styles["+"] = "on " + _tint(colors, "diff_add", 0.14)
        styles["delete"] = "on " + colors.get("diff_delete_bg", "#382328")
        styles["insert"] = "on " + colors.get("diff_text_bg", "#2d474f")
    return styles


def _row_role(marker, pair):
    if marker == "+" and pair[0] is None:
        return "insert"
    if marker == "-" and pair[1] is None:
        return "delete"
    return marker


def render_side_by_side(
    patch: bytes,
    *,
    width: int,
    colored: bool = True,
    word_diff: bool = True,
    labels: tuple[str, str] | None = None,
    annotations: dict[tuple[str, int], list[str]] | None = None,
    syntax: bool = False,
    line_bg: bool = False,
    changed_bg: bool = False,
    dim_context: bool = False,
    dim_unchanged: bool = False,
    dim_changed: bool = False,
) -> bytes:
    if not patch:
        return patch
    rendered = _render_sections(
        patch_sections(patch.decode("utf-8", errors="replace"), syntax=syntax and colored),
        width=width, colored=colored, word_diff=word_diff, line_numbers=True, labels=labels, annotations=annotations,
        line_bg=line_bg, changed_bg=changed_bg, dim_context=dim_context, dim_unchanged=dim_unchanged,
        dim_changed=dim_changed,
    )
    if rendered is not None:
        return rendered
    from . import render_patch

    if colored and (syntax or line_bg or changed_bg or dim_context or dim_unchanged or dim_changed):
        return render_unified(patch, word_diff=word_diff, syntax=syntax, line_bg=line_bg, changed_bg=changed_bg,
                              dim_context=dim_context, dim_unchanged=dim_unchanged, dim_changed=dim_changed)
    return render_patch(patch) if colored else patch


def _render_sections(sections, *, width, colored, word_diff, line_numbers, labels=None, annotations=None,
                     line_bg=False, changed_bg=False, dim_context=False, dim_unchanged=False, dim_changed=False):
    if width < MIN_WIDTH:
        return None

    colors = _diff_colors()
    stream = StringIO()
    console = Console(
        file=stream, width=width, force_terminal=colored, no_color=not colored,
        color_system="truecolor" if colored else None,
    )
    output = Text()
    separate = False
    file_indent = "  " if line_numbers else ""
    hunk_indent = "    " if line_numbers else "  "
    styles = _row_styles(colors, line_bg or changed_bg, dim_context) if colored else {}
    row_colors = {"-": colors["diff_delete"], "+": colors["diff_add"], " ": colors["comment"]}
    left_rail_indent = hunk_indent if line_numbers or colored else ""
    rail_text = (f"{left_rail_indent}│ ", "   │ " if colored else " │ ")
    rails = [{marker: Text(rail, style=color) for marker, color in row_colors.items()}
             for rail in rail_text]
    annotation_width = min(48, width // 3) if annotations and width >= 72 else 0
    annotation_separator = Text(" │ ", style=colors["diff_annotation"])
    reserved = annotation_width + annotation_separator.cell_len if annotation_width else 0
    pane_width = (width - reserved - sum(rail[" "].cell_len for rail in rails)) // 2
    number_spacing = 1 if colored else 3

    def append_metadata(text, role):
        display = Text(_visible(text), style=colors[role])
        output.append(Text("\n").join(display.wrap(console, width, overflow="fold")))
        output.append("\n")

    def separate_sections():
        nonlocal separate
        if separate:
            output.append("\n")
            separate = False

    def append_file_metadata(lines, *, before_hunk=False):
        nonlocal separate
        while lines and not lines[-1]:
            lines.pop()
        if not lines:
            return
        heading = _file_header(lines, labels)
        is_file = heading is not None or lines[0].startswith("diff --git ")
        if is_file:
            separate_sections()
        if heading:
            append_metadata(file_indent + heading[0], heading[1])
        for line in lines:
            if heading and line.startswith(("diff --git ", "index ", "--- ", "+++ ")):
                continue
            if heading and heading[1] == "diff_rename" and line.startswith(("rename ", "similarity index ")):
                continue
            role = "diff_header" if line.startswith(("diff --", "--- ", "+++ ", "index ")) else "text"
            append_metadata(file_indent + line if is_file else line, role)
        if is_file:
            separate = not before_hunk

    def append_row(line_pair, panels, number_width, markers, notes=()):
        # Make an otherwise invisible indentation conversion visible in the
        # display only. Keep unified patches and structured source text intact.
        if all(line_pair):
            a, b = (_indent(line.text) for line in line_pair)
            if a != b and a.expandtabs(4) == b.expandtabs(4):
                for panel, indent in zip(panels, (a, b)):
                    if "\t" in indent:
                        panel.expand_tabs(4)
                        chars = []
                        for char in indent:
                            if char == "\t":
                                chars.append("→")
                                chars.extend(" " * (-len(chars) % 4))
                            else:
                                chars.append(char)
                        panel.plain = "".join(chars) + panel.plain[len(chars):]
        words_only = changed_bg and word_diff and all(line_pair) and markers[0] == "-"
        gutter_width = number_width + number_spacing
        fragments = [
            panel.wrap(console, pane_width - gutter_width, overflow="fold", tab_size=4)
            for panel in panels
        ]
        if annotation_width and notes:
            note_fragments = [
                fragment for note in notes
                for fragment in Text(_visible(note), style=colors["diff_annotation"]).wrap(
                    console, annotation_width, overflow="fold", tab_size=4,
                )
            ]
            fragments.append(note_fragments)
        for index, pair in enumerate(zip_longest(*fragments, fillvalue=None)):
            for side, (line, fragment) in enumerate(zip(line_pair, pair)):
                marker = markers[side]
                output.append(rails[side][marker if colored and line is not None else " "])
                render = Text()
                if not index and line is not None:
                    sign = "" if colored else f"{marker} "
                    number = f"{line.number:>{number_width}}" if line_numbers else ""
                    render.append(f"{sign}{number} ", style=row_colors[marker])
                else:
                    render.append(" " * gutter_width)
                if fragment is not None:
                    render.append(fragment)
                styled = not words_only and line is not None and marker in styles and (fragment is not None or not index)
                if not side or len(pair) == 3 and pair[2] is not None or (styled and marker != " "):
                    render.pad_right(max(0, pane_width - render.cell_len))
                if styled:
                    render.stylize_before(styles[_row_role(marker, line_pair)])
                output.append(render)
            if len(pair) == 3 and pair[2] is not None:
                output.append(annotation_separator)
                output.append(pair[2])
            output.append("\n")
        if notes and not annotation_width:
            for note in notes:
                append_metadata(f"    ↳ {note}", "diff_annotation")

    path = None
    metadata = []
    for section in sections:
        if isinstance(section, str):
            if section.startswith("+++ "):
                path = new_patch_path(section)
            if _COMMIT.match(section):
                append_file_metadata(metadata)
                metadata.clear()
                separate = bool(output)
                separate_sections()
                append_metadata(section, "diff_header")
            elif section or metadata:
                if section.startswith("diff --git ") or (
                    section.startswith("--- ") and metadata and not metadata[0].startswith("diff --git ")
                ):
                    append_file_metadata(metadata)
                    metadata.clear()
                metadata.append(section)
            continue
        append_file_metadata(metadata, before_hunk=isinstance(section, Hunk))
        metadata.clear()
        if isinstance(section, FileHeading):
            separate_sections()
            append_metadata(section.text, section.role)
            continue
        separate_sections()
        separate = True
        if section.header:
            match = _HUNK.match(section.header)
            context = section.header[match.end() if match else 2:]
            append_metadata(f"{hunk_indent}@@{context}", "diff_hunk")
        number_width = 0
        if line_numbers:
            largest = max(section.old[-1].number if section.old else 0, section.new[-1].number if section.new else 0)
            number_width = len(str(largest))
        if pane_width <= number_width + number_spacing:
            return None
        for old, new in aligned_lines(section):
            same = old is not None and new is not None and old.text == new.text
            markers = (" ", " ") if same else ("-", "+")
            notes = annotations.get((path, new.number), ()) if annotations and new is not None else ()
            panels = _panels(old, new, colors, word_diff, dim_unchanged and colored,
                             changed_bg and colored, dim_changed and colored)
            append_row((old, new), panels, number_width, markers, notes)
            if any(line is not None and line.no_newline for line in (old, new)):
                notes = tuple(Text(_NO_NEWLINE, style=colors["comment"]) if line is not None and line.no_newline else Text()
                              for line in (old, new))
                append_row((None, None), notes, number_width, (" ", " "))
    append_file_metadata(metadata)
    console.print(output, end="", soft_wrap=True)
    return stream.getvalue().encode("utf-8")


def render_unified(patch: bytes, *, word_diff: bool, syntax: bool, line_bg: bool,
                   changed_bg: bool, dim_context: bool, dim_unchanged: bool, dim_changed: bool = False) -> bytes:
    """Keep unified order, even when the second pass pairs nonadjacent rows."""
    from . import render_patch

    try:
        source = patch.decode("utf-8")
    except UnicodeDecodeError:
        return patch
    rows = source.split("\n")
    output = render_patch(patch).decode().split("\n")
    colors = _diff_colors()
    console = Console(color_system="truecolor")
    styles = _row_styles(colors, line_bg or changed_bg, dim_context)
    for hunk in patch_sections(source, syntax=syntax):
        if not isinstance(hunk, Hunk):
            continue
        for pair in aligned_lines(hunk):
            paired = word_diff and all(pair) and pair[0].text != pair[1].text
            for line, panel in zip(pair, _panels(*pair, colors, word_diff, dim_unchanged, changed_bg, dim_changed)):
                if not line or panel.plain != line.text:
                    continue
                marker = rows[line.patch_row][0]
                if not line.syntax and marker not in styles and not (
                    marker != " " and (dim_changed or (paired and dim_unchanged))
                ):
                    continue
                role = {"-": "diff_delete", "+": "diff_add", " ": "text"}[marker]
                text = Text(marker, style=colors[role])
                text.append(panel)
                if marker in styles and not (changed_bg and paired and marker != " "):
                    text.stylize_before(styles[_row_role(marker, pair)])
                output[line.patch_row] = "".join(
                    part.style.render(part.text) if part.style else part.text
                    for part in text.render(console)
                )
    return "\n".join(output).encode()

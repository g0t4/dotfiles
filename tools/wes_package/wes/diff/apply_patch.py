"""Display the apply_patch tool format without opening the files it names."""

import re

from .side_by_side import FileHeading, Hunk, Line, _render_sections


_FILE = re.compile(r"^\*\*\* (Add|Update|Delete) File: (.+)\n?", re.MULTILINE)


def _update_sections(rows):
    hunk = None
    for row, text in enumerate(rows):
        if text == "@@" or text.startswith("@@ "):
            if hunk is not None:
                yield hunk
            hunk = Hunk(text, [], [])
        elif text == "*** End of File" and hunk is not None:
            yield hunk
            yield text
            hunk = None
        elif text[:1] in (" ", "-", "+"):
            if hunk is None:
                if row:
                    raise ValueError("expected an update hunk")
                hunk = Hunk("@@", [], [])
            line = Line(number=0, text=text[1:], patch_row=row)
            if text[0] != "+":
                hunk.old.append(line)
            if text[0] != "-":
                hunk.new.append(line)
        else:
            raise ValueError("unrecognized update line")
    if hunk is not None:
        yield hunk


def _apply_patch_sections(patch):
    lines = patch.replace("\r\n", "\n").strip("\n").split("\n")
    if lines[0] != "*** Begin Patch" or lines[-1] != "*** End Patch":
        raise ValueError("expected a complete apply_patch payload")
    preamble, *files = _FILE.split("\n".join(lines[1:-1]))
    if preamble or not files:
        raise ValueError("expected an apply_patch file directive")
    for operation, path, body in zip(files[::3], files[1::3], files[2::3]):
        rows = body.removesuffix("\n").split("\n") if body else []
        if operation == "Update":
            if rows and rows[0].startswith("*** Move to: "):
                destination = rows.pop(0).removeprefix("*** Move to: ")
                yield FileHeading(f"Renamed {path} → {destination}", "diff_rename")
            else:
                yield FileHeading(path)
            yield from _update_sections(rows)
        elif operation == "Add":
            if any(not row.startswith("+") for row in rows):
                raise ValueError("expected added file lines")
            yield FileHeading(f"Added {path}", "diff_add")
            if rows:
                yield Hunk("", [], [Line(0, text[1:], row) for row, text in enumerate(rows)])
        else:
            if rows:
                raise ValueError("unexpected content in delete operation")
            yield FileHeading(f"Deleted {path}", "diff_delete")


def render_apply_patch(
    patch: str, *, width: int, colored: bool = True, word_diff: bool = True
) -> bytes | None:
    """Render a patch preview, or return None for literal display by the caller."""
    try:
        return _render_sections(
            _apply_patch_sections(patch),
            width=width, colored=colored, word_diff=word_diff, line_numbers=False,
        )
    except ValueError:
        return None

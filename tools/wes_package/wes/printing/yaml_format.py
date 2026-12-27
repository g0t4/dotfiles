"""Compact YAML with breathing room between multiline sequence items."""

import yaml
from yaml.events import (
    AliasEvent,
    CollectionEndEvent,
    CollectionStartEvent,
    ScalarEvent,
    SequenceStartEvent,
)


class _ReadableDumper(yaml.SafeDumper):
    pass


def _represent_string(dumper, value):
    # Literal blocks keep embedded newlines and dash-prefixed text readable.
    # Escape other YAML line separators: NEL in plain/single-quoted output
    # can be normalized to a space when loaded again.
    style = '"' if any(c in value for c in "\x85\u2028\u2029") else (
        "|" if "\n" in value else None
    )
    return dumper.represent_scalar(
        "tag:yaml.org,2002:str", value, style=style
    )


_ReadableDumper.add_representer(str, _represent_string)


def readable_yaml(obj: dict | list) -> str:
    """Separate adjacent list items if either renders across multiple lines.

    One-line items (including small mappings and empty collections) stay together.
    Spacing is based on YAML event boundaries, never on string contents. Anchors,
    aliases, insertion order, and SafeDumper's quoting rules are preserved.
    """
    text = yaml.dump(
        obj, Dumper=_ReadableDumper, default_flow_style=False,
        sort_keys=False, allow_unicode=True,
    )
    blank_before = set()
    # Each frame holds a collection's opening event and its immediate children.
    stack = []
    for event in yaml.parse(text):
        if isinstance(event, CollectionStartEvent):
            stack.append((event, []))
            continue
        if isinstance(event, CollectionEndEvent):
            opening, children = stack.pop()
            if isinstance(opening, SequenceStartEvent):
                for previous, current in zip(children, children[1:]):
                    if previous[1] or current[1]:
                        blank_before.add(current[0].line)
            start, end = opening.start_mark, event.end_mark
        elif isinstance(event, (ScalarEvent, AliasEvent)):
            start, end = event.start_mark, event.end_mark
        else:
            continue

        if stack:
            # Collection end marks may include whitespace before the next item.
            # Strip that whitespace when deciding whether the item is multiline.
            multiline = "\n" in text[start.index:end.index].rstrip()
            stack[-1][1].append((start, multiline))

    lines = text.splitlines(keepends=True)
    return "".join(
        # Reuse existing blank lines, especially those belonging to a |+ block:
        # adding another there would change the scalar's trailing newlines.
        ("\n" if index in blank_before and lines[index - 1].strip() else "") + line
        for index, line in enumerate(lines)
    )

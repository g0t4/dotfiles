"""Inspect saved Stream Deck profiles, including dials and nested actions."""

import argparse
from collections import Counter

from rich.text import Text

from .profiles import device_names, list_profiles, profile
from ..printing.print import console
from ..printing.tree_wrapper import TreeWrapper


def _button_label(btn) -> str:
    """One-line summary of a button for tree display."""
    bits = [btn.pos, btn.controller]
    if btn.child_path:
        bits.append("." + ".".join(map(str, btn.child_path)))
    if btn.name:
        bits.append(btn.name)
    if btn.uuid:
        bits.append(btn.uuid)
    if btn.title:
        bits.append(repr(btn.title))
    if btn.label:
        bits.append(f"label={btn.label!r}")
    return "  ".join(bits)


def _print_profile_node(root: TreeWrapper, prof, hits, names) -> None:
    """Level 1: device + profile; level 2: page/controller/pos groups;
    level 3: matching buttons, with grouped-button sub-actions nested below.

    Grouped buttons (Multi Action routines, Key Logic) dump their sub-actions
    as extra levels, since Button.children() walks nested Actions.
    """
    name = names.get(prof.device_id, prof.device_id)
    counts = Counter(
        b.controller if not b.child_path else "children" for b in hits
    )
    node = root.add(
        Text.from_markup(
            f"[bold]{name}[/] — {prof.name} ({prof.uuid[:8]}) "
            f"app={prof.app}  {dict(counts)}"
        )
    )
    # group hits by page + controller + position so grouped-button children
    # nest under their container
    by_pos: dict[tuple, list] = {}
    order: list[tuple] = []
    for b in hits:
        key = (b.layout.page_uuid, b.controller, b.pos)
        if key not in by_pos:
            by_pos[key] = []
            order.append(key)
        by_pos[key].append(b)
    for key in order:
        page_uuid, controller, pos = key
        group = node.add(f"page {page_uuid[:8]}  {controller}  {pos}")
        for b in by_pos[key]:
            group.add(_button_label(b))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples
  python -m wes.streamdeck list
  python -m wes.streamdeck show 'Slop Reel' --device 4+ --controller Encoder
  python -m wes.streamdeck find Hotkey --device 3XL --recursive
  python -m wes.streamdeck inventory --recursive""",
    )
    parser.add_argument(
        "command",
        nargs="?",
        default="list",
        choices=("list", "show", "find", "inventory"),
    )
    parser.add_argument("query", nargs="*")
    parser.add_argument("--device", help="device name or ID")
    parser.add_argument("--controller", help="Keypad, Encoder or Neo")
    parser.add_argument(
        "--recursive", action="store_true", help="include container children"
    )
    args = parser.parse_args(argv)
    query = " ".join(args.query)
    if args.command in ("show", "find") and not query:
        parser.error("supply a profile or search term")
    names = device_names()
    root = TreeWrapper()
    options = dict(controller=args.controller, recursive=args.recursive)
    if args.command == "show":
        prof = profile(query, device=args.device)
        _print_profile_node(root, prof, list(prof.buttons(**options)), names)
    else:
        for p in list_profiles():
            name = names.get(p.device_id, p.device_id)
            if args.device and args.device not in (name, p.device_id):
                continue
            if args.command == "find":
                hits = p.find(contains=query, **options)
                if not hits:
                    continue
            else:
                hits = list(p.buttons(**options))
            _print_profile_node(root, p, hits, names)
    console.print(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

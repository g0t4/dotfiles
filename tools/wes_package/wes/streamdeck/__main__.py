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


def _print_profile_node(root: TreeWrapper, prof, hits, names, verbose=False) -> None:
    """Level 1: device + profile; level 2: one node per page; level 3: the
    matching buttons (each already shows controller + position), with
    grouped-button sub-actions nested below.

    Grouped buttons (Multi Action routines, Key Logic) dump their sub-actions
    as extra levels, since Button.children() walks nested Actions.

    With ``verbose=True`` each button's Settings are nested beneath it as a
    key/value sub-tree (dial Hotkeys arrays, etc.).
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
    # group hits by page so each page appears once, then buttons under it
    by_page: dict[str, list] = {}
    order: list[str] = []
    for b in hits:
        page_uuid = b.layout.page_uuid
        if page_uuid not in by_page:
            by_page[page_uuid] = []
            order.append(page_uuid)
        by_page[page_uuid].append(b)
    for page_uuid in order:
        page = node.add(f"page {page_uuid[:8]}")
        # only top-level buttons get their own node; recursive children are
        # nested underneath their container instead of listed flat. A matched
        # child also pulls in its (unmatched) container so the nesting makes sense.
        # map each hit to its nearest rendered ancestor by (page, pos, depth):
        # a child belongs under the shallowest button at the same pos with a
        # shorter child_path. (child_path indices can skip levels because
        # wrapper nodes inside Multi Action/Key Logic have no UUID, so path
        # arithmetic alone is unreliable -- e.g. container () with child
        # (0, 0) where (0,) was never yielded.)
        children_of: dict[tuple, list] = {}
        for b in by_page[page_uuid]:
            if not b.child_path:
                continue
            candidates = [
                h
                for h in by_page[page_uuid]
                # same page AND position; depth ordering only (path indices can
                # skip levels inside grouped buttons, so no prefix comparison)
                if h.layout.page_uuid == b.layout.page_uuid
                and h.pos == b.pos
                and len(h.child_path) < len(b.child_path)
            ]
            if not candidates:
                continue
            parent = min(candidates, key=lambda h: len(h.child_path))
            children_of.setdefault(id(parent), []).append(b)
        tops = [b for b in by_page[page_uuid] if not b.child_path]
        for b in tops:
            btn_node = page.add(_button_label(b))
            _add_button_details(btn_node, b, children_of, verbose)


def _add_button_details(btn_node, btn, children_of, verbose) -> None:
    """Attach Settings (verbose) and recursive child actions under a button."""
    if verbose and btn.settings:
        btn_node.add("Settings:").list_key_value_pairs(btn.settings)
    for child in children_of.get(id(btn), []):
        child_node = btn_node.add(_button_label(child))
        _add_button_details(child_node, child, children_of, verbose)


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
    parser.add_argument(
        "--verbose", action="store_true",
        help="nest each button's Settings beneath it as a key/value sub-tree",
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
        _print_profile_node(
            root, prof, list(prof.buttons(**options)), names, args.verbose
        )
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
            _print_profile_node(root, p, hits, names, args.verbose)
    console.print(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

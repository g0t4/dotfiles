"""Inspect saved Stream Deck profiles, including dials and nested actions."""

import argparse
from collections import Counter

from .profiles import device_names, list_profiles, profile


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
    profiles = (
        [profile(query, device=args.device)]
        if args.command == "show"
        else list_profiles()
    )
    for p in profiles:
        name = names.get(p.device_id, p.device_id)
        if args.device and args.device not in (name, p.device_id):
            continue
        options = dict(controller=args.controller, recursive=args.recursive)
        hits = (
            p.find(contains=query, **options)
            if args.command == "find"
            else list(p.buttons(**options))
        )
        if not hits and args.command == "find":
            continue
        counts = Counter(b.controller if not b.child_path else "children" for b in hits)
        print(name, p.name, p.uuid[:8], p.app, dict(counts))
        if args.command != "list":
            for b in hits:
                print(
                    " ",
                    b.layout.page_uuid[:8],
                    b.controller,
                    b.pos,
                    ".".join(map(str, b.child_path)),
                    b.name,
                    b.uuid,
                    repr(b.title),
                    repr(b.label),
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

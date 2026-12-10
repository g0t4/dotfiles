"""CLI: python -m wes.streamdeck <list|show|find> [args]"""

from __future__ import annotations

import sys

from .profiles import list_profiles, profile


def _print_button(b) -> None:
    print(f"  {b.pos:>5}  {b.name:<14} {b.uuid:<45} title={b.title!r} label={b.label!r}")


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "list"

    if cmd == "list":
        for p in list_profiles():
            n_buttons = sum(1 for _ in p.buttons())
            print(f"{p.name:<20} {p.uuid}  ({n_buttons} buttons)")
        return 0

    if cmd == "show":
        prof = profile(argv[1])
        print(prof, "->", prof.dir)
        for layout in prof.layouts:
            print(f"device {layout.device_uuid}  {layout.manifest_path}")
            for b in layout.buttons():
                _print_button(b)
        return 0

    if cmd == "find":
        needle = " ".join(argv[1:])
        for p in list_profiles():
            hits = p.find(contains=needle)
            for b in hits:
                print(f"{p.name}:")
                _print_button(b)
        return 0

    print(__doc__)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

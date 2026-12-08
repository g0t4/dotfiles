"""CLI for wes.spotlight: ``spotlight X Y W H [--label TEXT] [--clear]``."""

from __future__ import annotations

import argparse

from wes.spotlight import clear, spotlight


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="spotlight",
        description="Draw a colored frame around a screen region to point at it.",
    )
    parser.add_argument("rect", nargs="*", type=float, metavar="X Y W H")
    parser.add_argument("--color", default="red")
    parser.add_argument("--width", type=float, default=4)
    parser.add_argument("--seconds", type=float, default=15)
    parser.add_argument("--label")
    parser.add_argument("--label-color", default="white")
    parser.add_argument("--engine", choices=("auto", "hs", "py"), default="auto")
    parser.add_argument("--clear", action="store_true", help="remove any frame and exit")
    args = parser.parse_args()

    if args.clear:
        clear()
        print("cleared")
        return
    if len(args.rect) != 4:
        parser.error("rect needs X Y W H (or use --clear)")
    used = spotlight(
        args.rect,
        color=args.color,
        width=args.width,
        seconds=args.seconds,
        label=args.label,
        label_color=args.label_color,
        engine=args.engine,
    )
    print(f"spotlight on via {used} engine")


if __name__ == "__main__":
    main()

"""Slop Reel's macOS Stream Deck layouts. Run with --install to fill blank profiles."""

import argparse
import shutil
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from wes.streamdeck import (
    create_profile,
    device_names,
    hotkey,
    list_profiles,
    restarted_stream_deck,
)

BLUE = "#94c8ff"
MINT = "#63e2cd"
AMBER = "#ffbc70"
LILAC = "#d6afff"
GREEN = "#9bef94"
PLAY = ("Space", "Play", "Pause", BLUE)
FRAME = [("Left", "Frame", "Back", BLUE), ("Right", "Frame", "Next", BLUE)]
CUTS = [("[", "Take", "Prev", MINT), ("]", "Take", "Next", MINT)]
FULL = ("F", "Full", "Take", MINT)
BACK = ("Esc", "Back", "To edit", LILAC)
GOOD = ("V", "Good", "Job", GREEN)
COPY = ("Y", "Copy", "Cut", LILAC)
NEXT = ("N", "Next", "Pending", GREEN)
PREVIEW = ("P", "Play", "Cut", MINT)
SET_IN = ("I", "Set", "In", MINT)
SET_OUT = ("O", "Set", "Out", AMBER)
PRECISION = ("K", "Step", "1f / 5ms", LILAC)
TAIL = ("U", "Last", "2 sec", AMBER)
ZOOM = [
    ("-", "Zoom", "Out", BLUE),
    ("0", "Fit", "Wave", BLUE),
    ("=", "Zoom", "In", BLUE),
]
SPEED = [
    ("Cmd+-", "Speed", "Slower", LILAC),
    ("Cmd+0", "1x", "Speed", LILAC),
    ("Cmd+=", "Speed", "Faster", LILAC),
]
TRIM = [
    ("A", "In", "Earlier", MINT),
    ("D", "In", "Later", MINT),
    ("J", "Out", "Earlier", AMBER),
    ("L", "Out", "Later", AMBER),
]
# Each row starts at the indicated zero-based column.
ROWS = {
    "1XL": [
        (
            0,
            [
                ("Cmd+O", "Open", "Video", BLUE),
                ("Cmd+Left", "Video", "Prev", BLUE),
                ("Cmd+Right", "Video", "Next", BLUE),
                ("Shift+/", "Keys", "Help", LILAC),
            ],
        ),
        (
            0,
            [
                ("T", "Word", "Times", MINT),
                ("B", "Breath", "Marks", MINT),
                ("Shift+L", "Log", "Wave", MINT),
                ("M", "Cycle", "Zoom", MINT),
            ],
        ),
        (
            0,
            [
                ("Down", "Change", "Prev", AMBER),
                ("Up", "Change", "Next", AMBER),
                ("Z", "Frame", "Zoom", AMBER),
                ("Shift+Z", "Change", "Frames", AMBER),
            ],
        ),
        (
            0,
            [
                ("Cmd+Shift+C", "Copy", "Time", LILAC),
                ("Cmd+Opt+Shift+C", "Copy", "Secs", LILAC),
                COPY,
                BACK,
            ],
        ),
    ],
    "2XL": [
        (1, [("Home", "Go", "Start", BLUE), *CUTS, ("End", "Go", "End", BLUE)]),
        (
            1,
            [
                ("Opt+Left", "View", "-25%", MINT),
                ("Shift+Left", "Back", "1 sec", MINT),
                ("Shift+Right", "Next", "1 sec", MINT),
                ("Opt+Right", "View", "+25%", MINT),
            ],
        ),
        (1, [*FRAME, PLAY, FULL]),
        (1, [*SPEED, *ZOOM]),
    ],
    "3XL": [
        (
            0,
            [
                ("C", "Apply", "Playground", LILAC),
                *CUTS,
                NEXT,
                GOOD,
                COPY,
                BACK,
                ("Z", "Undo", "Playground", LILAC),
            ],
        ),
        (0, [SET_IN, FULL, *TRIM, ("R", "Reset", "Cut", AMBER), SET_OUT]),
        (
            0,
            [
                PRECISION,
                *FRAME,
                PLAY,
                PREVIEW,
                TAIL,
                ("M", "Cycle", "Zoom", BLUE),
                ("S", "Split", "Here", MINT),
            ],
        ),
        (
            0,
            [
                ("B", "Clone", "Piece", MINT),
                *SPEED,
                *ZOOM,
                ("X", "Remove", "Piece", AMBER),
            ],
        ),
    ],
    "4+": [(0, [FULL, BACK, PRECISION, GOOD]), (0, [SET_IN, SET_OUT, PLAY, COPY])],
}
DIALS = [
    ("Trim In", "A", "D", "P"),
    ("Trim Out", "J", "L", "U"),
    ("Frame", "Left", "Right", "Space"),
    ("Zoom", "-", "=", "0"),
]


def face(chord, name, detail, color):
    for word, symbol in {
        "Ctrl+": "⌃",
        "Cmd+": "⌘",
        "Opt+": "⌥",
        "Shift+": "⇧",
        "Left": "←",
        "Right": "→",
        "Up": "↑",
        "Down": "↓",
    }.items():
        chord = chord.replace(word, symbol)
    image = Image.new("RGB", (144, 144), "#101924")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((2, 2, 141, 141), radius=15, outline=color, width=4)
    for y, text, size, ink in [
        (26, chord, 28, "#c6d6e5"),
        (69, name, 42, color),
        (111, detail, 26, "white"),
    ]:
        while True:
            font = ImageFont.truetype(
                "/System/Library/Fonts/Menlo.ttc"
                if y == 26
                else "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                size,
                index=1 if y == 26 else 0,
            )
            if draw.textlength(text, font=font) <= 128:
                break
            size -= 1
        draw.text((72, y), text, font=font, anchor="mm", fill=ink)
    return image


def keys(device):
    for row, (first, entries) in enumerate(ROWS[device]):
        for col, entry in enumerate(entries, first):
            yield f"{col},{row}", entry
    if device == "1XL":
        yield "6,0", ("Cmd+Shift+T", "Reopen", "Last", MINT)
        yield "7,0", ("Ctrl+Opt+Shift+Cmd+/", "Close", "Others", AMBER)


def put_key(page, pos, entry):
    images = page.manifest_path.parent / "Images"
    images.mkdir(exist_ok=True)
    chord, name, detail, _ = entry
    action = hotkey(chord, title=f"{name} {detail}")
    path = images / (action["ActionID"] + ".png")
    face(*entry).save(path)
    action["States"][0].update(Image="Images/" + path.name, ShowTitle=False)
    page.set_button(pos, action)


def populate(page, device):
    if list(page.buttons()):
        raise ValueError(f"{device} page is not blank")
    for pos, entry in keys(device):
        put_key(page, pos, entry)
    if device == "4+":
        for col, (label, left, right, press) in enumerate(DIALS):
            page.set_button(
                f"{col},0",
                hotkey(press, left=left, right=right, title=label),
                controller="Encoder",
            )
    page.save()


def install(app):
    app = app.expanduser().resolve(strict=True)
    names = device_names()
    backup = Path(tempfile.mkdtemp(prefix="slop-reel-decks-"))
    print("Backup", backup, flush=True)
    with restarted_stream_deck():
        profiles = list_profiles()
        for device in ROWS:
            matches = [p for p in profiles if names.get(p.device_id) == device]
            existing = [p for p in matches if p.app == str(app)]
            if len(existing) == 1:
                target = existing[0]
                if list(target.buttons()):
                    print("Preserving populated profile", device)
                    continue
                shutil.copytree(target.dir, backup / target.dir.name)
            else:
                defaults = [p for p in matches if p.app == "*"]
                if len(defaults) != 1 or existing:
                    raise ValueError(f"Cannot identify unique profile on {device}")
                target = create_profile("Slop Reel", like=defaults[0], app=app)
            populate(target.current_page, device)
            print(device, target.name, len(list(target.buttons())), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, epilog="Example: python deck.py --install"
    )
    parser.add_argument("--install", action="store_true")
    parser.add_argument(
        "--app", type=Path, default=Path.home() / "Applications/Slop Reel.app"
    )
    args = parser.parse_args()
    if args.install:
        install(args.app)
    else:
        for deck in ROWS:
            print(deck, [(pos, entry[0]) for pos, entry in keys(deck)])
        print("Dials", DIALS)

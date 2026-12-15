"""Stream Deck System Hotkey actions for macOS ANSI key positions."""

from .profiles import new_action

_CODES = {
    "A": 0,
    "S": 1,
    "D": 2,
    "F": 3,
    "H": 4,
    "G": 5,
    "Z": 6,
    "X": 7,
    "C": 8,
    "V": 9,
    "B": 11,
    "Q": 12,
    "W": 13,
    "E": 14,
    "R": 15,
    "Y": 16,
    "T": 17,
    "1": 18,
    "2": 19,
    "3": 20,
    "4": 21,
    "6": 22,
    "5": 23,
    "=": 24,
    "9": 25,
    "7": 26,
    "-": 27,
    "8": 28,
    "0": 29,
    "]": 30,
    "O": 31,
    "U": 32,
    "[": 33,
    "I": 34,
    "P": 35,
    "L": 37,
    "J": 38,
    "K": 40,
    ",": 43,
    "/": 44,
    "N": 45,
    "M": 46,
    ".": 47,
}
_SPECIAL = {
    "Space": (32, 49),
    "Esc": (0x1000000, 53),
    "Return": (0x1000004, 36),
    "Home": (0x1000010, 115),
    "End": (0x1000011, 119),
    "Left": (0x1000012, 123),
    "Up": (0x1000013, 126),
    "Right": (0x1000014, 124),
    "Down": (0x1000015, 125),
}
_MODIFIERS = {"Shift": 1, "Ctrl": 2, "Opt": 4, "Cmd": 8}


def _slot(chord):
    if not chord:
        return {"KeyModifiers": 0, "QTKeyCode": 0x1FFFFFF, "VKeyCode": -1}
    *modifiers, key = chord.split("+")
    try:
        qt, native = (
            _SPECIAL[key]
            if key in _SPECIAL
            else (ord(key.upper()), _CODES[key.upper()])
        )
        mask = sum(_MODIFIERS[m] for m in set(modifiers))
    except (KeyError, TypeError) as error:
        raise ValueError(f"Unsupported shortcut {chord!r}") from error
    return {"KeyModifiers": mask, "QTKeyCode": qt, "VKeyCode": native}


def hotkey(press=None, *, left=None, right=None, title="", image=""):
    """Build a keypad press or a dial with left/right turns and optional press."""
    encoder = left is not None or right is not None
    if not any((press, left, right)):
        raise ValueError("Expected a shortcut")
    slots = (left, right, press, None) if encoder else (press, None, None, None)
    action = new_action(
        "com.elgato.streamdeck.system.hotkey",
        name="Hotkey",
        plugin_name="Activate a Key Command",
        title=title,
        image=image,
        settings={"Coalesce": True, "Hotkeys": [_slot(chord) for chord in slots]},
    )
    if encoder:
        action["Encoder"] = {}
    if image:
        action["States"][0]["ShowTitle"] = False
    return action

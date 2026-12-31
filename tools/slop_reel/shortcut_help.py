"""Slop Reel's fixed shortcuts, displayed using the shared Qt reference."""

import sys

from PySide6.QtCore import Qt
from wes.qt.shortcuts import ShortcutReference


class ShortcutHelp(ShortcutReference):
    def __init__(self, parent):
        command = "⌘" if sys.platform == "darwin" else "Ctrl+"
        rows = [
            ("?", "Show keyboard shortcuts"),
            ("Home / gg", "Jump to start of full timeline"),
            ("End / G", "Jump to last frame of full timeline"),
            ("Space", "Play / pause"),
            ("← / →", "Previous / next source frame"),
            ("Shift+← / →", "Back / forward one second"),
            ("↓ / ↑", "Previous / next material change"),
            (command + "− / +", "Decrease / increase playback speed by 0.5×"),
            (command + "0", "Reset playback speed to 1×"),
            (command + "← / →", "Previous / next video in the playlist"),
            ("M", "Cycle waveform timeline zoom"),
            ("W", "Waveform height · compact / one third / half"),
            ("− / = / 0", "Waveform zoom out / in / fit"),
            ("[ / ]", "Previous / next take boundary"),
            ("H / Shift+H", "Next / previous highlight (wraps)"),
            ("R", "Hide / show review highlights"),
            ("F", "Open full take at playhead · Esc to return"),
            ("C", "Open temporary Playground · apply from Full Take"),
            ("Y", "Copy take feedback or playhead reference"),
            ("V", "Toggle Good Job for this cut"),
            ("N", "Next cut awaiting approval (wraps)"),
            (
                "⌥← / →" if sys.platform == "darwin" else "Alt+← / →",
                "Seek by a quarter of the visible timeline",
            ),
            ("T", "Toggle WhisperX word timings"),
            ("B", "Toggle Respiro-en breath predictions"),
            ("U", "Humps · click a sound to select it, or Shift+click once"),
            ("/", "Annotate the selected sound · Enter saves"),
            ("I / O", "Mark audio In / Out at playhead, or drag on the waveform"),
            ("Space / R", "Selected audio · listen / include context"),
            ("B T C S L O Q X", "Selected audio · breath, typing, click, speech, laugh, other, quiet, unsure"),
            ("Enter / Esc", "Save / cancel audio labels"),
            ("L", "Toggle logarithmic waveform amplitude"),
            ("A / Shift+A", "Audio levels · toggle / next flagged passage"),
            ("Z", "Frame zoom"),
            ("Shift+Z", "Changed-frame sequence"),
            ("F6 (hold)", "Dictate into the chat box; release to insert"),
            (
                "⇧⌘C" if sys.platform == "darwin" else "Ctrl+Shift+C",
                "Copy timecode · [hh:]mm:ss.mmm",
            ),
            (
                "⇧⌥⌘C" if sys.platform == "darwin" else "Ctrl+Alt+Shift+C",
                "Copy seconds · 95.533s",
            ),
            (command + "Return", "Send message"),
            (command + "O", "Open video"),
            ("⇧⌘T" if sys.platform == "darwin" else "Ctrl+Shift+T", "Reopen last closed review"),
            (
                "⇧⌘R" if sys.platform == "darwin" else "Ctrl+Shift+R",
                "Restart Slop Reel",
            ),
            (command + "W", "Close review window"),
            (command + "Q / F9", "Quit Slop Reel"),
            ("Esc", "Close this reference or a frame popup"),
        ]
        k = Qt.Key
        ctrl, shift, alt = k.Key_Control, k.Key_Shift, k.Key_Alt
        bindings = [
            [{shift, k.Key_Slash}],
            [{k.Key_Home}, {k.Key_G}],
            [{k.Key_End}, {shift, k.Key_G}],
            [{k.Key_Space}],
            [{k.Key_Left}, {k.Key_Right}],
            [{shift, k.Key_Left}, {shift, k.Key_Right}],
            [{k.Key_Down}, {k.Key_Up}],
            [{ctrl, k.Key_Minus}, {ctrl, k.Key_Equal}, {ctrl, shift, k.Key_Equal}],
            [{ctrl, k.Key_0}],
            [{ctrl, k.Key_Left}, {ctrl, k.Key_Right}],
            [{k.Key_M}],
            [{k.Key_W}],
            [{k.Key_Minus}, {k.Key_Equal}, {k.Key_0}],
            [{k.Key_BracketLeft}, {k.Key_BracketRight}],
            [{k.Key_H}, {shift, k.Key_H}],
            [{k.Key_R}],
            [{k.Key_F}],
            [{k.Key_C}],
            [{k.Key_Y}],
            [{k.Key_V}],
            [{k.Key_N}],
            [{alt, k.Key_Left}, {alt, k.Key_Right}],
            [{k.Key_T}],
            [{k.Key_B}],
            [{k.Key_U}],
            [{k.Key_Slash}],
            [{k.Key_I}, {k.Key_O}],
            [{k.Key_Space}, {k.Key_R}],
            [{getattr(k, "Key_" + letter)} for letter in "BTCSLOQX"],
            [{k.Key_Return}, {k.Key_Enter}, {k.Key_Escape}],
            [{k.Key_L}],
            [{k.Key_A}, {shift, k.Key_A}],
            [{k.Key_Z}],
            [{shift, k.Key_Z}],
            [{k.Key_F6}],
            [{ctrl, shift, k.Key_C}],
            [{ctrl, alt, shift, k.Key_C}],
            [{ctrl, k.Key_Return}],
            [{ctrl, k.Key_O}],
            [{ctrl, shift, k.Key_T}],
            [{ctrl, shift, k.Key_R}],
            [{ctrl, k.Key_W}],
            [{ctrl, k.Key_Q}, {k.Key_F9}],
            [{k.Key_Escape}],
        ]
        super().__init__(
            parent,
            [
                (keys, action, alternatives)
                for (keys, action), alternatives in zip(rows, bindings, strict=True)
            ],
            hint="Player shortcuts apply outside the chat editor.\nHold F6 to dictate, including while editing your message.",
        )

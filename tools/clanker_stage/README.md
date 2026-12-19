# Clanker Stage

Run `./stage turntable` for a double barrel next to the pointer. The launcher
compiles the Swift sources on first use with the macOS developer tools.
Run `./stage --help` for live commands and frame export.

## How the hands move

In [Hands.swift](Hands.swift), each hand has a root node. Rotate that and the
wrist, palm and digits move together. Each finger is a chain of three joints.
The first carries the whole finger, the second carries the last two segments,
and the third carries just the tip. The middle finger's curl goes from one to
zero and back. The second hand starts 65 ms later.

In [main.swift](main.swift), the turntable holds the extended pose while
rotating each hand around its own vertical axis. The live SceneKit view and
the transparent PNG exporter both use the same pose function.

## Live control

Start `./stage live` with a terminal or pipe open. Send one command per line.
Try `turntable`, then `note Side by side.`, then `here` after moving the mouse.
Use `status` to inspect the panel, `hide` to dismiss it or `quit` to exit.

The floating panel ignores clicks. It stays at a screen location across Spaces,
including when you switch apps. It samples pointer position at launch and on
`here`. It has no knowledge of the underlying window, selection or caret.

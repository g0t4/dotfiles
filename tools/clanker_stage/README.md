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

## See the scene graph in motion

Run `./stage lesson` for a 35-second walkthrough beside the pointer.
It takes apart the actual middle finger, then changes one thing at a time.
Watch the mint tip when the gold base rotates. The tip keeps its position
relative to the pink segment even as it moves across the screen. That is
the central idea of a scene graph. Each node lives in its parent's space.

The last scenes move the light and the camera separately. SceneKit renders
the view through that camera. AppKit places the resulting view on the desktop
and draws the captions.

The caption takes keyboard focus at launch. Press **←** to replay the current
scene or go back one scene within the first 0.8 seconds. **→** advances.
**Space** pauses and reveals a draggable timeline. Press it again to resume.
The lesson waits at the end for **Space** to replay or **Esc** to close.
Drag the caption to move the lesson or press **C** to center it on its display.
Click the caption to regain keyboard control after switching apps.
Only the caption and timeline accept clicks.

Run the playback and scene reset checks with
`swiftc Hands.swift Lesson.swift Lesson_test.swift -o /tmp/lesson-test && /tmp/lesson-test`.

## Local and world coordinates

Run `./stage coordinates` for the next lesson. Pause halfway through the
quarter turn in scene 4. The white tip is always two units along the
finger's own Y axis. Its position in the grid changes as the base rotates.
In scene 7, the orange ring belongs to the world and the mint ring belongs
to the tip. Their parents determine which motion they inherit.

## Counter-rotation

Run `./stage coordinates ':wes:'` to attach the falling-chair Genmoji to the fingertip.
Try another short label in the quotes. In scene 5 the tag rotates locally
by the opposite angle to its parent. Since both turns use the same axis,
their angles add to zero. The tag still travels with the fingertip.

## Pivots

Run `./stage pivot` to compare a 90° spin around the center of the
Genmoji with a 90° fall around a wheel. The mint point is the pivot.
The orange dots trace the center every five degrees. Each point sweeps
an arc of length `radius × angle in radians`.

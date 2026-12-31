# Slop Reel

A local video inspection workbench with libmpv playback and agent chat above
a full-width waveform timeline. It shares LangChain connections and the
append-only trace serializer with Clanker, but runs in its own process/venv.

## What belongs in the Playground?

**Build controls for edits people make repeatedly. Leave room for edits
nobody anticipated.** A missing control should never force someone to
compromise an edit or translate their idea into a series of tool operations.

For a rare, complex edit, describe the outcome. The agent can make the
edit in code and render it for review. If the timing feels off, say what
you noticed and watch the next version.

When repeating an edit becomes tedious, factor the recurring steps into
reusable code. The review process can stay exactly the same. Add a control
only if direct manipulation would make iteration easier for the reviewer.

## Run

Requires `uv`, `ffmpeg`/`ffprobe`, and libmpv. On this machine libmpv is supplied
by Nix at `~/.nix-profile/lib/libmpv.dylib`; Homebrew's `/opt/homebrew/lib` is also
detected. `brew install mpv ffmpeg` supplies these dependencies on another Mac.

```sh
./tools/slop_reel/slop-reel '/path/to/video.mp4'
```

Fresh Xonsh sessions also have `slop-reel /path/to/video.mp4`.
The launcher provisions/uses `tools/slop_reel/.venv` with uv.
Pass one or more video paths; multiple paths open as one review playlist. With no paths, a launch
screen offers a file picker and accepts dropped files. **⌘O** opens more videos.

## macOS application

```sh
./tools/slop_reel/install-macos.sh
open -a 'Slop Reel' '/path/to/video.mp4'
```

The installer builds and registers `~/Applications/Slop Reel.app`, with a dedicated
icon, Dock identity, app-switcher entry, and video document types for Finder's
**Open With** menu. Launch it from Applications/Dock/Spotlight to select a file,
drop videos onto its Dock icon or launch screen, or use **File → Open Video…**.
Opening an already-open video focuses its existing review and conversation;
different videos have independent playback and traces. **⌘W** closes the current
window; **⌘Q** or **F9** quits and closes all review windows, stopping their work.

`sr`/`slop-reel` prefer the installed bundle executable and keep their original
source/uv fallback when it is absent. Direct CLI invocations start a separate
process; Finder/`open -a` delivers files to an existing application process.
CLI relative paths resolve from the calling shell's working directory, including
quoted filenames containing spaces. Pass a video file to Slop Reel; `.` itself is
a directory, not a video. Bundle startup preserves the caller's working directory.

This is a py2app **alias bundle**, like Pip Rot: it loads this live checkout and
its virtualenv, rather than copying the project into a portable distribution.
Edit and restart normally. Reinstall after moving the checkout, replacing Python
or its virtualenv, changing media-tool locations, or updating the icon/bundle
metadata. Slop Reel adds the `ffmpeg`/`ffprobe` directories discovered at install
time to its PATH at startup, including when opened from Hammerspoon or Finder.
Build dependencies are locked in the optional `macos` uv group.
Build output/log: `tools/slop_reel/build/`.

Registration requires a working macOS desktop/Launch Services session. If the
installer reports a registration failure after copying the bundle, rerun it from
your normal desktop terminal. It leaves existing default video handlers alone.
To make Slop Reel your default, select a video in Finder → **Get Info → Open with
→ Slop Reel → Change All…**; repeat for each desired video type. To uninstall,
move `~/Applications/Slop Reel.app` to Trash; source files and traces remain.

The editable icon master is [assets/slop-reel.svg](assets/slop-reel.svg).
`build_icon.py` renders the PNG preview and multi-resolution ICNS used by the app.

See the [test media policy](NOTES.md#test-media-policy) for course clips and fixtures.

## Normalize clips before editing

Make new MP4s with a shared zero start for picture and sound.

```sh
python3 tools/slop_reel/normalize_video.py --output-dir ./zero-start ./clips/*.mp4
```

The tool keeps the first video and audio tracks, or video alone for a silent
clip. It cuts at the first video frame at or after audio begins and trims both
tracks on the same source clock. Output uses H.264 without B-frames and ALAC
audio to avoid negative packet times from frame reordering or encoder priming.
The tool verifies the container, decoded starts, and every packet before
writing the final filename. Use a separate output directory for the copies.
Existing files are preserved.

## Hand a moment to Codex

Click **Just Tap!™ · F13** beside Labels, or map a pedal to F13 while the
review window is active. Keep watching. Only an explicit tap sends a message.
Saving a label, selecting audio and playing a range stay local.

The tap captures the selection (including pending tags and note), otherwise
the just-saved label until playback moves, otherwise the playhead. It includes
the reviewed file path, size, modification time, millisecond positions and
overlapping take numbers. No media is attached. The request asks Codex to
check the lead-in, make the editorial call and preserve existing work.

Pair once from a shell running inside the intended local Codex thread.

```sh
slop-reel --pin-codex
```

To switch from a regular shell, supply the thread UUID as the argument to
`--pin-codex`. The pin lives in `~/.local/state/slop-reel/codex-thread`.
An explicit `SLOP_REEL_CODEX_THREAD` overrides it for one process. Taps use
`codex queue --resume` in the background. Queued means the CLI accepted the
message. If resume fails, reopen that thread to pick up the queued request.

## Label sounds in the review waveform

Drag either way across the main waveform. The mint selection pauses the video.
Drag an edge to refine it. **=** zooms around the selection. For keyboard
selection press **I** at the start, move the playhead, then press **O** at
the exclusive end. A normal click still seeks.

Selecting a range or showing saved labels keeps the waveform in place.
The window grows downward when there's room. Near the bottom of the screen,
or in a maximized or full-screen window, the video shrinks to make room
above the waveform. Closing the tools gives back the extra height unless
you resized the window yourself.

**Shift+click** a hump to select the sound between nearby valleys. For a
labeling pass, toggle **Labels · U**, hover to preview the mint range and
click once. Aim near the crest. This follows the smoothed 2 ms peaks on
the recording clock, regardless of display gain. It does not infer the
type of sound. When there is no clear valley, drag to set both edges.

For a keyboard pass, try **P** at the playhead or **J** for the next hump
(**K** goes back). **,** and **.** move In earlier or later by 5 ms. Hold
**Shift** with either key to move Out. For example, **J → Space → B → Enter**
finds a sound, plays it and saves a breath label. Press **J** to continue
from that label. Moving the playhead resets the starting point.

**U** also shows a scrollable row of saved tags and notes for this recording.
Click any entry or cycle through saved labels with **Shift+J / Shift+K**
to listen and refine them. Save or cancel pending edits before switching.

With a range selected, **Space** auditions the audio at 1× and **R** adds
600 ms on both sides without moving the video playhead. To check the edges,
press **1** for the preceding 600 ms, **2** to hear both sides joined with
the selection skipped, or **3** for the following 600 ms. Compare **R** and
**2** to check what disappears. Skip tapers the join over 2 ms on each side.
At the start or end of a recording it plays whichever side exists.
All five previews leave the selection, tags and source untouched.

Toggle **B** breath,
**T** typing, **C** click, **S** speech, **L** laugh or **O** other.
Combine tags for simultaneous sounds. **Q** quiet and **X** unsure stand
alone. Press **/** or click the note field to describe a sound in your own
words. A note by itself is enough. **Esc** in the field returns to tag keys.
**Enter** saves. **Esc** outside the field cancels the selection. Hover a
saved mint strip near the bottom to read the note, or click to edit or delete.
Press **U** again to go back to click-to-seek.

Labels belong to the exact reviewed file and use its playback clock in
milliseconds. They stay local in `~/.local/state/slop-reel/audio-labels.sqlite3`.
The recording, Playground cuts and predicted breaths stay unchanged.

```sh
# See the active selection without taking a screenshot
./slop-reel --state | jq '.timeline.audio_selection'

# Read saved manual ranges and tags
sqlite3 -json ~/.local/state/slop-reel/audio-labels.sqlite3 \
  'SELECT source, start_ms, end_ms, labels, note FROM audio_labels ORDER BY source, start_ms'
```

## Mark moments for review

Add labeled ranges or individual points in seconds on the **finished edit**
clock. Repeat either flag. For example, mark the same sound in two passes
and the cut between them.

```sh
cd tools/slop_reel
.venv/bin/python review_highlights.py comparison.mp4 marked.mp4 \
  --mark 1.120 1.378 "A · original" --point 4.2 "Switch to B" \
  --mark 5.320 5.578 "B · repaired"
./slop-reel marked.mp4
```

In the review waveform, click a pink label or press **H** for the next
highlight and **Shift+H** for the previous one. Both wrap. Hover for the
full note and exact times. **R** hides or restores highlights. Jumping
restores them. Take boundaries still use `[` and `]`.

This writes a new MP4 with the supplied set of marks, copying the media,
chapters and take catalog. The labels travel with the file, even when
hidden. Give blind reviewers the unmarked original. For a render script,
pass `*review_highlights.metadata_args([Highlight(1.2, 1.4, "Pause")], duration)`
to FFmpeg before the output path. A point has equal start and end times.

## Trace review edits to camera takes

Open a chaptered MP4 in Slop Reel. The row above the waveform highlights the
active take. Hover anywhere on the waveform to see both clocks and the shot
title. Outside chat, press `[` or `]` to jump to the previous or next take
start. Press **Y** to copy the playhead reference, for example
`Take 028 @ 00:00.733 · Edit 01:55.033`.

Press **F** or click **Full take** to pause the edit and open the full take
at the corresponding source time. The green waveform region shows
the portion used by this cut. Click to seek, use Space for playback, Left or
Right for individual frames, **M** for zoom, and **Esc** to return to the
paused review. **⌘+ / ⌘−** change the popup speed in 0.5× steps and **⌘0**
resets it to 1×. The edit keeps its own speed.

Before making a first cut, read the private editing notes when available
at `SUFFICIENT_EDITS.md` (ask wes where it lives).
Record confirmed decisions, examples and rationale there. Keep course
details and review material out of this repository.

### Hand the edit back at the moment that needs review

Wes should be able to go through a whole editing session without knowing
where any file lives. The handoff is a decision and a place in the comp.
File layout can change without changing how we work together.

1. Wes describes the outcome he wants or pastes **Y** from Playground.
2. The agent locates the matching review and sources, preserves the prior
   version, applies the change and verifies the result.
3. The agent opens the new comp paused just before the change so Wes can
   press Space and hear it in context. For a longer pass, return to where
   he left off. Keep any live experiments intact.
4. Wes reviews, adjusts and hands the next decision back. Track versions
   and source times behind the scenes so the next pass stays unambiguous.

### Experiment with dialogue in Playground

Press **C** on a review with consecutive take chapters to open a temporary
sequence based on the movie. Playground opens maximized on the current desktop.
Extra vertical space goes to the waveform stack. From the usual **F** viewer, **Apply to
Playground (C)** brings the current selection into that sequence. The usual
viewer still saves review feedback as described below. Inside Playground,
edits, approvals and undo history stay in memory, including when using F.
Closing it discards the experiment. Copy before closing.

Each occurrence in the comp has its own row showing the entire source
waveform. The row shows the chapter title under the source range so you
can see what each segment contributes, even when several use the same take.
When a take appears more than once, all its rows share a colored stripe
on the left and a matching tint across the waveform at every zoom level.
Green edges still mark the selected range. Single-use takes stay neutral. Hover for the full title. The recording rating appears separately.
Click a waveform to place a source mark. Green is kept. Playback
skips everything else and follows the active row. Press **G** to compare the
rendered framing with the original desktop on the left and camera on the
right. Both views follow the edit audio. While paused outside green or
beyond rendered footage, Playground automatically shows both sources when
available. Playback resumes from the nearest selection boundary. Extending a
row uses its continuous delayed mic and keeps the rendered picture where
available. In framed playback only the extension uses the raw desktop.

| Key | Action in Playground |
| --- | --- |
| Space, [ / ] | Play or pause, previous or next row |
| ← / → | Move a frame along the focused source take |
| ⇧← / ⇧→ | Move one second |
| ⌥← / ⌥→ | Jump to the previous or next mic burst |
| I / O | Set the active selection's In or exclusive Out |
| A / D, J / L, K | Nudge In or Out and switch between frames and 5 ms |
| P / U | Play from two seconds before the incoming or outgoing join |
| S / B / X | Split at the cursor, duplicate after this row, remove this row |
| G | Switch between framed playback and side-by-side sources |
| Q | Toggle the recorded cursor off or restore the rendered picture for this row |
| F | Open Full Take for this piece. C applies. Esc cancels. |
| W | Hold this selection’s last frame in silence |
| ⇧W | Reverse hold using the next selection’s first frame in silence |
| T | Toggle aligned words across the visible takes and references |
| N / H / ⇧X | Show or hide production notes, other omitted takes, or trash independently |
| V | Toggle a temporary approval |
| Z / ⇧Z | Undo or redo. Making a new edit clears redo |
| R | Reset to the rendered sequence |
| ⇧⌥⌘C | Copy the current row, take and source playhead in seconds for a spot edit without splitting |
| Y | Copy all changes grouped by original cut, in playback order |
| Esc | Discard Playground and return to the paused review |

To hide the pointer for part of a demo, split the selection at its boundaries
and press **Q** on the middle row. Splits inherit the current setting. The
two halves can then change independently. **Y** marks each hidden range
with `[hide cursor]`. The original side-by-side sources already lack the
rendered pointer. Use framed playback to compare.

When rendering a private review with cursor overlays, also produce
`.slop-reel/nocursor/<same filename>.mp4` beside it. Reuse the same framing,
frame counts, audio packets and chapter timings, omitting the recorded
pointer overlay. Verify the timelines match before handing off the review.
Without this companion, **Q** leaves the selection unchanged and reports
the missing render.

During playback and navigation, the stack stays put until the active row
would leave the viewport. Zoomed waveforms still follow the playhead
horizontally. **T** uses WhisperX timings adjusted for the mic delay.
At fit zoom, gold labels give priority to the first words after pauses.
Repeated selections of a take share its source alignment.

For a pause inside a take, split with **S**, return to the outgoing row
with **[**, then press **W** or **⇧W**. Both add time after the focused
row. Enter milliseconds (500 by default). The next selection still plays
from its In point. Reverse hold follows that In point when you trim it.
When rendering a review, append ` [hold-next=1000ms]` to the chapter title
for a one-second reverse hold included at the end of that chapter. Playground
restores it separately from the source selection.
Click a hold to resize it, use the other shortcut to switch pictures,
or enter zero to remove it. **Y** includes the duration and marks reverse
holds explicitly. Preview stills
use the 30 fps edit clock and live in a temporary folder until close.

These arrows also work in Full Take. Playground lets you move beyond the
green selection without switching rows. Use **F** to see the original there.
Burst jumps aim 60 ms before sustained sound after a gap of at least 250 ms.
This is a waveform estimate, so a breath or other noise can also be a stop.
The main review keeps its quarter-screen Option jumps. Take navigation logs
source times to `.review.jsonl`. Playground changes stay temporary.

Recorder labels such as Love and Maybe appear on the selections. Unused
recordings start hidden. Reveal them to see where they fell in recording
order. They have no green selection and stay out of playback, undo and **Y**.
Click Listen or a point on the waveform to audition a recording, then press
**Esc** to return to the same selection. Offline rows need the original
take folders for playback.

To remove a phrase, click its start, press **S**, click its end on the
second row, then press **I**. **P** auditions the join. **Y** copies both
kept ranges and any other changes. The original edit time identifies which
occurrence to replace even if earlier cuts changed the running time.

### Audition and approve a cut

In **Full take**, the green region follows your draft. The review movie and
original recordings stay untouched. The main timeline still plays the rendered edit.

| Key | Action |
| --- | --- |
| I / O | Pause and set In / Out at the playhead |
| K | Toggle the step between one output frame and 5 ms |
| A / D | Move In one step earlier / later |
| J / L | Move Out one step earlier / later |
| P | Play the draft from In to Out |
| U | Play the last two seconds up to Out |
| R | Restore the original boundaries and clear approval |
| V | Toggle Good Job on the current cut in either view |
| N | Jump to the next pending cut on the main timeline, wrapping to the first |
| Y | Copy this cut’s adjustments and approval in either view |

Full Take starts in frame mode. The step button displays the current mode.
At 30 fps, 30 nudges move exactly one second. Fine mode stores millisecond
positions for audition and handoff. A frame-based render still needs to
quantize picture cuts. Out is exclusive. When setting an entirely new range,
move the farther boundary first to avoid crossing the other one.

Good Job means the current cut is sufficient to watch and follow. It counts
toward the review total even when you accept the original boundaries unchanged.
Hover over the count for the checklist. A pending cut has no current approval
and carries no judgment about quality. Changing a boundary clears approval. The timeline marks drafts in amber and
approved cuts in green. Without feedback, **Y** copies the playhead reference
as before. In Full take that includes edit time only inside the original cut.

Slop Reel saves each change beside the video in `<video>.review.json`.
Each entry identifies the take, its position in the edit and the original
source range. `in_ms` and `out_ms` are absolute camera times in milliseconds.
Share the file for a batch review, or paste one cut with **Y**.

Opening a chaptered take review starts a session in the adjacent
`<video>.review.jsonl`. Version 2 events include a session ID, UTC timestamp,
elapsed milliseconds, view and playhead context. Timeline positions use edit
time. Full Take positions use camera time. Navigation records the starting
position and requested target or direction. Timeline activity can have a null
`current` because the rendered movie plays independently of the draft.

The log includes opening and closing views, chapter transitions, playback,
frame steps, seeks, zoom, display toggles, inspection, copy actions, trim
changes, resets, approvals and withdrawals. It excludes chat text, raw keys,
clipboard contents and activity outside the review. Elapsed time includes
idle time. A preview request and an observed player stop at the end are
separate events. Neither establishes that the reviewer listened.

The proposal is the original
chapter range on the source clock. Compare it with the approved range to identify
cuts accepted as proposed. Check earlier events to distinguish an untouched cut
from one restored after experimentation. Preview requests record the requested
range and speed without claiming playback finished. Earlier reviews still count
toward progress, but history starts with new events. Keep both files with the
matching render and use a new filename for each revision.

For `M1-01-takes.mp4`, Slop Reel looks in the sibling `M1-01/take-028/`
for take 28. A review inside the project can also sit beside the take folders.
The popup shows the raw screen (`nocursor.mov`, without the cursor) on the
left and the full camera frame (`camera.mov`) on the right. Both follow the
camera frame clock during playback, seeking and stepping. Audio comes from
the left mic channel of the screen recording. With only a camera file, the
popup shows the camera alone. Playback and the waveform use the M1 setup's
fixed +90 ms mic delay. The chapter timestamps always refer to the camera.
No additional movies are created.

To add these chapters to a review, save the cut list as `cuts.json`. Each
`start` is a time in the edit and `source` is the corresponding time in that
take's camera file. Both use seconds. List cuts in playback order, including
another entry each time a take resumes at a different offset.

```json
[
  {"start": 0, "take": 2, "source": 1.167, "title": "A hair in the asparagus"},
  {"start": 11.3, "take": 4, "source": 1.033, "title": "Back to the kitchen"}
]
```

```sh
tools/slop_reel/.venv/bin/python tools/slop_reel/take_chapters.py review.mp4 cuts.json review-takes.mp4
```

FFmpeg copies audio and video into a new file, replacing the chapter table
in that copy. Each chapter title stores the take and camera in-point, e.g.
`Take 002 @ 00:01.167 · A hair in the asparagus`. Slop Reel needs only the MP4
for playback. Source times assume straight cuts at normal speed and use
millisecond precision. Keep this metadata in review copies if take numbers
and shot descriptions are private.

### Include recording labels in a private review

Playground reads the embedded `slop_reel_takes` MP4 tag first and falls back
to the project’s `session.json` for existing reviews. Pass `--session session.json`
to the chapter command above to embed a snapshot. For a review that already
has chapters, keep them and create a separate copy with this command.

```sh
tools/slop_reel/.venv/bin/python tools/slop_reel/take_catalog.py review-takes.mp4 session.json private-review.mp4
```

The tag contains take numbers, recorder labels and durations. Anyone with
the file can read it. Original recordings, including spoken notes, stay local.

## Inspect the current view on demand

A local agent can read the last active Slop Reel review while you talk about
an edit. Each request samples the current playhead once. Playback and focus
stay where you left them. With several running processes, add `--pid PID`.

```sh
# Get the playhead, take, camera time and visible timeline as JSON
slop-reel --state

# Include the player and waveform, or the visible frame comparison
slop-reel --snapshot /tmp/review.png

# Include controls, diagnostics, visible chat and drafts
slop-reel --full-ui /tmp/review-ui.png
```

Both image commands also print the JSON and create a private PNG at a new
path. No screen recording permission is needed. The app draws its own widgets
and never samples another window on the desktop. The full UI option includes
the active take or frame popup over its parent review.

From Python in `tools/slop_reel`, use the standard-library client to keep the
image in memory.

```python
from view_client import request_view

state, png = request_view(snapshot=True)  # or full_ui=True
print(state.get("reference"), state["position"])
```

All positions are seconds. In the full-take popup, `position` follows the
camera, `paused_review_time` stays at the original edit playhead, and
`edit_time` is null outside this cut. A frame comparison includes the center
frame, displayed frame indices and times, and the diff setting. State and
pixels are sampled in quick succession. Pause to discuss a specific frame.

Each instance listens on a user-only Unix socket at
`~/.local/state/slop-reel/view-<pid>.sock`. Any program running as your user
can request a view. Send one line containing `state`, `snapshot` or `full-ui`.
Read one UTF-8 JSON line, then exactly `png_bytes` bytes. Errors have an
`error` field. Slop Reel keeps no snapshot history and offers no streaming
or playback commands on this socket.

## Restart after code changes

Press **⇧⌘R**, choose **File → Restart App**, or **Restart App** in Hammerspoon’s action picker
while Slop Reel is focused. This action targets Slop Reel specifically. The old
process stays open until the replacement has initialized its restored videos.
Playlists, current video indices, playheads, paused/playing state, window geometry,
pane widths, and unsent chat drafts are restored. Chat conversations start fresh;
existing trace files are retained. Other transient overlays are reset.

Restart state, readiness files, and logs live under `~/.local/state/slop-reel/`.
A failed child process leaves the original reviews open and reports `restart.log`.
The installed alias bundle is preferred; source launches use the current Python
and `app.py` if no bundle exists. Reopen once to enable restart in an older running
version; subsequent edits can use Restart App. Hammerspoon must reload its updated
configuration before the picker can offer the Slop Reel action.

Closed the wrong review? Press **⇧⌘T** or **Reopen Last** beside **Close Others**
on 1XL. Repeat to walk backwards through the last five distinct closed reviews
across Slop Reel instances. **File → Open Recent** lets you pick one directly,
including after relaunch. Missing files are skipped. Playback comes back paused
at the saved position, with the playlist and active Playground take where available.
Temporary Playground edits are still discarded. Switching playlist entries and
restarting the app don't count as closes.

To clear older reviews, focus the Slop Reel instance to keep and press **Close Others**
on the top right of 1XL (**⌃⌥⇧⌘/**). Alternatively, press **⌥⌘/** and
choose **Close Other Instances of Slop Reel**. All windows in that instance stay
open. Other copies quit even with Playground open, discarding temporary edits there.
Within Playground, **⌘W** or **Esc** discards the temporary edit and returns to
the review.

## Controls

- The shortcut reference supports **hold-to-filter**: hold Shift, Option, Command,
  or letter keys to show shortcuts containing **all** held keys. For example,
  Shift+C shows both timecode-copy actions; adding Option leaves only raw seconds.
  Release keys to widen the list, or release all to show everything. Losing focus
  clears the filter. Escape closes the reference; other keys filter rather than
  executing actions.
- **?** outside the chat editor (or the **?** button): show keyboard shortcuts; Escape closes the reference.
- **⇧⌘C** or **File → Copy Timecode** copies the current playhead as `01:35.533`
  (`hh:mm:ss.mmm` once an hour is reached). **⇧⌥⌘C** or **File → Copy Timecode in
  Seconds** copies `95.533s`. Both work anywhere in the review window; no timeline
  focus is required. Precision is milliseconds, not SMPTE frame-number notation.
- **Home** or **gg** (two presses within 0.8 seconds): pause and jump to the start
  of the full timeline. **End** or **G** (Shift+G): pause and jump to its last
  source frame, regardless of timeline zoom. These keys leave chat editing alone;
  changing focus or pressing another key cancels a pending `g`.
- Play/Pause button or Space outside the chat editor. Playback includes sound.
- **Shift+Left/Right** pauses and jumps back/forward one second, landing on the
  nearest source frame (30 frames in 30 fps video). Actual timestamps handle
  fractional and variable frame rates; jumps clamp to video boundaries. Chat
  text selection retains its normal Shift+Arrow behavior. Click the video or waveform to
  return keyboard control to playback.
- Previous/next frame buttons or Left/Right outside the editor. Stepping pauses.
- Click the waveform to seek. The waveform's display gain scales the largest
  visible peak to about 80% of the plot height, with a gain limit for quiet
  passages. The display groups native-rate audio samples into 2 ms peaks. The
  current time travels with the amber playhead; total duration appears beside the
  stable `Video N of M` counter so playback never shifts the control buttons.
  Playback volume is independent. Silent clips still have a seekable timeline.
- **Log scale** or **L** switches the waveform from linear amplitude to a 60 dB
  display range below the display's reference peak. Use it to see quiet sounds
  such as breath and the tails of words. Press again to return to linear.
- **W** cycles the waveform or Levels panel through compact, one third and
  half the review window. It keeps your time range and playhead in place.
  The selected height follows the playlist and survives an app restart.
- **Levels · A** swaps the waveform for fixed-scale mono loudness (0 to −42
  LUFS). It follows the playlist and keeps the same playhead, zoom and time
  axis. Press **Shift+A** to jump to the next flagged passage, wrapping at
  the end. Press **A** again for the waveform. Audio is unchanged.
  - The blue fill shows 400 ms loudness. The cyan line shows 3 s loudness.
    Both windows are centered at the indicated time. A dash means there
    is no full window or audible reading. Hover for exact values.
  - Clip is integrated loudness. The dashed gold line averages the power
    of 400 ms readings above −40 LUFS, an estimate of active narration
    that also includes loud non-speech sounds. Stereo uses (L + R) / 2.
  - The green band covers the middle 90% of active 3 s readings from 17
    approved exports (−25.3 to −19.8 LUFS). Orange and violet flag passages
    staying more than 2 LU above or below it for at least one second.
    Each 3 s window needs at least 18 of its 27 overlapping 400 ms readings
    above −40 LUFS. These are listening cues, not delivery requirements.
- **M** cycles between Fit, 80 px/s, and 400 px/s.
  Both zoomed scales stay fixed across clips and window sizes. Zoom centers around
  the playhead, and the view follows when playback leaves the visible range.
- **⌘+ / ⌘−** (Ctrl on other platforms) raises or lowers playback speed in 0.5×
  steps. **⌘0** resets it to 1×.
- Open several videos together to make a primitive playlist. Use **⌘← / ⌘→** or
  the Video buttons to move to the previous or next video.
- The action picker's **Open as Slop Reel Playlist** preserves one selected batch
  as one playlist window, even when Slop Reel is already running. A later action
  creates another playlist window in the same process; normal macOS Open behavior
  remains one review window per delivered video.
- **⌥← / ⌥→** (Alt on other platforms) seeks by a quarter of the visible timeline.
  Use plain **← / →** for frame-by-frame adjustments.
- **T** or **Words** toggles WhisperX timings on the waveform. Red markers bracket
  aligned words, and the current word highlights during playback. Hover a word to
  see its exact interval and alignment score. On a cache miss, Slop Reel uses
  `~/.local/bin/whisperx-gpu` if installed. It sends normalized audio only
  over SSH to the private build21 worker. If absent or unavailable, Slop
  Reel runs English WhisperX locally via `uvx`. Set
  `SLOP_REEL_WHISPERX_LOCAL=1` to keep audio on this Mac. Set
  `SLOP_REEL_WHISPERX_MODEL=large-v3` to try the larger model instead of
  `small.en`. Each model has a separate cache shared by both backends. Zoom in to read individual labels.
- **B** or **Breaths** marks predicted breaths in purple. Hover for their times
  and peak model scores. It works with word timings and either waveform scale.
  The first use downloads a pinned [Respiro-en ONNX export](https://huggingface.co/pbTechLab/respiro-en-onnx)
  and sets up its separate Python environment via `uv`. Inference runs locally
  and results are cached per clip. The overlay includes runs of five or more
  consecutive 10 ms predictions above the upstream score threshold of 0.064
  so short candidates are visible for listening and review.
- Frame zoom button or Z outside the editor pauses and opens the seven-frame
  inspection popup: three before, current, three after. Click a thumbnail to seek
  there. Missing boundary frames are marked; closing the popup leaves playback paused.
- Chat: Send or Ctrl+Return. Normal text sends no media.
- `/frame [question]`: current source frame; default question describes it.
- `/frames [question]`: seven consecutive neighboring source frames; default asks
  for a description and visible discontinuities. At boundaries send available frames.
- Cancel request aborts the asynchronous inference call; no automatic retries.
- F9 quits. Closing stops playback and owned media subprocesses and cancels inference.

## Diagnostics

The panel above chat scans each video for frames that are at least 98% black and
for audio silence longer than two seconds. Long silence is concerning only when
the existing adjacent-frame scan also finds fewer than two material-change frames
per second during that interval; ordinary silent action remains unflagged. Silence
uses FFmpeg's deterministic `silencedetect` filter at −50 dB.

Opening and closing silence are checked separately for publishing padding. Each
edge must contain 0.5–1.2 seconds of silence; 0.5–1.0 seconds is the preferred
target and the extra 0.2 seconds is accepted wiggle room. Missing, shorter, and
longer caps produce their own warning in addition to any long-silence warning.

Each warning includes its absolute, zero-based source frame number, appears as an
amber point or interval on the waveform, and is clickable to pause and seek to its
start. Results are cached under the user cache directory using the source path,
size, modification time, and detector settings, so an unchanged video is not
scanned again. There is currently no automatic cache eviction.

## AI take review and shared media metadata

Slop Reel transcribes each opened take with the existing local WhisperX cache and
asks the configured model for a conservative judgment about explicit instructions
to scrap, nuke, delete, discard, or not use the entire take. Ordinary mistakes,
restarts, and complaints are not sufficient. A suspected rejected take gets a
prominent red **SCRAP TAKE** banner with confidence, reason, and transcript evidence.

The source video is never modified. The assessment is stored separately under
`$XDG_CACHE_HOME/g0t4/media-metadata/` (or `~/.cache/g0t4/media-metadata/`), keyed by
resolved path, size, and modification time. Pip Rot reads the same versioned JSON
record and displays scrap-take filenames in bold red with details in the tooltip.
Changing the video invalidates the association; there is no automatic eviction.

The submitted playhead is frozen for extraction; playback may continue during chat.
Previews show the attached frame indices and source presentation timestamps.
Chat uses wes_package's shared Markdown source theme: purple headings, amber
emphasis, teal inline code, blue links, and language-colored fenced code. Markdown
markers remain visible and copyable, with no bold/italic font changes. The chat
and input share its dark palette; edits to wes_package colors are picked up on
restart. The application panels, menus, frame dialogs, and buttons use the same
background, with blue-tinted button fills and distinct hover/pressed/focus/disabled
states. Native macOS title bars match the background while retaining the traffic
lights, resizing, and standard window behavior. This uses public AppKit
[title-bar transparency](https://developer.apple.com/documentation/appkit/nswindow/titlebarappearstransparent)
and window background color, without replacing the title bar or expanding content
under it. Click the trace filename to copy its full absolute path; hover to see it.

Model answers use Markdown. Chat retains earlier messages and image attachments
throughout this window's lifetime; a new window starts a fresh conversation.

## Models

Chat defaults to `http://build21.lan:8016/v1`, serving Muse Glimmer 1.5 30B Q8_0
with vision on llama-server. Chat discovers the model ID from `/v1/models`.
Automatic take review keeps its separate Gemma default on port 8011.
Overrides: `SLOP_REEL_BASE_URL`, `SLOP_REEL_MODEL`, `SLOP_REEL_API_KEY`.
To compare frame answers with Gemma for one launch, run from the repository root.

```sh
SLOP_REEL_BASE_URL=http://build21.lan:8011/v1 ./tools/slop_reel/slop-reel '/path/to/video.mp4'
```

Attached images are individual JPEGs capped at 640 pixels on the longest edge.
Frame inspection uses 1280-pixel previews and an approximately 42-frame JPEG cache.
FFprobe builds the frame timestamp index in the background; FFmpeg seeks accurately
and decodes neighboring frames. Indices are zero-based and timestamps are source
presentation times, including nonzero starts. Nominal FPS is not used for indexing.
Long videos can take time to index; playback does not wait for indexing.
Source files must remain unchanged while open.

This POC sends images only. Audio is played and shown as a waveform, **not sent to
the model**. `/frames` is consecutive-image inspection, not an encoded video upload.
It cannot establish synchronized audiovisual understanding. No agent playback or
shell-execution tools are provided yet. See [NOTES.md](NOTES.md) for the roadmap.

## Traces

Real traces: `~/.local/state/nvim/ask-openai/slop_reel/*.jsonl`.
Validation artifacts: sibling `slop_reel_validation/`, never mixed with real traces.
One file per window, version 1, append-only, with collision-safe local-time names,
turn IDs, system/user/assistant messages, response metadata, errors and cancellations.
Image content is stored inline, exactly as submitted to the provider; local message
metadata includes source path, captured playhead and frame positions. Metadata stays
out of model requests. Prior-turn reasoning is removed only from outbound views.
See [the shared format reference](../clanker_mode/SCHEMA.md); `session.trace_type`
is `slop_reel` here. No automatic trace pruning, context compaction, or disk resume.
A cancelled turn retains its submitted user message; subsequent questions can follow it.

## Validation

```sh
uv sync --project tools/slop_reel
./tools/slop_reel/.venv/bin/python tools/slop_reel/fixtures.py
./tools/slop_reel/.venv/bin/pytest -q tools/slop_reel/reel_test.py
./tools/slop_reel/.venv/bin/python tools/slop_reel/smoke_test.py '/path/to/video.mp4' --live
./tools/slop_reel/.venv/bin/ruff check tools/slop_reel tools/wes_package
```

Set `dropbox_sync_dir` to your Sync directory to generate fixtures in the
[project asset root](NOTES.md#test-media-policy), or pass an output directory to
`fixtures.py`. Tests use temporary fixture copies. Fixtures cover numbered frames, single/multiple black frames, nonuniform
frame intervals, silent video, and audio tones. Native smoke tests require a desktop
OpenGL context; they check rendering, playback, both step directions, seek, seven-frame
zoom, and optionally live image chat plus follow-up. Screenshots and traces persist
under `slop_reel_validation/` for review. Human listening remains part of the audio
playback acceptance check; automated position checks alone do not prove audibility.

## Reviewing material changes

After the frame index loads, a background pass decodes **every frame** once and
caches the detected change positions for this window. Playback/chat remain usable;
the status line shows scan progress. Closing kills the scan subprocess too.

- **Up**: next material change; **Down**: previous material change. Both pause and
  seek to the changed source frame. Existing Left/Right still step every frame.
- **Change sequence** or **Shift+Z**: show nearby material changes, skipping the
  static gaps. Earlier/Later buttons page through up to seven changes at a time.
  Up/Down also work inside the sequence popup; clicking a thumbnail seeks there.
- Frame zoom and change sequence both have **Diff against previous source frame**.
  Unchanged pixels are dimmed and changed pixels use the warm palette accent.
  A change's comparison is always its immediately preceding source frame, even
  when the sequence skips hundreds of unchanged frames. Labels identify that
  reference and show changed-area/local-tile percentages.
- Player keys leave the chat editor's typing and cursor navigation alone.

MVP definition: fit frames into a 640×360 canvas, apply a small spatial blur, then
mark pixels whose maximum RGB-channel difference is at least 24/255. A transition
counts when at least 0.3% of the canvas changes, **or** 25% of any 32×32 tile changes.
The local check helps retain small concentrated changes. These are fixed initial
heuristics in `changes.py`, not model judgments or scene-cut detection. Motion can
produce many consecutive changes; subtle/very small changes can still fall below
the threshold. This is a review aid, not a guarantee that sensitive content is absent.

There is no temporal subsampling, smoothing, or minimum duration: a one-frame flash
can produce both an entry and an exit. No previous-frame comparison exists for the
first source frame. Indexes live in memory and are rebuilt on a fresh launch.

`fixtures.py` also creates `slide-changes.mp4` and its ground-truth JSON in the test
media directory: static slides plus a single black frame at index 115. This is a
useful demo of skipping unchanged spans, browsing event pages, and inspecting diffs.

Native change-review acceptance check (uses the generated slide fixture):

```sh
./tools/slop_reel/.venv/bin/python tools/slop_reel/change_smoke_test.py 'slide-changes.mp4'
```

It checks keyboard jumps in both directions (including rapid repeats), sequence
paging, source-adjacent diff references, and isolation from chat-editor keys.
Model-judged candidate filtering, extra sensitivity levels, and desktop-wrapper acceptance
are tracked in [TODO.md](TODO.md). Desktop file-open/lifecycle checks run without
OpenGL using `pytest -q tools/slop_reel/macos_app_test.py`; they cover queued and
running Finder events, duplicate opens, picker/drop paths, menus, and multi-window
quit cleanup. They do not substitute for Finder/Dock acceptance on a live desktop.


## Talking to the agent

Hold **F6** (with this review window focused) or the **Hold to talk** button,
then release. Whisper's final transcript is inserted at your captured text-box
cursor/selection; review it and send separately. Existing text is preserved outside
the selection. Live hypotheses appear in the status line, without repeatedly
rewriting your draft. Losing window focus releases dictation too.

This uses the **resident voiced daemon** in the adjacent `ask-openai.nvim` repo;
no second Whisper model is loaded in Slop Reel. Start it with:

```sh
cd ../ask-openai.nvim
.venv/bin/python -m tools.voiced
```

Restart an older running daemon after updating it. Slop Reel requires the private
protocol handshake and deliberately refuses to record through older broadcast-only
versions. Its private session's live/final transcripts go only to its connection,
not Clankerd or Neovim. Global hardware PTT/VAD do not interrupt an owned session.
If another utterance is already active, dictation reports that the microphone is
busy. The daemon remains running after Slop Reel closes; an owned recording is
released on close/disconnect. Whisper errors release microphone ownership too.

Socket default: `$XDG_STATE_HOME/ask-openai/voiced.sock`, falling back to
`~/.local/state/ask-openai/voiced.sock`. Override with `SLOP_REEL_VOICED_SOCKET`.
Other clients can adopt the same protocol documented in voiced's README. Ownership
is explicit per connection; foreground-app detection is not required.

## Agent-controlled video inspection

Ask naturally, e.g. **"Are there any black frames in this video?"** No slash command
or manual attachment is required. The agent has a read-only `inspect_video` tool:

- `info`: source frame count, timestamp bounds, and the playhead captured at Send.
- `current`: that playhead's source frame.
- `frames`: inclusive source frame index range; defaults to three neighbors either side.
- `time`: inclusive source timestamp range; defaults to +/-0.5 seconds around the playhead.
- `changes`: material-change candidates throughout the video, plus source frame zero;
  optional start/end source timestamps restrict the search to a nearby period.

Images are delivered in pages of at most eight, with `total_candidates`,
`returned_indices`, and `next_offset`. The agent can keep paging or request exact
neighbors. Results include source timestamps plus measured mean luma and the pixel
fraction below luma 12, useful for black-frame checks. Dark frames can be intentional.
Changed-frame candidates are heuristic coverage, not an exhaustive guarantee about
all frames. The system prompt requires honest coverage reporting and confirmation
of anomalies. The model still makes mistakes: the first live test missed a visible
blackout until measured brightness was added to tool results.

Tool calls and images are saved in the same append-only JSONL conversation as
ordinary chat. Tool-selected images and text share a tool reply linked by
`message.tool_call_id`, including on DeepSeek Vision. Tool status appears in the chat.
There is a 25-inference-step limit per request. Cancel stops both inference and
agent-owned media subprocesses without stopping playback or the UI's change scan.
The agent uses its own worker-owned decoder and lazily cached change scan to avoid
sharing mutable decoding state with the frame zoom worker. No source audio or
playback-control capability is exposed. `/frame` and `/frames` remain available.

Validation: `agent_test.py` checks actual decoded black-frame identity, pagination,
bounds, automatic tool observations, and trace replay. `voice_test.py` exercises Qt
socket framing, final-only insertion, release-before-connect, and refusal of an old
daemon. The voiced tests verify isolation from other subscribers, busy handling,
disconnect cleanup, recognition failures, and legacy global PTT behavior. Live model
validation traces stay under `slop_reel_validation/agent-tools/`.

## Stream Deck profiles

The layouts and key faces live in `deck.py`. Run these from `tools/slop_reel`.

```sh
# Print the layouts without changing the decks
.venv/bin/python deck.py

# Back up blank targets, quit and reopen Stream Deck, and fill missing or empty profiles
.venv/bin/python deck.py --install

# Inspect saved dial bindings by device
.venv/bin/python -m wes.streamdeck show 'Slop Reel' --device 4+ --controller Encoder
```

The installer uses the macOS device names 1XL (inspection), 2XL (navigation),
3XL (cuts and approvals) and 4+ (review and dials). It skips populated profiles.
Close the Stream Deck editor window and bring the installed Slop Reel app to
the foreground. Keep focus outside chat when sending shortcuts.

| Dial | Turn left / right | Press |
| --- | --- | --- |
| In | A / D step In | P plays the cut |
| Out | J / L step Out | U plays the final two seconds |
| Frame | Left / Right step one frame | Space plays or pauses |
| Zoom | − / = zoom the waveform out or in | 0 fits the waveform |

Use **F** for Full Take before trimming. Press **I / O** to set marks and **K** to change both trim dials between frame and fine steps. **Esc** returns to the edit.
The first two dials send ordinary keys. On the main timeline L toggles
logarithmic amplitude. The 1XL Log key sends Shift+L so pressing it inside
Full Take cannot move Out. Frame and Zoom work in both views.

## Compare breaths with an approved recording

```sh
# List predictions more than 3 dB above the approved clip's loudest relative breath
./breath_levels.py --reference approved.mp4 --margin 3 edits/*.mp4
# Save measurements including the quieter predictions
./breath_levels.py --json edits/*.mp4 > breaths.json
```

The report uses the same timeline and cached detections as **B**. It compares
the loudest 100 ms RMS inside a predicted breath to the median active 100 ms
window within about four seconds on either side. It excludes predictions
and a 50 ms guard, then takes windows within 18 dB of the local 95th percentile.
The reference is a review aid. Laughter, a reaction, or speech can score highly.
Predictions under 100 ms, digital silence and cases without enough adjacent
active audio are left unranked. The tool never changes the mix.

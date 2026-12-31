# Slop Recorder

Capture the main Mac display at up to 4K and 30 fps, with default microphone audio and an editable pointer. This is a standalone extraction of the Swift recorder from `poc-cursor-hide` (recording source at `3556056`). Add a Cam Link 4K as a separate camera movie with the same time origin.

Use macOS 15 or later and the Swift command line tools. The launcher builds locally on first use and when the Swift files change. The background click check uses uv, FFmpeg and ffprobe. The offline helpers use Python 3 and FFmpeg.

## Start or resume one video

Use one directory per video. Run the same command again after **Ctrl+C**.

```sh
./slop-recorder --camera --preview-main "$HOME/Movies/incident-mgmt-m1/M1-02"
```

The terminal shows the next take before recording. After `take-010`, the next
take is `take-011`. The highest number in either `session.json` or the
`take-*` names wins, including production notes, renamed takes and unfinished
folders. Existing files stay in place. Opening and closing the recorder
without starting a take leaves the manifest untouched.

Use the folder containing `session.json` for an existing recording. For older
clips grouped into several sessions, choose the specific session to extend.
Only one recorder can hold the folder at once. Invalid manifests stop startup.
If the manifest is missing, numbered folders still reserve their numbers,
but their missing metadata cannot be reconstructed.

Session time continues from the last saved stop and excludes the time the
recorder was closed. Each take also keeps its wall-clock start in `startedAt`.

## Capture Retina detail

```sh
./slop-recorder --camera "$HOME/Movies/module/A/session-01"
```

The screen movie uses backing pixels up to 3840×2160 (or 2160×3840 in portrait),
preserving the display aspect ratio. A 1920×1080 desktop at 2× produces
3840×2160 H.264, enough for a 2× crop into a 1080p edit. A 1× display stays
at its own resolution. The separate camera movie stays at 1080p30.
Use `--logical` to return to one pixel per point on the XDR.

Cursor images, hotspots, pointer samples and clicks are in screen movie
pixels relative to the upper left, including on 2× screens. The existing
compositor reads both old and new takes without another scale factor.
`frames.json` includes display bounds in points and movie dimensions in
pixels under `screen`, plus the measured video rate in `screenVideoMbps`.

## Check the whole setup before a session

```sh
cd ~/repos/github/g0t4/dotfiles/tools/slop-recorder
./slop-recorder --test-all
```

The 12-second test captures the barcode window, Cam Link video, HDMI audio and the default MixPre mic. Your desktop stays out of the test. Temporary recordings are removed when the test finishes or you cancel with **Ctrl+C**. The checker reads the barcode back from the saved screen movie, checks screen and camera frame timing and scans the saved mic track for digital silence. Use the clapper test below to measure physical A/V sync.

For a cable check, choose 4–600 seconds. Move one thing at a time and watch for the panel to turn orange.

```sh
./slop-recorder --test-all 60
```

The panel refreshes about ten times a second. It keeps the time and source of the last warning. The terminal lists each change. Camera issues include gaps, dropped callbacks and rejected frames, so one incident can count more than once. The MixPre counter includes rejected buffers and runs of at least 100 ms of exact zeros on all channels. A gate or mute can trip it too. The HDMI counter tracks rejected buffers. Let the test finish for the saved-file checks.

### Test 4K detail and throughput

```sh
./slop-recorder --test --detail
./slop-recorder --test-all 60 --detail
```

On a 3840×2160 backing surface, `--detail` puts a full-size synthetic
window behind your apps. It scrolls text at 30 updates per second and draws
one-pixel horizontal and vertical stripes. Only that window is included in
the display capture. The first command tests the screen alone. The second
adds the Cam Link, HDMI and MixPre. Both decode the saved screen movie,
check alternating pixel brightness in frame 30 and verify the barcode.
The reported MB/s is combined movie file size divided by recorded time.
It varies with content and does not measure the disk's maximum speed.

### Remember a known good setup

After an intentional change, run

```sh
./slop-recorder --test-all --save-setup
```

A passing full test saves USB routes, audio rates and display modes in `~/Library/Application Support/Slop Recorder/setup.json`. The recorder compares them at startup and prints the old and new routes if a device moved. It leaves device settings alone.

Setup warnings allow a normal recording session to start but cause tests to exit nonzero. The full test requires one Cam Link 4K and one MixPre-6 II on separate USB controllers, the MixPre as default input, readable sample rates and macOS Screenshot closed. An open Screenshot app is a warning sign even if it's idle. Only `--save-setup` accepts changes from the saved setup, and the setup must stay stable through the test.

## Check video alone

```sh
cd ~/repos/github/g0t4/dotfiles/tools/slop-recorder
./slop-recorder --test
```

A small floating window shows 60 markers over four seconds. ScreenCaptureKit captures only that window, scaled to the normal output dimensions. The test uses the recorder's H.264 MOV writer, checks saved timestamps and decodes the movie to read the bars. Each marker lasts two nominal output frames so display refresh and recording can run out of phase. The marker sequence must be complete and ordered. The test discards its temporary recording, prints PASS or FAIL and returns zero only on success.

This catches missing output frames and freezes that skip markers. A single repeated image can escape detection within a marker. With no camera option the test excludes the microphone, pointer, camera and desktop contents. A short pass does not guarantee a longer take or reproduce the load of two 4K encodes.

## Record with Stream Deck

Create **System → Hotkey** buttons. Drag the PNGs from
[stream-deck](stream-deck/) onto their icons. Launch a session once.

```sh
./slop-recorder --camera "$HOME/Movies/incident-mgmt-m1/M1-02"
```

| Icon | Hotkey | Action |
| --- | --- | --- |
| ![Record or pause](stream-deck/record-pause.png) | **⌥P** | Start a new take or stop without a label |
| ![Retake](stream-deck/retake.png) | **⌃⌥⇧⌘R** | Flag a correction and keep recording |
| ![Love](stream-deck/love.png) | **⌃⌥⇧⌘L** | Stop and mark `love` |
| ![Maybe](stream-deck/maybe.png) | **⌃⌥⇧⌘M** | Stop and mark `maybe` |
| ![Trash](stream-deck/trash.png) | **⌃⌥⇧⌘T** | Stop and mark `trash`, keep the files and skip Declick |
| ![Production note](stream-deck/production.png) | **⌃⌥⇧⌘N** | Stop and keep a video note for the editor. Skip Declick. |

Press **⌃⌥⇧⌘R** when you stumble, then repeat the line. Each press adds a
review point. Holding the key adds just one. Idle presses do nothing.
Stopping the take saves its offsets from movie start in `session.json`,
for example `"retakeSeconds": [4.52, 18.31]`. Flags leave the label, media
and Declick policy alone. Check the surrounding speech before choosing a cut.

The four label shortcuts use Control, Option, Shift and Command together.
They do nothing while idle. After stopping, wait for the capture result,
then press **⌥P** again. Declick can run while you record the next take.

A pause closes the file. Each restart creates a separate numbered take.
Only an explicit label adds a `label` field to that take in `session.json`.
When editing, group preceding unlabeled pieces with the next labeled
course take. Skip production notes when grouping. The recorder leaves earlier entries untouched. Capture health (`ok`)
is independent of your label. **Ctrl+C** ends the session and leaves any
active take unlabeled.

### Leave a video note for the editor

Press **⌥P**, describe the edit or show what comes next, then press
**⌃⌥⇧⌘N**. Use **N** for note. The next **⌥P** starts an ordinary take.
The files sort together in recording order, for example `take-001`,
`take-002-production`, `take-003`. Play `nocursor.mov` for screen and mic.
Camera mode also saves `camera.mov` with the usual separate camera feed.

Production notes keep their capture checks. In `session.json` they have
`"label": "production"` and `"excludeFromEdit": true`. Skip those entries when
assembling the course. A `take-*` glob alone will include them.

## Talk while recording or between takes

```sh
./slop-recorder --talk --camera "$HOME/Movies/module/A/session-01"
```

These optional shortcuts use the default mic for up to 45 seconds per press.
Use headphones. Your voice still goes into any running take, including the
question or note. Neither shortcut stops, rates or cuts the take.

- **Hold ⌃⌥⇧⌘J** and say “Keep the analogy, replace the last sentence.”
  Release to save a silent editor note. A USB pedal should hold the chord
  down until released. A tap-only macro will end the note immediately.
- **Tap ⌃⌥⇧⌘A**, ask “Where did I introduce the incident commander?” and
  **tap again** to send. Tap while thinking or speaking to interrupt.
  Start with “Note to self” to save a note instead of getting an answer.

Check the terminal for transcription and save status. Each saved note appends
the Whisper transcript to `spoken-notes.jsonl` in the session folder.
The anchor records the take index and seconds at key-down during a take,
or the previous take index between takes (absent before the first take).
Read this alongside `session.json` when editing. Notes don't change labels.
Temporary question and note audio is removed after processing.

Use the local Whisper setup below. Finished narration takes are indexed in
memory newest first on each launch, skipping trash and production notes.
“Where did I…” and “When did we…” read a keyword match and timestamp.
Other questions use Apple's on-device model (macOS 26, Apple Intelligence,
build with the macOS 26 SDK), selected excerpts and the previous exchange.
Answers can be wrong. There's no access to the current unfinished take,
screen contents or your ChatGPT history. macOS speaks the reply locally.

## Record a clapper test

```sh
./slop-recorder --clap-trap --test
./slop-recorder --clap-trap "$HOME/Movies/clap-trap-camera"
```

The first command temporarily records the test window plus Cam Link video and HDMI audio. It leaves the default mic out and discards the test files. The second arms a session with the real desktop and default mic. Confirm the MixPre is the default input. Press **Option+P**, wait for the recording message, then clap in view near the start and end. Press **Option+P** to stop and **Ctrl+C** to exit.

Compare the two audio peaks against the first camera frame with the board shut. Preserve track start times when comparing. A silent HDMI feed can still produce a valid audio track. The screen and camera share a time origin, but no fixed device latency correction is applied.

## Record with the camera

```sh
./slop-recorder --camera --test
./slop-recorder --camera "$HOME/Movies/demo-camera"
```

This mode skips HDMI audio. Both camera modes select a single Cam Link 4K by name and request 1920×1080 at 30 fps with 8-bit 4:2:2 input (`yuvs`). Camera video goes to `camera.mov` using ProRes 422 LT. Allow extra disk space. Camera checks in `frames.json` cover source and saved timestamp gaps, dropped callbacks, rejected writes and track coverage. Frames arrive independently of the screen timer. Different frame counts are normal. These checks cannot tell whether the camera is showing a live picture or a static HDMI image.

### Compare Cam Link formats

Preview and capture use the same format. At startup both check the active
device format and frame rate. During recording the recorder also checks each
incoming pixel buffer. See `camera.capturePixelFormat` in `frames.json` for
the input format. The ProRes file alone cannot tell you which input was used.

If another app holds the camera settings, close it before switching. To test
both formats or explicitly use the previous 8-bit 4:2:0 input (`420v`, NV12)

```sh
./slop-recorder --test-all
./slop-recorder --nv12 --test-all
./slop-recorder --camera --nv12 "$HOME/Movies/camera-420"
```

Both paths write ProRes 422 LT. The encoder cannot recover color detail
already lost upstream. The recorder leaves the source transfer tags alone.

### Check framing between takes

Both `--camera` and `--clap-trap` show a live Cam Link preview on the second
display by default. It saves nothing. For a camera beside the upper-left
corner of the main display, start there with

```sh
./slop-recorder --camera --preview-main "$HOME/Movies/module/A/session-01"
```

Press **⌃⌥⇧⌘P** between takes to switch displays. You can bind this to a
separate Stream Deck **System → Hotkey** button. Your choice lasts for the
session. The shortcut does nothing during a take. With one display, use
`--preview-main` or press the shortcut to show the preview.

The scrollable panel below the camera shows the most recent Love, Maybe,
or unlabeled narration. Trash and production notes preserve that selection,
including when reopening a session. Measured mic pauses of at least 380 ms
separate phrases. The last phrase opens in gold for a pickup.

This uses local `ffmpeg`, `whisper-cli` and the models `ggml-large-v3-turbo.bin`
and `ggml-silero-v6.2.0.bin` in `~/Library/Application Support/pywhispercpp/models/`.
Each timestamp gives the approximate phrase start within the take. The header
shows recorded → estimated edited time for the take and the whole clip.
Both estimates use a 45.6% keep rate, counting only eligible takes and
including any retakes within them.

The panel keeps only the last transcript in memory. Starting a recording
cancels unfinished transcription and hides both windows.

Press **⌥P** to hide the preview and release the camera to the recorder.
Wait for **Recording** in the terminal and let the button click die away
before speaking. A quiet beat makes it easy to trim the click without
cutting into the first word. The preview returns
after the capture check, including after a pause or trash, and after a
failed start. It closes on **Ctrl+C**. To keep the camera off between takes

```sh
./slop-recorder --camera --no-preview "$HOME/Movies/module/A/session-02"
```

## Record the screen alone

To start or resume only after a successful test, run

```sh
./slop-recorder --test && ./slop-recorder "$HOME/Movies/clap-trap"
```

For an automatically named session under the ignored `recordings/` directory, run

```sh
./slop-recorder
```

Allow Screen Recording and Microphone access for the launching terminal if macOS asks. Check the default input before starting. **Option+P** starts a take. Press it again to stop and verify, then again for another take. **Ctrl+C** finishes the session and closes any active take. The launcher registers the shortcuts while armed. It does not log typed characters or inspect other apps' UI.

Each `take-001/`, `take-002/` and so on contains

- `nocursor.mov` with the clean screen and microphone
- `cursor.json`, `cursors/manifest.json` and cursor PNGs with their hotspots. The recorder uses the last known shape or an arrow when macOS cannot supply the current shape.
- `clicks.json` with mouse down and up events, coordinates and times
- `frames.json` with expected, accepted and saved frames, missed ticks, writer failures and the first detected gap

After a real take the recorder scans the saved microphone track. Any span of at least 100 ms of exact zeros across all channels fails the check and is listed in `frames.json` under `micCheck.gaps`. This flags possible USB dropouts even when timestamps are continuous. Intentional mutes or gates can also trigger it. The audio is unchanged. Use `--test-all` to include the mic in a temporary test.

The session root contains `session.json` with per-take timing and pass/fail status. Failures return a nonzero exit code at session end. Checks run when you stop a take. The writer repeats the last screen image during idle periods. Real takes have no known pattern, so their timing checks cannot distinguish an unchanged desktop from a frozen source with continuous timestamps.

## Check mic levels and recurring clicks

The launcher queues a [Declick](../declick/README.md) scan after each real take except those marked `trash` or `production`.
As soon as the recorder prints the capture result you can start another take.
Scans run one at a time in the background. **Ctrl+C** finishes queued scans
before exiting. Preflight tests skip them.

Look for `WARN` and timestamps in the terminal if three strong click groups
may survive the trial repair, or ten strong groups occur, within a minute
of one take. Check the environment if you hear a pattern. Single candidates
stay in `take-001/nocursor.declick.json`. The report uses the take clock.
The trial repair never edits your media. The detector targets voiced speech
and can miss clicks elsewhere. Scan errors print a separate warning and
leave the capture result intact.

The same report includes native per-channel levels, peak times, full-scale
PCM16 sample counts, short transients and large shifts in active audio.
Three consecutive full-scale PCM16 samples print a review warning.
A loud isolated snap stays in the report. See [measurement definitions](../declick/README.md#mic-levels).

To read levels without writing, recheck a take or audition the same candidates from the session directory

```sh
declick --levels take-001/nocursor.mov
declick --check take-001/nocursor.mov
declick --threshold .14 take-001/nocursor.mov
```

To skip the scan when recording

```sh
./slop-recorder --no-declick --camera "$HOME/Movies/module/A/session-02"
```

## Preview a take

```sh
python3 composite.py "$HOME/Movies/clap-trap/take-001"
python3 detect_silence.py "$HOME/Movies/clap-trap/take-001"
```

These regenerate `with_cursor.mp4` with microphone audio and `silence.json` respectively. The original MOV is unchanged.

## Test without screen access

```sh
./test.sh
```

The offline tests simulate USB and display changes, a competing recorder, missing frames, freezes, repeated barcode cycles, camera timing gaps, rejected writes and mic silence across buffer boundaries.


## Future idea — optional camera and mic pre-roll

While armed, keep the last two seconds of synchronized camera and mic input
in a rolling memory buffer. On Record, include that lead-in so the editor
can recover the start of a glance or turn. Discard unsaved footage on disarm.

Low priority. Across 71 takes of M2-02, the median first camera frame was
19 ms into the recording timeline. That timing works well. Measure the
separate delay from pressing Record to the timeline starting before deciding
whether to build this. Pre-roll can't separate a click that overlaps speech.

## Future idea — “Got the take!”

Sometimes the warmup is the explanation worth keeping. Try a rolling two-minute
camera and mic buffer during practice. Tap **Keep that!** to save the last
two minutes as a take without interrupting the next thought. Once the take
is safely written, Clanker pops up with “Got the take!”

Explore an opt-in always-on mode that keeps rolling between takes, with a
visible indicator and an easy way to pause. Let unsaved footage expire
locally. See how often a saved warmup makes the final cut.

## Future idea — let an agent find the takes

Start recording once and teach for hours. Tap Like or Dislike whenever an
attempt stands out. Each tap is a reaction to what just happened. It may
come several seconds after the part worth keeping.

Where did that take start? Have an agent work backward from a reaction,
looking for repeated opening phrases, pauses, or a reset on screen. Check
the lead-in for a glance, gesture, or demo step that sets up the first
word. When two starts look plausible, let me preview both in Slop Reel.
Keep takes as editable time ranges over the original session.

Try ten minutes first. Mark the starts by hand afterward, then hide those
marks and compare the agent's picks with and without reactions. Count
clipped words or missed visual cues separately from extra lead-in. How
many starts would I actually need to fix?

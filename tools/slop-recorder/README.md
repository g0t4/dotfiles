# Slop Recorder

Capture the main Mac display at its logical size and 30 fps, with default microphone audio and an editable pointer. This is a standalone extraction of the Swift recorder from `poc-cursor-hide` (recording source at `3556056`). Add a Cam Link 4K as a separate camera movie with the same time origin.

Use macOS 15 or later and the Swift command line tools. The launcher builds locally on first use and when the Swift files change. Only the offline helpers need Python 3 and FFmpeg.

## Check video before a session

```sh
cd ~/repos/github/g0t4/dotfiles/tools/slop-recorder
./slop-recorder --test
```

A small floating window shows 60 markers over four seconds. ScreenCaptureKit captures only that window, scaled to the normal output dimensions. The test uses the recorder's H.264 MOV writer, checks saved timestamps and decodes the movie to read the bars. Each marker lasts two nominal output frames so display refresh and recording can run out of phase. The marker sequence must be complete and ordered. The test discards its temporary recording, prints PASS or FAIL and returns zero only on success.

This catches missing output frames and freezes that skip markers. A single repeated image can escape detection within a marker. With no camera option the test excludes the microphone, pointer, camera and desktop contents. A short pass does not guarantee a longer take or reproduce the load of two 4K encodes.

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

This mode skips HDMI audio. Both camera modes select a single Cam Link 4K by name and request 1920×1080 NV12 at 30 fps. Camera video goes to `camera.mov` using ProRes 422 LT. Allow extra disk space. Camera checks in `frames.json` cover source and saved timestamp gaps, dropped callbacks, rejected writes and track coverage. Frames arrive independently of the screen timer. Different frame counts are normal. These checks cannot tell whether the camera is showing a live picture or a static HDMI image.

## Record the screen alone

Use an empty or new directory. To start only after a successful test, run

```sh
./slop-recorder --test && ./slop-recorder "$HOME/Movies/clap-trap"
```

For an automatically named session under the ignored `recordings/` directory, run

```sh
./slop-recorder
```

Allow Screen Recording and Microphone access for the launching terminal if macOS asks. Check the default input before starting. **Option+P** starts a take. Press it again to stop and verify, then again for another take. **Ctrl+C** finishes the session and closes any active take. The launcher registers the shortcut while armed. It does not log typed characters or inspect other apps' UI.

Each `take-001/`, `take-002/` and so on contains

- `nocursor.mov` with the clean screen and microphone
- `cursor.json`, `cursors/manifest.json` and cursor PNGs with their hotspots. The recorder uses the last known shape or an arrow when macOS cannot supply the current shape.
- `clicks.json` with mouse down and up events, coordinates and times
- `frames.json` with expected, accepted and saved frames, missed ticks, writer failures and the first detected gap

After a real take the recorder scans the saved microphone track. Any span of at least 100 ms of exact zeros across all channels fails the check and is listed in `frames.json` under `micCheck.gaps`. This flags possible USB dropouts even when timestamps are continuous. Intentional mutes or gates can also trigger it. The audio is unchanged. The temporary video preflight leaves the default mic out, so use a real spoken take to test USB audio.

The session root contains `session.json` with per-take timing and pass/fail status. Failures return a nonzero exit code at session end. Checks run when you stop a take. The writer repeats the last screen image during idle periods. Real takes have no known pattern, so their timing checks cannot distinguish an unchanged desktop from a frozen source with continuous timestamps.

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

The offline tests exercise a still movie, a three-frame gap, an interrupted marker sequence, missed timer callbacks and rejected writes.

# Declick

Review brief, loud bursts over voiced speech on macOS. Requires uv, FFmpeg
(including ffprobe), and afplay. To install from the dotfiles root, run
`ln -s "$PWD/tools/declick/declick.py" ~/.local/bin/declick`.

```sh
# Review one take
declick take.mkv
# Print ranked timestamps without changing recordings
declick --scan *.mkv
# Check strong groups with an in-memory trial repair
declick --check take-001/nocursor.mov
# Listen at the same threshold
declick --threshold .14 take-001/nocursor.mov
# Look for weaker candidates
declick --threshold .05 take.mkv
```

Candidates are ranked by short high-frequency energy that neighboring pitch
cycles don't explain. The score is a heuristic calibrated on one voice.
Nearby bursts are reviewed together. Quiet gaps, unvoiced speech, other
voices and other mic levels can yield misses. Consonants can trigger it.

## Background checks

`--check` uses a group score of 0.14 by default, up from 0.08 for interactive
review. This keeps the original three-burst example around 21.9 s and skips
the weaker groups in that take. Scores are relative strengths, not probabilities.
Use `--threshold` to override either default.

Each check replaces the adjacent `<stem>.declick.json` report. Group times
include the audio track start time. The test repairs a local copy in memory
and flags a group for review if a burst remains detectable within 12 ms or
any burst core loses less than 6 dB in the 2.2–10.5 kHz band. These are
listening cues. They cannot establish that a click is audible, irreparable,
or gone without speech damage.

The terminal warns about three such uncertain groups or ten strong groups
of any kind within any 60 seconds of one file. It lists sample timestamps
from that cluster. Single events stay in the report. Warnings leave the
exit code alone. A failed scan exits nonzero.

## Mic levels

```sh
# Read per-channel measurements as JSON lines without writing reports
declick --levels take-*/nocursor.mov
# Save them under levels in the usual .declick.json report
declick --check take-001/nocursor.mov
```

Each channel uses the original rate of the first audio stream. Times include
the audio start offset. Levels in dBFS include sample peak, whole-track RMS
and RMS across complete 100 ms blocks at or above −40 dBFS. A silent channel
has null levels. This activity estimate can include noise. For finished mixes,
use `video_editing_1_check_audio` for silence-trimmed mean peaks.

The report lists up to five transients with peaks at least −20 dBFS and
more than 20 dB above their 100 ms block RMS. Level changes mark adjacent
two-second blocks at least 8 dB apart with at least half of each block active.
Both are informational. Only runs of three or more full-scale PCM16 samples
add a level warning. They warrant a listen, and cannot establish how the
mixer or its limiter behaved. Other codecs have null PCM16 counts.

## Listen and review

Each selection shows five context frames roughly 100 ms apart, the waveform
and the difference. Use the mouse wheel over a waveform to zoom. Preview
audio includes about a second on either side. Click **Voice** for original
audio, Shift+click **Voice** for repaired audio, or click **Removed** for
the difference. Playback starts where you click and continues to the end of
the preview, even when zoomed in. Press 1, 2 or 3 for the full original,
repair or difference, respectively. Esc stops playback.

The difference includes the
voice estimate. A short difference is a consequence of the repair window.
Decisions last until you close the window.

Review uses the first audio stream downmixed to 48 kHz mono and holds the
decoded track in memory. For stereo with one entirely silent channel,
Declick uses the active channel at full level. Export targets continuous
OBS MKVs with a video
track, a zero-start 48 kHz mono first audio track and optionally a second
audio track. Only accepted groups change. Export uses float PCM, copies
video and secondary audio, verifies the decoded result, and refuses to
overwrite the sibling `-declicked.mkv`. Keep the source for future edits.

Run tests here with `uv run --with pytest --with scipy --with pyside6-essentials --with pyqtgraph python -m pytest -q declick_test.py`.
Set DECLICK_TAKES to the local folder containing the original and both
reviewed repairs to include the private regression.

For raw OBS MKVs with a zero-start simple_aac_recording0 stream, the preview
looks 133 ms later in video to match the local Xonsh shift_only workflow.
Other inputs default to zero extra offset. Use
`declick --video-offset-ms 0 take.mkv` for synchronized footage.
Neither the listed audio times nor the exported tracks get this adjustment.

## Possible experiment with local audio models

Compare short audio-only clips of the same words before and after a trial
repair. Keep timing, gain and surrounding speech identical. Randomize A/B
order, hide which is edited and repeat with the order reversed. Include
clean pairs, pairs where both contain a click, and natural consonants.
Ask which clips contain a click (A, B, both, neither or unsure), when it
occurs, and whether either voice sounds damaged. Check each model against
listening decisions on held-out takes, especially false alarms and missed
speech damage. The recorder makes no model calls.

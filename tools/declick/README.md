# Declick

Review brief, loud bursts over voiced speech on macOS. Requires uv, FFmpeg
(including ffprobe), and afplay. To install from the dotfiles root, run
`ln -s "$PWD/tools/declick/declick.py" ~/.local/bin/declick`.

```sh
# Review one take
declick take.mkv
# Print ranked timestamps without changing recordings
declick --scan *.mkv
# Look for weaker candidates
declick --threshold .05 take.mkv
```

Candidates are ranked by short high-frequency energy that neighboring pitch
cycles don't explain. The score is a heuristic calibrated on one voice.
Nearby bursts are reviewed together. Quiet gaps, unvoiced speech, other
voices and other mic levels can yield misses. Consonants can trigger it.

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
decoded track in memory. Export targets continuous OBS MKVs with a video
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

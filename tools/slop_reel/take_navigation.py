"""Source-clock arrow navigation shared by Playground and Full Take."""

from bisect import bisect_left, bisect_right

from PySide6.QtCore import Qt

from media import WAVEFORM_PEAKS_PER_SECOND

ACTIVE_PEAK = 0.01  # -40 dBFS, matching the experimental cut boundary check.
GAP_MS = 250
LEAD_MS = 60
HINT = "← → frame    ⇧← → 1 s    ⌥← → burst"


def arrow(event):
    if event.key() not in (Qt.Key.Key_Left, Qt.Key.Key_Right):
        return None
    modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
    mode = {
        Qt.KeyboardModifier.NoModifier: "frame",
        Qt.KeyboardModifier.ShiftModifier: "second",
        Qt.KeyboardModifier.AltModifier: "burst",
    }.get(modifiers)
    if mode:
        return mode, (1 if event.key() == Qt.Key.Key_Right else -1)


def burst_starts(peaks):
    """Ignore isolated clicks and bridge short gaps within a phrase."""
    block = WAVEFORM_PEAKS_PER_SECOND // 100  # 10 ms
    active = [
        i // block * 10
        for i in range(0, len(peaks), block)
        if max(peaks[i : i + block]) >= ACTIVE_PEAK
    ]
    # Require at least four active blocks in a 100 ms window.
    starts = []
    last = None
    for start, fourth in zip(active, active[3:]):
        if fourth - start >= 100:
            continue
        if last is None or start - last >= GAP_MS:
            starts.append(max(0, start - LEAD_MS))
        last = fourth + 10
    return starts


def destination(wave, current, mode, direction):
    limit = round(wave.duration * 1000)
    if mode == "burst":
        if not wave.peaks:
            raise ValueError("Burst jump needs a loaded mic waveform")
        if getattr(wave, "_burst_source", None) is not wave.peaks:
            wave._bursts = burst_starts(wave.peaks)
            wave._burst_source = wave.peaks
        starts = wave._bursts
        # mpv can report the adjacent frame after an exact seek.
        index = (
            bisect_right(starts, current + 40)
            if direction > 0
            else bisect_left(starts, current - 40) - 1
        )
        if not 0 <= index < len(starts):
            raise ValueError("No later burst" if direction > 0 else "No earlier burst")
        target = starts[index]
    elif mode == "second":
        target = current + direction * 1000
    else:
        frame = round(current * 30 / 1000)
        target = round((frame + direction) * 1000 / 30)
    return max(0, min(limit, target))

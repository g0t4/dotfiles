"""Suggest the valleys around a click on the native waveform envelope."""

from itertools import accumulate

from media import WAVEFORM_PEAKS_PER_SECOND as HZ


def _smooth(values):
    # Two short box filters give a triangular kernel. Preserve file edges.
    radius = round(0.012 * HZ)
    for _ in range(2):
        sums = list(accumulate(values, initial=0.0))
        out = []
        for i in range(len(values)):
            a, b = max(0, i - radius), min(len(values), i + radius + 1)
            out.append((sums[b] - sums[a]) / (b - a))
        values = out
    return values


def hump_at(peaks, seconds, duration):
    """Return a proposed [in, out) in ms. A flat region has no natural split."""
    index = int(seconds * HZ)
    if not 0 <= index < len(peaks) or not 0 <= seconds < duration:
        return None
    radius = round(0.75 * HZ)
    offset = max(0, index - radius)
    env = _smooth(peaks[offset : index + radius + 1])
    center = index - offset
    if env[center] < 1e-6:
        return None

    def valley(direction):
        high = low = env[center]
        bottom = center
        for i in range(
            center + direction, len(env) if direction > 0 else -1, direction
        ):
            # Trace uphill if the click was on the slope. Ignore ripples until
            # both the fall and rebound are about 6 dB, or a quiet floor wins.
            value = env[i]
            if value < low:
                low, bottom = value, i
            if low <= high / 2 and (value >= 2 * low or low <= high / 32):
                return bottom
            if value > high:
                high = low = value
                bottom = i
        if (direction < 0 and offset == 0) or (
            direction > 0 and offset + len(env) == len(peaks)
        ):
            return 0 if direction < 0 else len(env)
        return None

    left, right = valley(-1), valley(1)
    if left is None or right is None or not left <= center < right:
        return None
    top = max(env[left:right])
    if top < 2 * min(env[left:right]):
        return None
    a = round((offset + left) * 1000 / HZ)
    b = min(round(duration * 1000), round((offset + right) * 1000 / HZ))
    return (a, b) if a < b else None

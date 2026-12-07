"""Regressions for timeline time scales and keyboard seek increments."""

import os
import subprocess
import sys


def test_zoom_keeps_fixed_time_scale_and_scrolls_with_playhead():
    script = """
import math
from PySide6.QtWidgets import QApplication
from timeline import Waveform

app = QApplication([])
wave = Waveform()
wave.resize(800, 164)
wave.set_data(120, ())
wave.set_position(34)
assert math.isclose(wave.time_at(400), 60)
wave.zoom(1)
assert wave.x_at(35) - wave.x_at(34) == 80
wave.zoom(1)
assert wave.x_at(35) - wave.x_at(34) == 400
assert wave.x_at(34) == 400

seeks = []
wave.seek.connect(seeks.append)
wave.scroll_playhead(1)
assert seeks == [34.5]
wave.set_position(45)
assert wave.x_at(45) == 400

wave.resize(600, 164)
wave.set_data(240, ())
assert wave.x_at(46) - wave.x_at(45) == 400
wave.zoom(-1)
assert wave.x_at(46) - wave.x_at(45) == 80
wave.zoom(-1)
assert wave.start == 0
assert wave.time_at(600) == 240
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=os.path.dirname(__file__),
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr

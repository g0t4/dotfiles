"""Regressions for timeline time scales and keyboard seek increments."""

import os
import subprocess
import sys


def test_zoom_keeps_fixed_time_scale_and_scrolls_with_playhead():
    script = """
import math
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from breath_detection import Breath
from diagnostics import Diagnostic
from timeline import Waveform

app = QApplication([])
from word_alignment import Word
labels = Waveform()
labels.set_words([Word("Hello",0,.2,None),Word("there",.21,.4,None),Word("Next",.75,1,None)])
assert labels.leaders=={0,2}
labels.set_words([Word("Hello",0,.5,None),Word("next",.51,.8,None)])
labels.set_data(1,[.2]*50+[0.0]*200+[.2]*250)
assert labels.leaders=={0,1}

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

# The display fills the plot even when the recorded peak is far below full scale.
wave.set_data(1, [0.2] * 500)
image = wave.draw_background().toImage()
height = sum(image.pixelColor(300, y).name() == "#6ab7c8" for y in range(wave.height()))
assert abs(height - (wave.height() - 24) * 0.8) <= 2
wave.set_data(1, [0.0] * 500)
image = wave.draw_background().toImage()
assert sum(image.pixelColor(300, y).name() == "#6ab7c8" for y in range(wave.height())) <= 1

# Log scale reveals a peak 40 dB below the loud section and keeps silence flat.
wave.set_data(1, [0.2] * 150 + [0.002] * 200 + [0.0] * 150)
wave.show()
app.processEvents()
assert not wave.log_scale
linear_background = wave.background

def peak_height(background, x):
    image = background.toImage()
    return sum(image.pixelColor(x, y).name() == "#6ab7c8" for y in range(wave.height()))

wave.set_log_scale(True)
assert wave.background is None
app.processEvents()
assert peak_height(wave.background, 100) == peak_height(linear_background, 100)
assert peak_height(linear_background, 300) <= 3
assert abs(peak_height(wave.background, 300) - peak_height(wave.background, 100) / 3) <= 2
assert peak_height(wave.background, 500) <= 1
wave.set_log_scale(False)
app.processEvents()
assert wave.background.toImage() == linear_background.toImage()

from loudness import summarize
wave.hide()
meter = Waveform()
meter.resize(900,192)
meter.set_data(10, [])
meter.set_levels_visible(True)
meter.show()
app.processEvents()
meter.set_levels(summarize([(-15,-15,-22)] * 50 + [(-30,-30,-22)] * 50))
meter.set_position(2)
app.processEvents()
image = meter.background.toImage()
assert image.pixelColor(meter.x_at(2), 28).name() == "#ff966e"
assert image.pixelColor(meter.x_at(5), 28).name() == "#c1a1ff"
QTest.mouseMove(meter, QPoint(meter.x_at(2), 60))
assert "Loud passage" in meter.toolTip()
jumps = []
meter.seek.connect(jumps.append)
assert meter.jump_level_flag() and jumps[-1] == 3.6
meter.set_position(jumps[-1])
assert meter.jump_level_flag() and jumps[-1] == 1.5
meter.set_levels_visible(False)
assert meter.height() == 192 and meter.position == 3.6
meter.close()
wave.show()
app.processEvents()

breath = Breath(0.4, 0.6, 0.8)
wave.set_breaths([breath])
assert not wave.breaths_visible
wave.set_breaths_visible(True)
app.processEvents()
image = wave.background.toImage()
assert image.pixelColor(wave.x_at(0.5), 5).name() == "#322644"
assert image.pixelColor(wave.x_at(0.35), 5).name() == "#171b23"
assert image.pixelColor(wave.x_at(0.65), 5).name() == "#171b23"
QTest.mouseMove(wave, QPoint(wave.x_at(0.5), 5))
assert "Predicted breath   0.400–0.600s" in wave.toolTip()
QTest.mouseMove(wave, QPoint(wave.x_at(0.65), 5))
assert wave.toolTip() == "Click to seek"
wave.set_breaths_visible(False)
app.processEvents()
assert wave.background.toImage() == linear_background.toImage()

diagnostic = Diagnostic(
    'warning', 20, 'Silence with minimal picture movement (2.5s)',
    detector='silence-minimal-movement', start=0.2, end=0.7,
)
wave.set_diagnostics([diagnostic])
app.processEvents()
image = wave.background.toImage()
assert image.pixelColor(wave.x_at(0.4), 5).name() == '#4a3424'
QTest.mouseMove(wave, QPoint(wave.x_at(0.4), 5))
assert 'Warning: Silence with minimal picture movement' in wave.toolTip()

# The live clock follows the playhead instead of resizing an external control row.
wave.set_diagnostics([])
wave.set_position(0.25)
app.processEvents()
quarter = wave.grab().toImage()
wave.set_position(0.75)
app.processEvents()
three_quarters = wave.grab().toImage()
bottom = wave.height() - 2
assert quarter.pixelColor(wave.x_at(0.25), bottom).name() == '#ffcc66'
assert three_quarters.pixelColor(wave.x_at(0.75), bottom).name() == '#ffcc66'
assert quarter != three_quarters

# The first frame of a 30 fps cut can precede its rounded MP4 timestamp.
assert wave.take_height == 0
wave.set_chapters([
    {"time": 0, "title": "Take 002 @ 00:01.500 · Start"},
    {"time": 0.467, "title": "Take 010 @ 00:00.433 · Another"},
], 1)
wave.set_position(14 / 30)
app.processEvents()
assert wave.take_height > 0
assert wave.take_at(13 / 30).number == 2
assert wave.take_at(14 / 30).number == 10
assert wave.take_at(1) is None
QTest.mouseMove(wave, QPoint(wave.x_at(0.75), 5))
assert 'Take 010 @ 00:00.716 · Edit 00:00.750' in wave.toolTip()
assert 'Another' in wave.toolTip()
seeks.clear()
wave.jump_cut(1)
wave.jump_cut(-1)
wave.set_position(0)
wave.jump_cut(1)
assert seeks == [0, 0.467]
wave.set_chapters([], 1)
wave.jump_cut(1)
assert seeks == [0, 0.467] and wave.take_height == 0

from review_highlights import Highlight, metadata_args, TAG
marks = [Highlight(.25,.4,"A original"), Highlight(.275,.275,"B alternate")]
wave.set_highlights({TAG:metadata_args(marks,1)[1].split("=",1)[1]},1)
wave.set_position(0)
app.processEvents()
assert wave.highlight_height > 0
assert wave.grab().toImage().pixelColor(wave.x_at(.25), 1).name() == '#ff559c'
seeks.clear()
wave.jump_highlight(1)
wave.set_position(.233)
wave.jump_highlight(1)
wave.set_position(.267)
wave.jump_highlight(1)
wave.set_position(.25)
wave.jump_highlight(-1)
assert seeks == [.25,.275,.25,.275]
QTest.mouseClick(wave, Qt.MouseButton.LeftButton, pos=QPoint(wave.x_at(.275)+12,12))
assert seeks[-1] == .275
wave.toggle_highlights()
assert not wave.highlight_height
wave.set_highlights({},1)
assert not wave.highlights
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


def test_review_height_steps_keep_panned_time_range():
    script = """
from PySide6.QtWidgets import QApplication, QMainWindow, QPushButton, QVBoxLayout, QWidget
from app import Window
from timeline import Waveform

app = QApplication([])
window = Window.__new__(Window)
QMainWindow.__init__(window)
window.height_button = QPushButton()
window.height_button.clicked.connect(window.cycle_wave_height)
root = QWidget()
layout = QVBoxLayout(root)
layout.setContentsMargins(0, 0, 0, 0)
layout.setSpacing(0)
layout.addWidget(QWidget(), 1)
wave = Waveform(flexible_height=True)
layout.addWidget(wave)
window.setCentralWidget(root)
window.resize(1000, 900)
window.set_wave_height(0)
window.show()
app.processEvents()
wave.set_data(120, ())
wave.set_position(25)
wave.zoom(1)
wave.set_start(22)
for mode, h in ((0, 192), (1, 300), (2, 450), (0, 192)):
    app.processEvents()
    assert window.wave_height == mode and wave.height() == h, (mode, wave.height())
    wave.set_levels_visible(True)
    app.processEvents()
    assert wave.height() == (h if mode else h + 27), wave.height()
    if mode == 2:
        window.resize(1000, 750)
        app.processEvents()
        assert wave.height() == 375
        window.resize(1000, 900)
    wave.set_levels_visible(False)
    app.processEvents()
    assert (wave.position, wave.start, wave.span) == (25, 22, 12.5)
    window.height_button.click()
"""
    subprocess.run(
        [sys.executable, "-c", script],
        cwd=os.path.dirname(__file__),
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        check=True,
        timeout=15,
    )

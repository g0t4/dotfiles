"""Waveform viewport with fixed-scale zoom and optional aligned speech."""

import math
from bisect import bisect_left, bisect_right

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from level_plot import HEADER, describe_levels, draw_header, draw_levels
from media import WAVEFORM_PEAKS_PER_SECOND
from review_highlights import load_highlights
from take_chapters import read_spans
from take_navigation import GAP_MS, burst_starts
from timecode import format_timecode

# Logical pixels per second. Fit scales with clip length and window width.
SCALES = (None, 80, 400)
WAVEFORM_FILL = 0.8
MINIMUM_SCALE_PEAK = 0.05
LOG_RANGE_DB = 60


class Waveform(QWidget):
    seek = Signal(float)
    zoom_changed = Signal(int)

    def __init__(self, *, take_color=None, flexible_height=False):
        super().__init__()
        self.take_color = take_color
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.duration = 1.0
        self.position = 0.0
        self.peaks = ()
        self.level = 0
        self.start = 0.0
        self.log_scale = False
        self.levels_visible = False
        self.levels = None
        self.words_visible = False
        self.words = ()
        self.leaders = set()
        self.word_starts = ()
        self.breaths_visible = False
        self.breaths = ()
        self.diagnostics = ()
        self.used_range = None
        self.show_playhead = True
        self.highlight_target = None
        self.highlights = ()
        self.highlights_visible = True
        self.markers = {}
        self.takes = ()
        self.take_starts = ()
        self.background = None
        # The review layout can allocate extra space. Other timelines stay fixed.
        self.flexible_height = flexible_height
        self.update_height()
        self.setMouseTracking(True)
        self.setToolTip("Click to seek")

    @property
    def scale(self):
        return SCALES[self.level] or max(1, self.width()) / max(0.001, self.duration)

    @property
    def span(self):
        return max(1, self.width()) / self.scale

    def set_start(self, start):
        start = min(max(0.0, self.duration - self.span), max(0.0, start))
        if start != self.start:
            self.start = start
            self.background = None

    def set_data(self, duration, peaks):
        changed = peaks is not self.peaks
        self.duration, self.peaks = duration, peaks
        if changed and self.words:
            self.find_leaders()
        self.set_start(self.start)
        self.background = None
        self.update()

    def set_chapters(self, chapters, duration):
        self.takes = read_spans(chapters, duration)
        self.take_starts = tuple(round(t.start, 3) for t in self.takes)
        if self.takes:
            self.duration = duration
        self.background = None
        self.update()

    def set_highlights(self, metadata, duration):
        self.highlight_target = None
        self.highlights = load_highlights(metadata, duration)
        self.highlights_visible = True
        if self.highlights:
            self.duration = duration
        self.background = None
        self.update()

    def toggle_highlights(self):
        self.highlights_visible = not self.highlights_visible
        self.background = None
        self.update()

    def jump_highlight(self, direction):
        if not self.highlights:
            return
        if not self.highlights_visible:
            self.toggle_highlights()
        starts = sorted({mark.start for mark in self.highlights})
        # A subframe target may settle on the adjacent video frame.
        # Only snap to the last requested mark, never skip nearby marks.
        stamp = self.position
        if self.highlight_target is not None and abs(stamp - self.highlight_target) < 0.05:
            stamp = self.highlight_target
        index = bisect_right(starts, stamp) if direction > 0 else bisect_left(starts, stamp) - 1
        self.highlight_target = starts[index % len(starts)]
        self.seek.emit(self.highlight_target)

    @property
    def highlight_height(self):
        return self.fontMetrics().height() + 8 if self.highlights_visible and self.highlights else 0

    def visible_marks(self):
        if not self.highlight_height:
            return
        for mark in self.highlights:
            left = self.x_at(mark.start)
            right = max(left + 4, self.x_at(mark.end))
            if right > 0 and left < self.width():
                yield mark, max(0, left), min(right, self.width())

    def highlight_layout(self):
        marks = list(self.visible_marks())
        for index, (mark, left, right) in enumerate(marks):
            limit = marks[index + 1][1] if index + 1 < len(marks) else self.width()
            width = min(limit - left - 4, self.fontMetrics().horizontalAdvance(mark.text) + 4)
            rect = QRect(left, self.take_height + 4, width, self.highlight_height - 4)
            yield mark, left, right, rect

    def draw_highlights(self, p, top, bottom):
        for mark, left, right, rect in self.highlight_layout():
            p.fillRect(left, top, right - left, bottom - top, QColor(255, 22, 117, 64))
            p.fillRect(left, top, 2, bottom - top, QColor("#ff559c"))
            p.fillRect(left, self.take_height, right - left, 4, QColor("#ff559c"))
            if rect.width() > 12:
                p.setPen(QColor("#ffacd2"))
                label = p.fontMetrics().elidedText(mark.text, Qt.TextElideMode.ElideRight, rect.width())
                p.drawText(rect, Qt.AlignmentFlag.AlignVCenter, label)

    def take_at(self, position):
        # MP4 chapter timestamps round to milliseconds. The first video frame
        # of a cut can be a fraction of a millisecond earlier than its marker.
        stamp = round(position, 3)
        index = bisect_right(self.take_starts, stamp) - 1
        if index >= 0 and stamp < round(self.takes[index].end, 3):
            return self.takes[index]
        return None

    def jump_cut(self, direction):
        stamp = round(self.position, 3)
        if direction < 0:
            index = bisect_left(self.take_starts, stamp) - 1
        else:
            index = bisect_right(self.take_starts, stamp)
        if 0 <= index < len(self.takes):
            self.seek.emit(self.takes[index].start)

    @property
    def take_height(self):
        return self.fontMetrics().height() + 9 if self.takes else 0

    def set_words_visible(self, visible):
        self.words_visible = visible
        self.background = None
        self.update()

    def jump_level_flag(self):
        if not self.levels or not self.levels.flags:
            return False
        starts = [start for start, _, _ in self.levels.flags]
        index = bisect_right(starts, self.position + 0.05)
        self.seek.emit(starts[index % len(starts)])
        return True

    def update_height(self):
        height = 192 + (HEADER if self.levels_visible else 0)
        if self.flexible_height:
            self.setMinimumHeight(height)
        else:
            self.setFixedHeight(height)

    def set_levels_visible(self, enabled):
        self.levels_visible = enabled
        self.update_height()
        self.background = None
        self.update()

    def set_levels(self, levels):
        self.levels = levels
        self.background = None
        self.update()

    @property
    def plot_top(self):
        return self.take_height + self.highlight_height + (
            self.fontMetrics().height() + 17 if self.words_visible else 0
        )

    def set_log_scale(self, enabled):
        self.log_scale = enabled
        self.background = None
        self.update()

    def set_breaths_visible(self, visible):
        self.breaths_visible = visible
        self.background = None
        self.update()

    def set_breaths(self, breaths):
        self.breaths = breaths
        self.background = None
        self.update()

    def set_diagnostics(self, diagnostics):
        self.diagnostics = tuple(diagnostics)
        self.background = None
        self.update()

    def set_words(self, words):
        self.words = words
        self.word_starts = tuple(word.start for word in words)
        self.find_leaders()
        self.update()

    def find_leaders(self):
        self.leaders = {
            i
            for i, w in enumerate(self.words)
            if i == 0 or (w.start - self.words[i - 1].end) * 1000 >= GAP_MS
        }
        for ms in burst_starts(self.peaks):
            i = bisect_left(self.word_starts, ms / 1000 - 0.08)
            if i < len(self.words) and self.words[i].start < ms / 1000 + 0.45:
                self.leaders.add(i)

    def set_position(self, position):
        self.position = position
        if self.level and not self.start <= position < self.start + self.span:
            self.set_start(position - self.span / 2)
        self.update()

    @property
    def zoom_center(self):
        return self.position

    def handle_zoom_key(self, key):
        directions = {Qt.Key.Key_Minus: -1, Qt.Key.Key_Equal: 1, Qt.Key.Key_0: -self.level}
        if key not in directions:
            return False
        self.zoom(directions[key])
        return True

    def zoom(self, direction):
        level = min(len(SCALES) - 1, max(0, self.level + direction))
        if level != self.level:
            self.level = level
            self.zoom_changed.emit(level)
            self.set_start(self.zoom_center - self.span / 2)
            self.background = None
            self.update()

    def cycle_zoom(self):
        self.level = (self.level + 1) % len(SCALES)
        self.zoom_changed.emit(self.level)
        self.set_start(self.zoom_center - self.span / 2)
        self.background = None
        self.update()

    def scroll_playhead(self, direction):
        self.seek.emit(
            min(self.duration, max(0.0, self.position + direction * self.span / 4))
        )

    def resizeEvent(self, event):
        if event.size().width() != event.oldSize().width():
            self.set_start(self.zoom_center - self.span / 2)
        self.background = None
        super().resizeEvent(event)

    def x_at(self, time):
        return round((time - self.start) * self.scale)

    def time_at(self, x):
        return min(self.duration, max(0.0, self.start + x / self.scale))

    def draw_background(self):
        ratio = self.devicePixelRatioF()
        pixmap = QPixmap(
            math.ceil(self.width() * ratio), math.ceil(self.height() * ratio)
        )
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(QColor("#171b23"))
        p = QPainter(pixmap)
        bottom = self.height() - 24
        top = self.plot_top
        # A faint take hue spans even the unused audio when zoomed or panned.
        if self.take_color:
            tint = QColor(self.take_color)
            tint.setAlpha(24)
            p.fillRect(0, top, self.width(), bottom - top, tint)
        if self.used_range:
            left, right = map(self.x_at, self.used_range)
            p.fillRect(left, top, right - left, bottom - top, QColor("#193934"))
            if self.take_color:
                tint.setAlpha(42)
                p.fillRect(left, top, right - left, bottom - top, tint)
            for edge in (left, right):
                p.fillRect(edge, top, 2, bottom - top, QColor("#67d7bd"))
        self.draw_highlights(p, top, bottom)
        self.draw_diagnostics(p, top, bottom)
        if self.breaths_visible:
            self.draw_breaths(p, top, bottom)
        if self.levels_visible:
            draw_levels(p, self, top, bottom)
        else:
            self.draw_amplitude(p, top, bottom)
        p.setPen(QColor("#778697"))
        p.drawLine(0, bottom, self.width(), bottom)
        if self.level:
            interval = 1 if self.level == 1 else 0.25
        else:
            desired = max(0.001, 80 / self.scale)
            power = 10 ** math.floor(math.log10(desired))
            interval = next(
                power * step for step in (1, 2, 5, 10) if power * step >= desired
            )
        first = math.ceil(self.start / interval)
        last = math.floor(min(self.duration, self.start + self.span) / interval)
        for tick in range(first, last + 1):
            time = tick * interval
            x = self.x_at(time)
            p.drawLine(x, bottom, x, bottom + 4)
            p.drawText(x + 3, bottom + 17, f"{time:.3f}".rstrip("0").rstrip(".") + "s")
        p.end()
        return pixmap

    def draw_amplitude(self, p, top, bottom):
        mid = (top + bottom) // 2
        p.setPen(QColor("#2a3644"))
        p.drawLine(0, mid, self.width(), mid)
        p.setPen(QColor("#6ab7c8"))
        peaks_per_pixel = WAVEFORM_PEAKS_PER_SECOND / self.scale
        first_peak = self.start * WAVEFORM_PEAKS_PER_SECOND
        last_peak = int(first_peak + self.width() * peaks_per_pixel)
        visible_peak = max(self.peaks[int(first_peak) : last_peak], default=0.0)
        reference_peak = max(MINIMUM_SCALE_PEAK, visible_peak)
        half_height = (bottom - top) / 2 * WAVEFORM_FILL
        gain = half_height / reference_peak
        log_floor = reference_peak * 10 ** (-LOG_RANGE_DB / 20)
        for x in range(self.width()):
            start = int(first_peak + x * peaks_per_pixel)
            if start >= len(self.peaks):
                break
            stop = max(start + 1, int(first_peak + (x + 1) * peaks_per_pixel))
            peak = max(self.peaks[start:stop])
            if self.log_scale:
                db = 20 * math.log10(max(log_floor, peak) / reference_peak)
                height = round(half_height * max(0.0, min(1.0, 1 + db / LOG_RANGE_DB)))
            else:
                height = round(peak * gain)
            p.drawLine(x, mid - height, x, mid + height)

    def draw_takes(self, p, current):
        height = self.take_height
        first = max(0, bisect_right(self.take_starts, self.start) - 1)
        for i in range(first, len(self.takes)):
            take = self.takes[i]
            if take.start >= self.start + self.span:
                break
            left = max(0, self.x_at(take.start))
            right = min(self.width(), self.x_at(take.end))
            width = right - left
            if width < 1:
                continue
            active = take is current
            color = "#20544f" if active else ("#263340" if i % 2 else "#202d39")
            p.fillRect(left, 0, width, height, QColor(color))
            p.fillRect(left, 0, 2, height, QColor("#67d7bd" if active else "#60839a"))
            marker = self.markers.get(take)
            if marker:
                accent = "#92ec93" if marker == "✓" else "#ffb761"
                p.fillRect(left, height - 3, width, 3, QColor(accent))
            if width < 16:
                continue
            prefix = f"{marker} " if marker else ""
            label = prefix + take.label
            if p.fontMetrics().horizontalAdvance(label) + 14 > width:
                label = prefix + f"{take.number:03d}"
            if p.fontMetrics().horizontalAdvance(label) + 10 > width:
                continue
            if take.title:
                full = f"{label}  ·  {take.title}"
                if p.fontMetrics().horizontalAdvance(full) + 14 <= width:
                    label = full
            p.setPen(QColor("#b0f8e4" if active else "#d4e3ef"))
            p.drawText(QRect(left + 7, 0, width - 8, height), Qt.AlignmentFlag.AlignVCenter, label)

    def draw_diagnostics(self, p, top, bottom):
        for diagnostic in self.diagnostics:
            if diagnostic.end < self.start or diagnostic.start > self.start + self.span:
                continue
            left = max(0, self.x_at(diagnostic.start))
            right = min(self.width(), self.x_at(diagnostic.end))
            width = max(2, right - left)
            p.fillRect(left, top, width, bottom - top, QColor("#4a3424"))
            p.fillRect(left, top, width, 3, QColor("#ffb454"))

    def draw_breaths(self, p, top, bottom):
        first = bisect_right(self.breaths, self.start, key=lambda breath: breath.end)
        last = bisect_left(
            self.breaths, self.start + self.span, key=lambda breath: breath.start
        )
        label_width = p.fontMetrics().horizontalAdvance("Breath")
        for breath in self.breaths[first:last]:
            left = max(0, min(self.width() - 1, self.x_at(breath.start)))
            right = min(self.width(), self.x_at(breath.end))
            width = max(1, right - left)
            p.fillRect(left, top, width, bottom - top, QColor("#322644"))
            p.fillRect(left, bottom - 3, width, 3, QColor("#b599e6"))
            if width >= label_width + 8:
                p.setPen(QColor("#e1d0ff"))
                p.drawText(left + 4, bottom - 7, "Breath")

    def draw_words(self, p):
        first = max(0, bisect_left(self.word_starts, self.start) - 1)
        last = bisect_left(self.word_starts, self.start + self.span)
        label_height = p.fontMetrics().height() + 4
        labels = []
        for i in range(first, last):
            word = self.words[i]
            left, right = self.x_at(word.start), self.x_at(word.end)
            if right < 0:
                continue
            active = self.show_playhead and word.start <= self.position < word.end
            if active:
                p.fillRect(
                    left, 0, max(1, right - left), label_height, QColor("#755158")
                )
            p.setPen(QColor("#e77d83"))
            p.drawLine(left, label_height, left, label_height + 13)
            p.drawLine(left, label_height, right, label_height)
            p.drawLine(right, label_height, right, label_height + 7)
            label_left = max(0, left) + 2
            width = p.fontMetrics().horizontalAdvance(word.text) + 4
            if active or i in self.leaders or width <= right - left:
                priority = 0 if active else 1 if i in self.leaders else 2
                labels.append((priority, label_left, width, word.text))
        # At fit zoom, reserve room for phrase starts before filling in details.
        occupied = []
        for priority, left, width, text in sorted(labels):
            if any(a < left + width and b > left for a, b in occupied):
                continue
            p.setPen(QColor("#ffcc88" if priority == 1 else "#f5e6e9"))
            p.drawText(QRect(left,0,width,label_height),Qt.AlignmentFlag.AlignVCenter,text)
            occupied.append((left,left+width))

    def paintEvent(self, event):
        if self.background is None:
            self.background = self.draw_background()
        p = QPainter(self)
        p.drawPixmap(0, 0, self.background)
        current = self.take_at(self.position)
        if self.takes:
            self.draw_takes(p, current)
        if self.words_visible and self.words:
            p.save()
            p.translate(0, self.take_height + self.highlight_height)
            self.draw_words(p)
            p.restore()
        if self.levels_visible:
            draw_header(p, self, self.plot_top)
        if not self.show_playhead:
            return
        p.setPen(QPen(QColor("#ffcc66"), 2))
        x = min(self.width() - 1, max(0, self.x_at(self.position)))
        label = f"{self.position:.3f}s"
        if current:
            label += f"   ·   {current.label} @ {format_timecode(current.source_at(self.position))}"
        label_width = p.fontMetrics().horizontalAdvance(label) + 10
        label_height = p.fontMetrics().height() + 6
        label_left = min(
            max(0, self.width() - label_width),
            max(0, x - label_width // 2),
        )
        label_rect = QRect(
            label_left, self.height() - label_height, label_width, label_height
        )
        line_top = self.plot_top + HEADER if self.levels_visible else self.take_height + self.highlight_height
        p.drawLine(x, line_top, x, label_rect.top())
        p.fillRect(label_rect, QColor("#171b23"))
        p.drawRect(label_rect.adjusted(0, 0, -1, -1))
        p.setPen(QColor("#fff1c2"))
        p.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, label)

    def mousePressEvent(self, event):
        self.highlight_target = None
        for mark, _, _, rect in self.highlight_layout():
            if rect.contains(event.position().toPoint()):
                self.highlight_target = mark.start
                self.seek.emit(mark.start)
                return
        self.seek.emit(self.time_at(event.position().x()))

    def mouseMoveEvent(self, event):
        position = self.time_at(event.position().x())
        index = bisect_left(self.word_starts, position) - 1
        word = self.words[index] if self.words_visible and index >= 0 else None
        labels = []
        for mark, left, right, rect in self.highlight_layout():
            if rect.contains(event.position().toPoint()) or left - 2 <= event.position().x() <= right + 2:
                labels.append(f"{mark.start:.3f}–{mark.end:.3f}s · {mark.text}")
        if labels:
            labels.append("H / Shift+H · Next / previous highlight    R · Hide")
        if take := self.take_at(position):
            labels.append(take.reference(position))
            if take.title:
                labels.append(take.title)
        if word and position <= word.end:
            label = f"{word.text}   {word.start:.3f}–{word.end:.3f}s"
            if word.score is not None:
                label += f"   Alignment {word.score:.2f}"
            labels.append(label)
        if self.breaths_visible:
            index = (
                bisect_right(self.breaths, position, key=lambda breath: breath.start)
                - 1
            )
            if index >= 0 and position < self.breaths[index].end:
                breath = self.breaths[index]
                labels.append(
                    f"Predicted breath   {breath.start:.3f}–{breath.end:.3f}s"
                    f"   Peak score {breath.score:.2f}"
                )
        for diagnostic in self.diagnostics:
            marker_end = max(diagnostic.end, diagnostic.start + 2 / self.scale)
            if diagnostic.start <= position <= marker_end:
                labels.append(
                    f"{diagnostic.severity.title()}: {diagnostic.message}"
                    f"   frame {diagnostic.absolute_frame_number}"
                )
                break
        if self.levels_visible and self.levels:
            labels.extend(describe_levels(self.levels, position))
        tooltip = "\n".join(labels) or "Click to seek"
        if tooltip != self.toolTip():
            self.setToolTip(tooltip)

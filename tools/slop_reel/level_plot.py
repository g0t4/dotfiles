"""Fixed-scale audio levels for the review timeline."""

import math

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QColor, QPen

from loudness import BAND, HZ

HEADER = 27
COLORS = {"Loud": "#ff966e", "Quiet": "#c1a1ff"}


def number(value):
    return "—" if value is None else f"{value:.1f}"


def draw_header(p, wave, top):
    levels = wave.levels
    if not levels:
        return
    m, s = levels.at(wave.position)
    fields = [
        ("MONO LUFS", "", "#e1e8f0", None),
        ("Clip", number(levels.integrated), "#f6f8fc", None),
        ("3 s", number(s), "#79e4ff", "line"),
        ("400 ms", number(m), "#9dbbce", "fill"),
        ("Active avg", number(levels.active_mean), "#ffeda4", "dash"),
        ("Approved", f"{BAND[0]} to {BAND[1]}", "#7ae0b2", "fill"),
    ]
    for kind, color in COLORS.items():
        fields.append((kind, str(sum(f[2] == kind for f in levels.flags)), color, "fill"))
    x = 8
    p.save()
    p.fillRect(0, top, wave.width(), HEADER, QColor("#10161f"))
    for name, value, color, mark in fields:
        label = f"{name}  {value}" if value else name
        # Reserve the full width of live values so the legend never shifts.
        sample = f"{name}  -88.8" if name in ("3 s", "400 ms") else label
        width = p.fontMetrics().horizontalAdvance(sample)
        if x + width + (24 if mark else 0) > wave.width():
            break
        if mark:
            y = top + HEADER // 2
            if mark == "fill":
                p.fillRect(x, y - 4, 16, 9, QColor(color))
            else:
                pen = QPen(QColor(color), 2)
                if mark == "dash":
                    pen.setStyle(Qt.PenStyle.DashLine)
                p.setPen(pen)
                p.drawLine(x, y, x + 17, y)
            x += 24
        p.setPen(QColor(color))
        p.drawText(
            QRect(x, top, width + 2, HEADER), Qt.AlignmentFlag.AlignVCenter, label
        )
        x += width + 18
    p.restore()


def draw_levels(p, wave, top, bottom):
    levels = wave.levels
    if levels is None:
        p.setPen(QColor("#ccd8e6"))
        p.drawText(
            QRect(0, top, wave.width(), bottom - top),
            Qt.AlignmentFlag.AlignCenter,
            "Measuring mono loudness…",
        )
        return
    top += HEADER
    width = wave.width()
    height = bottom - top

    def y(db):
        return top + round(height * min(1, max(0, -db / 42)))

    p.save()
    p.setClipRect(0, top, width, height)
    first = max(0, math.floor(wave.start * HZ) - 1)
    last = min(len(levels.short), math.ceil((wave.start + wave.span) * HZ) + 1)
    # Each column shows the highest momentary reading it covers.
    p.setPen(QColor(99, 157, 191, 110))
    for x in range(width):
        i = int((wave.start + x / wave.scale) * HZ)
        j = max(i + 1, int((wave.start + (x + 1) / wave.scale) * HZ))
        value = max((v for v in levels.momentary[i:j] if v is not None), default=None)
        if value is not None:
            p.drawLine(x, y(value), x, bottom)

    p.fillRect(0, y(BAND[1]), width, y(BAND[0]) - y(BAND[1]), QColor(38, 190, 126, 86))
    for db in (0, -12, -24, -36):
        p.setPen(QColor(190, 211, 231, 52))
        p.drawLine(0, y(db), width, y(db))
    if levels.active_mean is not None:
        p.setPen(QPen(QColor("#ffeda4"), 1, Qt.PenStyle.DashLine))
        p.drawLine(0, y(levels.active_mean), width, y(levels.active_mean))
    for start, end, kind in levels.flags:
        if end < wave.start or start > wave.start + wave.span:
            continue
        left = max(0, wave.x_at(start))
        w = max(2, min(width, wave.x_at(end)) - left)
        color = QColor(COLORS[kind])
        p.fillRect(left, top, w, 4, color)
        color.setAlpha(50)
        p.fillRect(left, top + 4, w, height - 4, color)
    p.setRenderHint(p.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#79e4ff"), 2))
    prev = None
    for i in range(first, last):
        value = levels.short[i]
        if value is None:
            prev = None
            continue
        point = QPointF(wave.x_at(i / HZ), y(value))
        if prev is not None:
            p.drawLine(prev, point)
        prev = point
    # Keep the time axis shared with the regular waveform and every overlay.
    for db in (0, -12, -24, -36):
        h = p.fontMetrics().height()
        rect = QRect(0, max(top, y(db) - h // 2), 32, h)
        p.fillRect(rect, QColor(18, 25, 34, 204))
        p.setPen(QColor("#cfdee8"))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, str(db))
    p.restore()


def describe_levels(levels, position):
    m, s = levels.at(position)
    lines = [
        f"Mono LUFS    Blue fill · 400 ms  {number(m)}    Cyan line · 3 s  {number(s)}",
        f"Whole clip  {number(levels.integrated)}    Gold dashes · active average  {number(levels.active_mean)}",
        f"Green band · middle 90% of approved active 3 s readings  {BAND[0]} to {BAND[1]}",
    ]
    for start, end, kind in levels.flags:
        if start <= position < end:
            lines.append(f"{kind} passage   {start:.1f}–{end:.1f}s")
            break
    return lines

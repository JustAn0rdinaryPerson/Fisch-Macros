"""Hand-drawn sea life: seabed, seaweed, coral, starfish, fish and bubbles.

Everything is drawn with simple vector shapes (no image files), sits behind
the page content at reduced opacity, and disappears when "Reduce
decorations" is on. The fish swim slowly and stop while the macro runs.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from fisch_macro.ui.theme import Palette


def _pen(color: str, width: float = 4.0) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def seaweed(p: QPainter, x: float, base: float, height: float, color: str) -> None:
    path = QPainterPath(QPointF(x, base))
    path.cubicTo(x - 8, base - height * 0.33, x + 8, base - height * 0.66, x, base - height)
    p.setPen(_pen(color))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)


def coral(p: QPainter, x: float, base: float, color: str, scale: float = 1.0) -> None:
    s = scale
    p.setPen(_pen(color, 4 * s))
    p.setBrush(Qt.NoBrush)
    lines = [((0, 0), (0, -26)), ((0, -12), (-10, -24)), ((-10, -24), (-10, -32)),
             ((0, -18), (10, -28)), ((10, -28), (10, -36)), ((-10, -24), (-16, -30))]
    for (x1, y1), (x2, y2) in lines:
        p.drawLine(QPointF(x + x1 * s, base + y1 * s), QPointF(x + x2 * s, base + y2 * s))


def sea_fan(p: QPainter, x: float, base: float, color: str) -> None:
    path = QPainterPath(QPointF(x, base))
    path.lineTo(x - 14, base - 22)
    path.quadTo(x, base - 34, x + 14, base - 22)
    path.closeSubpath()
    c = QColor(color)
    c.setAlphaF(0.85)
    p.setPen(Qt.NoPen)
    p.setBrush(c)
    p.drawPath(path)


def starfish(p: QPainter, cx: float, cy: float, color: str, r: float = 6.0) -> None:
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        rad = r if i % 2 == 0 else r * 0.45
        pts.append(QPointF(cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawPolygon(QPolygonF(pts))


def fish(p: QPainter, x: float, y: float, color: str, scale: float = 1.0, facing_left: bool = True,
         eye: str = "#032033") -> None:
    p.save()
    p.translate(x, y)
    p.scale(scale if facing_left else -scale, scale)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(-10, -5.5, 20, 11))
    p.drawPolygon(QPolygonF([QPointF(8, 0), QPointF(16, -6), QPointF(16, 6)]))
    p.setBrush(QColor(eye))
    p.drawEllipse(QPointF(-5, -1.5), 1.2, 1.2)
    p.restore()


def sand(p: QPainter, width: float, base_y: float, pal: Palette, bottom: float) -> None:
    for color, amp, offset in ((pal.sand, 4, 0), (pal.sand_dark, 2, 6)):
        path = QPainterPath(QPointF(0, base_y + offset))
        step = 120
        x = 0.0
        while x < width:
            path.quadTo(x + step / 4, base_y + offset - amp * 2, x + step / 2, base_y + offset)
            path.quadTo(x + step * 3 / 4, base_y + offset + amp, x + step, base_y + offset)
            x += step
        path.lineTo(width, bottom)
        path.lineTo(0, bottom)
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawPath(path)


def seabed(p: QPainter, width: float, bottom: float, pal: Palette, dense: bool = True) -> None:
    """Draws a seabed strip whose sand line sits 18 px above `bottom`."""
    base = bottom - 18
    pattern = [
        ("weed", 30, 48, pal.kelp), ("weed", 44, 34, pal.kelp_light), ("coral", 90, 0, pal.coral),
        ("fan", 140, 0, pal.pink), ("weed", 230, 40, pal.kelp), ("star", 270, 0, pal.coral),
        ("coral", 420, 0, pal.pink), ("weed", 470, 52, pal.kelp_light), ("weed", 484, 36, pal.kelp),
        ("fan", 600, 0, pal.coral), ("star", 660, 0, pal.sunfish), ("weed", 760, 46, pal.kelp),
        ("coral", 820, 0, pal.coral), ("weed", 870, 38, pal.kelp_light),
    ]
    if not dense:
        pattern = pattern[::2]
    offset = 0.0
    while offset < width:
        for kind, x, h, color in pattern:
            px = offset + x
            if px > width + 20:
                continue
            if kind == "weed":
                seaweed(p, px, base + 12, h, color)
            elif kind == "coral":
                coral(p, px, base + 8, color)
            elif kind == "fan":
                sea_fan(p, px, base + 8, color)
            elif kind == "star":
                starfish(p, px, base + 2, color)
        offset += 900
    sand(p, width, base, pal, bottom)


class SeaBackground(QWidget):
    """Page background: deep-water gradient, seabed, bubbles and a few swimming fish."""

    def __init__(self, pal: Palette, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.decorations = True
        self.animate = True
        self._fish = [
            {"x": 0.70, "y": 64, "color": "sunfish", "scale": 1.1, "speed": 0.00035, "phase": 0.0},
            {"x": 0.76, "y": 82, "color": "seafoam_text", "scale": 0.8, "speed": 0.00028, "phase": 1.3},
            {"x": 0.86, "y": 70, "color": "pink", "scale": 0.9, "speed": -0.0003, "phase": 2.1},
        ]
        self._t = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._step)
        self._timer.start()

    def set_palette(self, pal: Palette) -> None:
        self.pal = pal
        self.update()

    def set_decorations(self, on: bool) -> None:
        self.decorations = on
        self._sync_timer()
        self.update()

    def set_animate(self, on: bool) -> None:
        self.animate = on
        self._sync_timer()

    def _sync_timer(self) -> None:
        if self.decorations and self.animate:
            self._timer.start()
        else:
            self._timer.stop()

    def _step(self) -> None:
        if not self.isVisible():
            return
        self._t += 1
        for f in self._fish:
            f["x"] += f["speed"] * (-1)
            if f["x"] < -0.05:
                f["x"] = 1.05
            elif f["x"] > 1.05:
                f["x"] = -0.05
        self.update(QRectF(0, 40, self.width(), 70).toRect())

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0, QColor(self.pal.deep))
        grad.setColorAt(1, QColor(self.pal.deep_low))
        p.fillRect(self.rect(), QBrush(grad))
        if not self.decorations:
            return
        w, h = self.width(), self.height()
        p.setOpacity(0.8)
        seabed(p, w, h, self.pal)
        p.setOpacity(0.35)
        pen = QPen(QColor(self.pal.seafoam_text), 1.5)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        bx, by = w - 50, h - 100
        for dx, dy, r in ((22, 0, 9), (4, -30, 6), (28, -58, 4), (12, -84, 3)):
            p.drawEllipse(QPointF(bx + dx, by + dy), r, r)
        p.setOpacity(0.55)
        for f in self._fish:
            bob = math.sin(self._t / 18 + f["phase"]) * 3
            fish(p, f["x"] * w, f["y"] + bob - 20, getattr(self.pal, f["color"]), f["scale"],
                 facing_left=f["speed"] > 0)


class SidebarSeabed(QWidget):
    """Small seabed with one fish at the bottom of the sidebar."""

    def __init__(self, pal: Palette, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.setFixedHeight(92)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        sx = w / 170
        fish(p, 120 * sx, 16, self.pal.sunfish, 0.8, facing_left=False)
        seaweed(p, 18 * sx, h, 44, self.pal.kelp)
        seaweed(p, 30 * sx, h, 30, self.pal.kelp_light)
        coral(p, 70 * sx, h - 4, self.pal.coral)
        sea_fan(p, 112 * sx, h - 4, self.pal.pink)
        starfish(p, 95 * sx, h - 10, self.pal.coral)
        seaweed(p, 150 * sx, h, 38, self.pal.kelp_light)
        sand(p, w, h - 12, self.pal, h)


class WaveLine(QWidget):
    """The wavy divider under the top bar."""

    def __init__(self, pal: Palette, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.setFixedHeight(14)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(self.pal.deep))
        c = QColor(self.pal.seafoam)
        c.setAlphaF(0.5)
        p.setPen(QPen(c, 1.2))
        path = QPainterPath(QPointF(0, 9))
        x, step = 0.0, 50.0
        while x < self.width():
            path.quadTo(x + step / 4, 3, x + step / 2, 9)
            path.quadTo(x + step * 3 / 4, 15, x + step, 9)
            x += step
        p.drawPath(path)


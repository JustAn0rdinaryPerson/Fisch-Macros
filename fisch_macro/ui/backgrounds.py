"""The background picture behind each theme, all painted in code (no image files).

Each painter returns a QImage of the requested size. They are called once per
window size and theme; the result is kept as a picture, plus blurred copies that
the glass panels show through. A user picked image (Settings > Look and feel)
replaces the painted scene.
"""
from __future__ import annotations

import math
import random
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QImage, QImageReader, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF,
    QRadialGradient,
)

from fisch_macro.ui.theme import Palette

IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
MAX_IMAGE_BYTES = 40 * 1024 * 1024


# ---------------------------------------------------------------- helpers
def rgba(color: str, a: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def to_array(img: QImage) -> np.ndarray:
    """A copy of the image as an h x w x 4 uint8 array (premultiplied RGBA)."""
    img = img.convertToFormat(QImage.Format_RGBA8888_Premultiplied)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    arr = np.frombuffer(img.constBits(), np.uint8, count=bpl * h).reshape(h, bpl)
    return arr[:, : w * 4].reshape(h, w, 4).copy()


def from_array(arr: np.ndarray) -> QImage:
    arr = np.ascontiguousarray(arr)
    h, w = arr.shape[:2]
    return QImage(arr.data, w, h, 4 * w, QImage.Format_RGBA8888_Premultiplied).copy()


def _saturate(arr: np.ndarray, amount: float) -> np.ndarray:
    gray = cv2.cvtColor(arr, cv2.COLOR_RGBA2GRAY)
    gray4 = cv2.merge([gray, gray, gray, arr[..., 3]])
    out = cv2.addWeighted(arr, amount, gray4, 1 - amount, 0)
    out[..., 3] = arr[..., 3]
    return np.minimum(out, arr[..., 3:4])   # stay valid premultiplied color


def blur_array(arr: np.ndarray, sigma: float, saturation: float = 1.0) -> np.ndarray:
    """Gaussian blur (big blurs run on a smaller copy so they stay fast), optionally more colorful."""
    h, w = arr.shape[:2]
    f = max(1, min(int(sigma // 4), 4))
    small = cv2.resize(arr, (max(1, w // f), max(1, h // f)), interpolation=cv2.INTER_AREA) if f > 1 else arr
    if sigma > 0.5:
        small = cv2.GaussianBlur(small, (0, 0), sigma / f, borderType=cv2.BORDER_REFLECT)
    if saturation != 1.0:
        small = _saturate(small, saturation)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR) if f > 1 else small


def blur(img: QImage, sigma: float, saturation: float = 1.0) -> QImage:
    """A blurred copy, optionally more colorful (glass makes what is behind it look richer)."""
    return from_array(blur_array(to_array(img), sigma, saturation))


def vertical(p: QPainter, rect: QRectF, stops: list[tuple[float, str]]) -> None:
    g = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    for t, c in stops:
        g.setColorAt(t, QColor(c))
    p.fillRect(rect, QBrush(g))


def glow(p: QPainter, c: QPointF, r: float, color: str, a: float) -> None:
    g = QRadialGradient(c, r)
    g.setColorAt(0, rgba(color, a))
    g.setColorAt(0.4, rgba(color, a * 0.35))
    g.setColorAt(1, rgba(color, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(g))
    p.drawEllipse(c, r, r)


def ridge(w: float, base: float, rough: float, rnd: random.Random, step: float = 40) -> list[QPointF]:
    """A jagged skyline from left to right around height `base`."""
    pts, x, y = [], -20.0, base
    while x <= w + 40:
        y = base - rnd.uniform(0, rough) if rnd.random() < 0.5 else base - rnd.uniform(0, rough * 0.4)
        pts.append(QPointF(x, y))
        x += rnd.uniform(step * 0.6, step * 1.4)
    return pts


def fill_below(p: QPainter, pts: list[QPointF], bottom: float, brush) -> None:
    poly = QPolygonF([QPointF(pts[0].x(), bottom), *pts, QPointF(pts[-1].x(), bottom)])
    p.setPen(Qt.NoPen)
    p.setBrush(brush)
    p.drawPolygon(poly)


def new_image(w: int, h: int) -> tuple[QImage, QPainter]:
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    return img, p


# --------------------------------------------------------------- aurora
def paint_aurora(w: int, h: int, pal: Palette) -> QImage:
    """Northern lights over snowy peaks, mirrored in a still lake."""
    rnd = random.Random(11)
    horizon = h * 0.64
    img, p = new_image(w, h)
    vertical(p, QRectF(0, 0, w, horizon), [(0, pal.water_top), (0.55, pal.water_mid), (1, pal.water_low)])

    # stars
    p.setPen(Qt.NoPen)
    for _ in range(int(w * h / 2600)):
        x, y = rnd.uniform(0, w), rnd.uniform(0, horizon * 0.95)
        a = rnd.uniform(0.15, 0.85) * (1 - y / horizon * 0.6)
        r = rnd.choice((0.6, 0.8, 1.0, 1.0, 1.4))
        p.setBrush(rgba("#FFFFFF", a))
        p.drawEllipse(QPointF(x, y), r, r)
    for _ in range(6):
        glow(p, QPointF(rnd.uniform(0, w), rnd.uniform(0, horizon * 0.5)), 7, "#DDEBFF", 0.5)

    # aurora curtains: soft vertical strokes along wavy lines, bright at the bottom edge
    sky, sp = new_image(w, int(horizon))
    sp.setCompositionMode(QPainter.CompositionMode_Plus)
    bands = [
        (0.42, 0.10, pal.seafoam, "#8A7CFF", 0.55, 1.3),
        (0.30, 0.08, "#5CFFB0", "#3FD3FF", 0.42, 2.1),
        (0.55, 0.06, "#7DFFCF", "#C08BFF", 0.30, 0.8),
    ]
    for base, amp, low, top, strength, freq in bands:
        phase = rnd.uniform(0, 6.28)
        step = 2.0
        x = 0.0
        while x < w:
            t = x / w
            y = horizon * (base + amp * math.sin(t * math.pi * freq * 2 + phase)
                           + amp * 0.4 * math.sin(t * math.pi * freq * 5.3 + phase * 1.7))
            length = horizon * (0.18 + 0.16 * (0.5 + 0.5 * math.sin(t * 17 + phase)))
            flicker = 0.55 + 0.45 * math.sin(t * 61 + phase * 3) ** 2
            g = QLinearGradient(QPointF(x, y - length), QPointF(x, y + 6))
            g.setColorAt(0, rgba(top, 0))
            g.setColorAt(0.55, rgba(top, 0.10 * strength * flicker))
            g.setColorAt(0.88, rgba(low, 0.55 * strength * flicker))
            g.setColorAt(1, rgba(low, 0))
            sp.setPen(QPen(QBrush(g), step + 0.6))
            sp.drawLine(QPointF(x, y - length), QPointF(x, y + 6))
            x += step
    sp.end()
    sky = blur(sky, max(2.0, w / 500))
    p.setCompositionMode(QPainter.CompositionMode_Plus)
    p.drawImage(0, 0, sky)
    p.setCompositionMode(QPainter.CompositionMode_SourceOver)

    # far and near mountains with snow caps
    for layer, (base, rough, col, snow) in enumerate((
        (horizon - h * 0.04, h * 0.16, "#1A3350", 0.35), (horizon + 2, h * 0.10, "#0C1C2E", 0.18),
    )):
        pts = ridge(w, base, rough, rnd, step=70 if layer == 0 else 46)
        fill_below(p, pts, horizon + 4, QColor(col))
        p.setPen(QPen(rgba("#E6F4FF", snow), 1.4))
        for a, b in zip(pts, pts[1:]):
            if min(a.y(), b.y()) < base - rough * 0.55:
                p.drawLine(a, b)

    # pine trees on the shore
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#06111D"))
    x = -10.0
    while x < w + 10:
        th = rnd.uniform(h * 0.025, h * 0.06)
        tw = th * 0.38
        p.drawPolygon(QPolygonF([QPointF(x, horizon + 3), QPointF(x + tw / 2, horizon + 3 - th),
                                 QPointF(x + tw, horizon + 3)]))
        x += rnd.uniform(tw * 0.5, tw * 2.8) if rnd.random() < 0.8 else rnd.uniform(40, 160)
    p.end()

    # the lake mirrors everything above the shoreline
    top = img.copy(0, 0, w, int(horizon) + 3)
    mirror = blur(top.flipped(Qt.Vertical), 2.5)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    lake = QRectF(0, horizon + 3, w, h - horizon - 3)
    p.fillRect(lake, QColor(pal.water_floor))
    p.setOpacity(0.55)
    p.drawImage(QPointF(0, horizon + 3), mirror)
    p.setOpacity(1)
    vertical(p, lake, [(0, rgba(pal.water_floor, 0.1).name(QColor.HexArgb)),
                       (1, rgba(pal.water_floor, 0.95).name(QColor.HexArgb))])
    p.setPen(Qt.NoPen)
    for _ in range(60):   # ripples
        y = rnd.uniform(horizon + 8, h)
        x = rnd.uniform(0, w)
        p.setBrush(rgba("#FFFFFF", rnd.uniform(0.03, 0.08)))
        p.drawRoundedRect(QRectF(x, y, rnd.uniform(30, 140), 1.2), 0.6, 0.6)
    p.end()
    return img


# --------------------------------------------------------------- sunset
def paint_sunset(w: int, h: int, pal: Palette) -> QImage:
    """Golden hour over the sea: a low sun, glowing clouds, islands and a little fishing pier."""
    rnd = random.Random(5)
    horizon = h * 0.60
    img, p = new_image(w, h)
    vertical(p, QRectF(0, 0, w, horizon),
             [(0, pal.water_top), (0.45, pal.water_mid), (0.82, pal.water_low), (1, "#FFC98A")])
    sun = QPointF(w * 0.64, horizon - h * 0.07)
    glow(p, sun, max(w, h) * 0.45, "#FFD29A", 0.45)
    glow(p, sun, h * 0.16, "#FFF1C9", 0.75)
    p.setBrush(QColor("#FFF4D6"))
    p.drawEllipse(sun, h * 0.055, h * 0.055)

    # long soft clouds lit from below
    clouds, cp = new_image(w, int(horizon))
    for _ in range(14):
        cy = rnd.uniform(0.08, 0.78) * horizon
        cx = rnd.uniform(-0.1, 1.0) * w
        cw, ch = rnd.uniform(0.18, 0.45) * w, rnd.uniform(0.012, 0.035) * h
        g = QLinearGradient(QPointF(0, cy - ch), QPointF(0, cy + ch))
        warm = 1 - cy / horizon
        g.setColorAt(0, rgba("#5A2F6E", 0.35 + 0.2 * warm))
        g.setColorAt(1, rgba("#FFB07A", 0.55))
        cp.setPen(Qt.NoPen)
        cp.setBrush(QBrush(g))
        for k in range(4):
            cp.drawEllipse(QRectF(cx + k * cw * 0.2, cy - ch + rnd.uniform(-ch, ch) * 0.4, cw * 0.55, ch * 2))
    cp.end()
    p.drawImage(0, 0, blur(clouds, max(3.0, w / 260)))

    # islands on the horizon
    for x0, x1, height, col in ((-0.05, 0.22, 0.05, "#4A2348"), (0.12, 0.30, 0.03, "#3A1C40"),
                                (0.80, 1.05, 0.035, "#4A2348")):
        path = QPainterPath(QPointF(x0 * w, horizon + 1))
        path.cubicTo(QPointF((x0 + (x1 - x0) * 0.3) * w, horizon - h * height),
                     QPointF((x0 + (x1 - x0) * 0.6) * w, horizon - h * height * 1.2),
                     QPointF(x1 * w, horizon + 1))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(col))
        p.drawPath(path)

    # sea with a glittering path under the sun
    sea = QRectF(0, horizon, w, h - horizon)
    vertical(p, sea, [(0, "#C9667A"), (0.25, "#6A2F5E"), (1, pal.water_floor)])
    for i in range(int(h * 0.9)):
        y = horizon + 2 + (h - horizon) * (rnd.random() ** 1.6)
        depth = (y - horizon) / (h - horizon)
        spread = w * (0.03 + 0.20 * depth)
        x = sun.x() + rnd.gauss(0, spread * 0.5)
        length = rnd.uniform(6, 30) * (0.6 + depth * 1.6)
        a = rnd.uniform(0.25, 0.8) * (1 - depth * 0.55) * math.exp(-((x - sun.x()) / (spread + 1)) ** 2)
        p.setBrush(rgba("#FFE3A6", a))
        p.drawRoundedRect(QRectF(x - length / 2, y, length, 1.3 + depth * 1.5), 1, 1)
    for _ in range(int(w / 6)):   # gentle wave lines
        y = horizon + (h - horizon) * rnd.random() ** 1.3
        x = rnd.uniform(0, w)
        p.setBrush(rgba("#2A1636", rnd.uniform(0.08, 0.22)))
        p.drawRoundedRect(QRectF(x, y, rnd.uniform(20, 90), 1.5), 1, 1)

    # a little fishing pier on the right, and a boat far away
    deck_y = horizon + (h - horizon) * 0.42
    p.setBrush(QColor("#1E0E22"))
    p.drawRect(QRectF(w * 0.74, deck_y, w * 0.30, h * 0.018))
    for i in range(7):
        px = w * 0.75 + i * w * 0.042
        p.drawRect(QRectF(px, deck_y, w * 0.006, h - deck_y))
    p.drawRect(QRectF(w * 0.80, deck_y - h * 0.09, w * 0.004, h * 0.09))   # lamp post
    glow(p, QPointF(w * 0.802, deck_y - h * 0.092), h * 0.03, "#FFD27A", 0.8)
    p.setBrush(QColor("#1E0E22"))
    boat = QPointF(w * 0.30, horizon + h * 0.03)
    hull = QPainterPath(QPointF(boat.x() - 26, boat.y()))
    hull.lineTo(boat.x() + 26, boat.y())
    hull.lineTo(boat.x() + 18, boat.y() + 7)
    hull.lineTo(boat.x() - 20, boat.y() + 7)
    hull.closeSubpath()
    p.drawPath(hull)
    p.drawRect(QRectF(boat.x() - 6, boat.y() - 12, 12, 12))
    p.setPen(QPen(QColor("#1E0E22"), 1.2))
    p.drawLine(QPointF(boat.x() + 10, boat.y() - 2), QPointF(boat.x() + 46, boat.y() - 34))   # fishing rod

    # birds
    p.setPen(QPen(rgba("#2A1636", 0.7), 1.6))
    for _ in range(7):
        bx, by, s = rnd.uniform(0.15, 0.6) * w, rnd.uniform(0.12, 0.4) * h, rnd.uniform(4, 8)
        path = QPainterPath(QPointF(bx - s, by - s * 0.4))
        path.quadTo(bx - s * 0.4, by - s * 0.7, bx, by)
        path.quadTo(bx + s * 0.4, by - s * 0.7, bx + s, by - s * 0.4)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    p.end()
    return img


# ---------------------------------------------------------------- abyss
def jellyfish(p: QPainter, c: QPointF, r: float, color: str, rnd: random.Random) -> None:
    glow(p, c, r * 3.2, color, 0.30)
    bell = QPainterPath(QPointF(c.x() - r, c.y()))
    bell.cubicTo(QPointF(c.x() - r, c.y() - r * 1.35), QPointF(c.x() + r, c.y() - r * 1.35), QPointF(c.x() + r, c.y()))
    for i in range(6):   # scalloped rim
        x0 = c.x() + r - i * r / 3
        bell.quadTo(QPointF(x0 - r / 6, c.y() + r * 0.18), QPointF(x0 - r / 3, c.y()))
    g = QRadialGradient(QPointF(c.x(), c.y() - r * 0.6), r * 1.3)
    g.setColorAt(0, rgba("#FFFFFF", 0.75))
    g.setColorAt(0.35, rgba(color, 0.65))
    g.setColorAt(1, rgba(color, 0.15))
    p.setPen(QPen(rgba(color, 0.9), max(1.0, r / 14)))
    p.setBrush(QBrush(g))
    p.drawPath(bell)
    for i in range(7):
        x = c.x() - r * 0.8 + i * r * 0.27
        length = r * rnd.uniform(2.2, 4.0)
        path = QPainterPath(QPointF(x, c.y() + 2))
        wob = r * 0.25
        path.cubicTo(QPointF(x + wob, c.y() + length * 0.33), QPointF(x - wob, c.y() + length * 0.66),
                     QPointF(x + wob * 0.5, c.y() + length))
        lg = QLinearGradient(QPointF(x, c.y()), QPointF(x, c.y() + length))
        lg.setColorAt(0, rgba(color, 0.8))
        lg.setColorAt(1, rgba(color, 0))
        p.setPen(QPen(QBrush(lg), max(0.8, r / 18)))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)


def paint_abyss(w: int, h: int, pal: Palette) -> QImage:
    """The deep trench at night: glowing jellyfish, drifting light and a glowing reef."""
    rnd = random.Random(21)
    img, p = new_image(w, h)
    vertical(p, QRectF(0, 0, w, h), [(0, pal.water_top), (0.4, pal.water_mid), (0.8, pal.water_low),
                                     (1, pal.water_floor)])
    glow(p, QPointF(w * 0.5, -h * 0.2), h * 0.9, "#3C5BA8", 0.25)

    # faint distant particles
    p.setPen(Qt.NoPen)
    for _ in range(int(w * h / 1800)):
        p.setBrush(rgba(rnd.choice(("#7DF9FF", "#C08BFF", "#FFFFFF")), rnd.uniform(0.05, 0.35)))
        r = rnd.uniform(0.5, 1.3)
        p.drawEllipse(QPointF(rnd.uniform(0, w), rnd.uniform(0, h)), r, r)

    p.setCompositionMode(QPainter.CompositionMode_Plus)
    for _ in range(18):
        glow(p, QPointF(rnd.uniform(0, w), rnd.uniform(0, h * 0.85)), rnd.uniform(4, 10),
             rnd.choice(("#7DF9FF", "#C08BFF", "#FF7AD9")), rnd.uniform(0.4, 0.8))
    jellies = [(0.12, 0.30, 0.055, pal.seafoam), (0.88, 0.50, 0.06, "#7DF9FF"), (0.62, 0.66, 0.035, pal.pink),
               (0.33, 0.72, 0.028, "#7DF9FF"), (0.45, 0.36, 0.022, pal.seafoam), (0.96, 0.12, 0.025, pal.seafoam)]
    for x, y, r, color in jellies:
        jellyfish(p, QPointF(x * w, y * h), r * min(w, h * 1.6), color, rnd)
    p.setCompositionMode(QPainter.CompositionMode_SourceOver)

    # the reef floor with glowing anemones
    pts = ridge(w, h * 0.92, h * 0.08, rnd, step=60)
    fill_below(p, pts, h + 2, QColor("#03071A"))
    p.setCompositionMode(QPainter.CompositionMode_Plus)
    for _ in range(max(6, w // 70)):
        x = rnd.uniform(0, w)
        base = h * rnd.uniform(0.90, 0.99)
        color = rnd.choice((pal.kelp_light, pal.seafoam, pal.pink))
        for k in range(rnd.randint(4, 8)):
            ang = math.radians(rnd.uniform(-60, 60))
            length = rnd.uniform(10, 34)
            tip = QPointF(x + math.sin(ang) * length, base - math.cos(ang) * length)
            p.setPen(QPen(rgba(color, 0.55), 1.6))
            p.drawLine(QPointF(x, base), tip)
            glow(p, tip, 4, color, 0.9)
    p.setCompositionMode(QPainter.CompositionMode_SourceOver)
    p.end()
    return img


# ---------------------------------------------------------------- pearl
def paint_pearl(w: int, h: int, pal: Palette) -> QImage:
    """A soft, light, Apple-wallpaper style mix of pastel color and silky waves."""
    rnd = random.Random(2)
    img, p = new_image(w, h)
    vertical(p, QRectF(0, 0, w, h), [(0, pal.water_top), (0.5, pal.water_mid), (1, pal.water_low)])
    blobs = [(0.15, 0.20, 0.55, "#FFC9DE"), (0.85, 0.15, 0.50, "#C9D2FF"), (0.60, 0.70, 0.60, "#BDEBF2"),
             (0.10, 0.90, 0.45, "#FFE2C4"), (0.45, 0.35, 0.35, "#E5D4FF"), (0.95, 0.85, 0.40, "#C8F2DE")]
    for x, y, r, color in blobs:
        glow(p, QPointF(x * w, y * h), r * max(w, h), color, 0.95)
    p.end()
    img = blur(img, max(w, h) / 30)

    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    silk, sp = new_image(w, h)
    sp.setPen(Qt.NoPen)
    folds = [(0.30, 0.16, -0.30, 0.22, "#FFFFFF", 0.55), (0.52, 0.12, 0.25, -0.18, "#B9B6FF", 0.30),
             (0.68, 0.14, -0.20, 0.26, "#FFFFFF", 0.45), (0.86, 0.10, 0.18, -0.12, "#9FE3F0", 0.30)]
    for y0, thick, bend1, bend2, color, a in folds:
        top = QPainterPath(QPointF(-40, h * y0))
        top.cubicTo(QPointF(w * 0.35, h * (y0 + bend1)), QPointF(w * 0.65, h * (y0 + bend2)),
                    QPointF(w + 40, h * (y0 - 0.08)))
        band = QPainterPath(top)
        band.lineTo(w + 40, h * (y0 - 0.08 + thick))
        band.cubicTo(QPointF(w * 0.65, h * (y0 + bend2 + thick * 0.6)), QPointF(w * 0.35, h * (y0 + bend1 + thick)),
                     QPointF(-40, h * (y0 + thick)))
        band.closeSubpath()
        g = QLinearGradient(QPointF(0, h * (y0 - 0.1)), QPointF(0, h * (y0 + thick + 0.1)))
        g.setColorAt(0, rgba(color, 0))
        g.setColorAt(0.45, rgba(color, a))
        g.setColorAt(0.6, rgba(color, a * 0.6))
        g.setColorAt(1, rgba(color, 0))
        sp.setBrush(QBrush(g))
        sp.drawPath(band)
        sp.setBrush(Qt.NoBrush)
        sp.setPen(QPen(rgba("#FFFFFF", 0.6), 2.0))   # bright fold edge
        sp.drawPath(top)
        sp.setPen(Qt.NoPen)
    sp.end()
    p.drawImage(0, 0, blur(silk, max(4.0, w / 180)))
    p.setPen(Qt.NoPen)
    for _ in range(int(w * h / 9000)):   # fine grain so it doesn't look flat
        p.setBrush(rgba("#FFFFFF", rnd.uniform(0.1, 0.4)))
        p.drawEllipse(QPointF(rnd.uniform(0, w), rnd.uniform(0, h)), 0.7, 0.7)
    p.end()
    return img


# ------------------------------------------------------------ retrowave
def _perspective_grid(p: QPainter, w: float, h: float, horizon: float, vx: float, fan: str, rows: str,
                      spread: float, a_fan: float, a_rows: float, growth: float = 1.3) -> None:
    """A floor grid running off to a vanishing point on the horizon."""
    n = int(spread * 1.6) + 4
    for i in range(-n, n + 1):
        x_far = vx + i * w * 0.0048
        x_near = vx + i * w * 0.07
        a = a_fan * max(0.25, 1 - abs(i) / (n * 1.4))
        p.setPen(QPen(rgba(fan, a), max(1.0, h / 700)))
        p.drawLine(QPointF(x_far, horizon), QPointF(x_near, h))
    y, step = horizon, max(3.0, h * 0.007)
    while y < h:
        y += step
        step *= growth
        p.setPen(QPen(rgba(rows, a_rows), max(1.0, h / 700)))
        p.drawLine(QPointF(0, y), QPointF(w, y))


def paint_retrowave(w: int, h: int, pal: Palette) -> QImage:
    """A neon sunset: a striped sun, wireframe mountains and a glowing grid floor."""
    rnd = random.Random(3)
    horizon = h * 0.58
    img, p = new_image(w, h)
    vertical(p, QRectF(0, 0, w, horizon), [(0, "#0D0221"), (0.45, "#2A0A4A"), (0.8, "#7A1E6C"), (1, "#E0457B")])
    p.setPen(Qt.NoPen)
    for _ in range(int(w * h / 5000)):
        y = rnd.uniform(0, horizon * 0.6)
        p.setBrush(rgba("#FFFFFF", rnd.uniform(0.25, 0.9) * (1 - y / horizon)))
        r = rnd.choice((0.7, 0.9, 1.2))
        p.drawEllipse(QPointF(rnd.uniform(0, w), y), r, r)

    # the sun, cut by stripes that get thicker towards the horizon
    sun, r = QPointF(w * 0.6, horizon - h * 0.025), h * 0.23
    glow(p, sun, r * 2.2, "#FF5FA2", 0.5)
    disc = QPainterPath()
    disc.addEllipse(sun, r, r)
    p.save()
    p.setClipPath(disc)
    g = QLinearGradient(QPointF(0, sun.y() - r), QPointF(0, sun.y() + r))
    g.setColorAt(0, QColor("#FFE66D"))
    g.setColorAt(0.5, QColor("#FF8C42"))
    g.setColorAt(1, QColor("#FF2E88"))
    p.fillRect(QRectF(sun.x() - r, sun.y() - r, 2 * r, 2 * r), QBrush(g))
    for i in range(8):
        y = sun.y() - r * 0.18 + i * r * 0.12
        p.fillRect(QRectF(sun.x() - r, y, 2 * r, 1.5 + i * r * 0.012), QColor("#7A1E6C"))
    p.restore()

    # wireframe mountains on both sides
    for pts, edge in (([(0, 1.0), (0, 0.8), (0.07, 0.7), (0.13, 0.79), (0.2, 0.64), (0.28, 0.77), (0.34, 0.72),
                        (0.41, 1.0)], pal.seafoam),
                      ([(0.77, 1.0), (0.83, 0.74), (0.88, 0.81), (0.93, 0.66), (1.0, 0.77), (1.0, 1.0)], pal.kelp)):
        poly = QPolygonF([QPointF(x * w, horizon * y) for x, y in pts])
        p.setBrush(QColor("#1B0533"))
        p.setPen(QPen(rgba(edge, 0.9), 1.5))
        p.drawPolygon(poly)

    vertical(p, QRectF(0, horizon, w, h - horizon), [(0, "#1A0433"), (1, "#05010D")])
    glow(p, QPointF(sun.x(), horizon), w * 0.45, "#FF3EA5", 0.25)
    _perspective_grid(p, w, h, horizon, sun.x(), pal.seafoam, pal.kelp, 24, 0.6, 0.45)
    p.setPen(QPen(QColor(pal.seafoam), 2.5))
    p.drawLine(QPointF(0, horizon), QPointF(w, horizon))
    p.end()
    return img


# ----------------------------------------------------------------- grid
def _light_trail(p: QPainter, path: QPainterPath, color: str) -> None:
    for width, a, c in ((22, 0.10, color), (8, 0.35, color), (2.2, 1.0, "#FFFFFF")):
        p.setPen(QPen(rgba(c, a), width, Qt.SolidLine, Qt.RoundCap))
        p.drawPath(path)


def paint_grid(w: int, h: int, pal: Palette) -> QImage:
    """A digital world: a glowing ring in the sky, a skyline of light and two racing light trails."""
    rnd = random.Random(11)
    horizon = h * 0.52
    cyan, orange = pal.seafoam, pal.coral
    img, p = new_image(w, h)
    vertical(p, QRectF(0, 0, w, horizon), [(0, "#000208"), (1, "#05203A")])
    p.setPen(Qt.NoPen)
    for _ in range(int(w * h / 9000)):
        p.setBrush(rgba("#BFF9FF", rnd.uniform(0.15, 0.6)))
        p.drawEllipse(QPointF(rnd.uniform(0, w), rnd.uniform(0, horizon * 0.7)), 0.9, 0.9)

    # the ring of light
    c, r = QPointF(w * 0.5, horizon * 0.58), h * 0.25
    glow(p, c, r * 1.25, cyan, 0.12)
    p.setBrush(Qt.NoBrush)
    for width, a, rr in ((30, 0.06, r), (10, 0.18, r), (2.2, 1.0, r), (1, 0.35, r * 0.83), (1, 0.2, r * 0.68)):
        p.setPen(QPen(rgba(cyan, a), width))
        p.drawEllipse(c, rr, rr)

    # the floor
    vertical(p, QRectF(0, horizon, w, h - horizon), [(0, "#062440"), (1, "#000206")])
    _perspective_grid(p, w, h, horizon, w * 0.5, cyan, cyan, 34, 0.42, 0.3, 1.22)
    glow(p, QPointF(w * 0.5, horizon), w * 0.55, cyan, 0.35)

    # a skyline drawn in lines of light
    x = -10.0
    while x < w + 10:
        bw, bh = rnd.uniform(0.02, 0.06) * w, rnd.uniform(0.03, 0.17) * h
        rect = QRectF(x, horizon - bh, bw, bh)
        p.setBrush(QColor("#020A16"))
        p.setPen(QPen(rgba(cyan, rnd.uniform(0.18, 0.5)), 1))
        p.drawRect(rect)
        if rnd.random() > 0.6:
            p.fillRect(QRectF(x + 4, horizon - bh + 6, bw - 8, 1.5), rgba(cyan, 0.7))
        x += bw + 2 + rnd.uniform(0, 8)
    p.setPen(QPen(QColor("#CFFCFF"), 2))
    p.drawLine(QPointF(0, horizon), QPointF(w, horizon))

    left = QPainterPath(QPointF(-0.03 * w, h * 0.98))
    left.cubicTo(QPointF(0.23 * w, h * 0.85), QPointF(0.4 * w, h * 0.64), QPointF(0.47 * w, horizon + 4))
    right = QPainterPath(QPointF(1.03 * w, h * 0.93))
    right.cubicTo(QPointF(0.78 * w, h * 0.8), QPointF(0.6 * w, h * 0.64), QPointF(0.54 * w, horizon + 4))
    _light_trail(p, left, cyan)
    _light_trail(p, right, orange)
    p.end()
    return img


# ------------------------------------------------------------ neon rain
def paint_neon_rain(w: int, h: int, pal: Palette) -> QImage:
    """A cyberpunk city at night: lit windows, neon signs, rain and a wet street."""
    rnd = random.Random(23)
    yellow, cyan, magenta = pal.seafoam, pal.kelp, pal.coral
    street = h * 0.9
    img, p = new_image(w, h)
    vertical(p, QRectF(0, 0, w, h), [(0, "#05040C"), (0.55, "#1A0D33"), (1, "#3A1240")])
    glow(p, QPointF(w * 0.6, h * 0.5), w * 0.55, magenta, 0.22)

    p.setPen(Qt.NoPen)
    x = -10.0
    while x < w + 10:   # far towers
        bw, bh = rnd.uniform(0.03, 0.06) * w, rnd.uniform(0.22, 0.55) * h
        p.fillRect(QRectF(x, street - bh, bw, bh), QColor("#141029"))
        x += bw + 4
    x = -20.0
    while x < w + 20:   # near towers with windows and signs
        bw, bh = rnd.uniform(0.055, 0.14) * w, rnd.uniform(0.32, 0.8) * h
        top = street - bh
        p.fillRect(QRectF(x, top, bw, bh + 2), QColor("#08060F"))
        wy = top + 14
        while wy < street - 10:
            wx = x + 8
            while wx < x + bw - 10:
                roll = rnd.random()
                if roll < 0.22:
                    color = "#FFD36B" if roll < 0.12 else cyan if roll < 0.18 else magenta
                    p.fillRect(QRectF(wx, wy, 6, 8), rgba(color, rnd.uniform(0.35, 0.85)))
                wx += 13
            wy += 16
        if rnd.random() > 0.55:
            color = rnd.choice((magenta, cyan, yellow))
            sign = QRectF(x + bw * 0.3, top + rnd.uniform(0.05, 0.25) * bh, max(10.0, w * 0.012), h * 0.09)
            p.setBrush(Qt.NoBrush)
            for width, a in ((10, 0.18), (2.5, 1.0)):
                p.setPen(QPen(rgba(color, a), width))
                p.drawRoundedRect(sign, 2, 2)
            p.setPen(Qt.NoPen)
        x += bw + 6 + rnd.uniform(0, 20)

    # wet street with colored reflections
    vertical(p, QRectF(0, street, w, h - street), [(0, "#110B1E"), (1, "#030208")])
    p.setPen(QPen(rgba(cyan, 0.5), 1.5))
    p.drawLine(QPointF(0, street), QPointF(w, street))
    p.setPen(Qt.NoPen)
    for _ in range(max(10, w // 30)):
        color = rnd.choice((magenta, cyan, yellow, "#FFD36B"))
        p.fillRect(QRectF(rnd.uniform(0, w), street + rnd.uniform(2, 10), rnd.uniform(3, 9), rnd.uniform(0.02, 0.07) * h),
                   rgba(color, rnd.uniform(0.12, 0.35)))
    for _ in range(int(w * h / 3500)):   # rain
        x, y, length = rnd.uniform(0, w * 1.08), rnd.uniform(0, h), rnd.uniform(14, 36)
        p.setPen(QPen(rgba("#A8D8FF", rnd.uniform(0.1, 0.32)), 1))
        p.drawLine(QPointF(x, y), QPointF(x - length * 0.3, y + length))
    p.end()
    return img


# ---------------------------------------------------------------- magma
def paint_magma(w: int, h: int, pal: Palette) -> QImage:
    """A volcano at night: a glowing crater, a lava flow, cracked rock and floating embers."""
    rnd = random.Random(31)
    orange, gold = pal.seafoam, pal.sunfish
    ground = h * 0.72
    img, p = new_image(w, h)
    vertical(p, QRectF(0, 0, w, ground), [(0, "#0B0303"), (0.6, "#2A0A05"), (1, "#6A1A06")])
    p.setPen(Qt.NoPen)
    for _ in range(9):   # ash clouds
        p.setBrush(rgba("#1E0C09", rnd.uniform(0.5, 0.8)))
        p.drawEllipse(QPointF(rnd.uniform(0.5, 1.0) * w, rnd.uniform(0.07, 0.25) * h),
                      rnd.uniform(0.09, 0.22) * w, rnd.uniform(0.035, 0.06) * h)
    crater = QPointF(w * 0.755, h * 0.31)
    glow(p, crater, h * 0.22, "#FF8A1F", 0.7)
    p.setBrush(QColor("#120605"))
    p.drawPolygon(QPolygonF([QPointF(w * 0.33, ground), QPointF(w * 0.55, h * 0.51), QPointF(w * 0.69, h * 0.33),
                             QPointF(w * 0.72, crater.y()), QPointF(w * 0.79, crater.y()), QPointF(w * 0.83, h * 0.34),
                             QPointF(w * 0.94, h * 0.49), QPointF(w * 1.05, ground)]))
    p.setBrush(QColor("#0E0504"))
    p.drawPolygon(QPolygonF([QPointF(0, ground), QPointF(0, h * 0.57), QPointF(w * 0.11, h * 0.52),
                             QPointF(w * 0.23, h * 0.58), QPointF(w * 0.37, ground)]))
    lava = QPainterPath(crater)
    lava.cubicTo(QPointF(w * 0.74, h * 0.42), QPointF(w * 0.7, h * 0.48), QPointF(w * 0.68, h * 0.55))
    lava.cubicTo(QPointF(w * 0.65, h * 0.62), QPointF(w * 0.62, h * 0.67), QPointF(w * 0.59, ground))
    p.setBrush(Qt.NoBrush)
    for width, a, color in ((26, 0.3, "#FF4A1A"), (9, 1.0, orange), (3, 1.0, "#FFE08A")):
        p.setPen(QPen(rgba(color, a), width, Qt.SolidLine, Qt.RoundCap))
        p.drawPath(lava)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#FFB347"))
    p.drawEllipse(crater, w * 0.033, h * 0.01)

    vertical(p, QRectF(0, ground - 2, w, h - ground + 2), [(0, "#1A0806"), (1, "#070202")])
    p.setBrush(Qt.NoBrush)
    for _ in range(9):   # glowing cracks
        x, y = rnd.uniform(0, w), rnd.uniform(ground + 10, h)
        crack = QPainterPath(QPointF(x, y))
        for _ in range(6):
            x += rnd.uniform(-0.055, 0.055) * w
            y += rnd.uniform(-0.03, 0.03) * h
            crack.lineTo(x, y)
        for width, a, color in ((12, 0.25, "#FF4A1A"), (3.5, 1.0, orange), (1.2, 1.0, "#FFE08A")):
            p.setPen(QPen(rgba(color, a), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(crack)
    p.setCompositionMode(QPainter.CompositionMode_Plus)
    for _ in range(int(w * h / 12000)):   # still embers (the moving ones are the motes)
        glow(p, QPointF(rnd.uniform(0, w), rnd.uniform(0, h * 0.85)), rnd.uniform(2, 6),
             rnd.choice((gold, "#FF8A3D")), rnd.uniform(0.5, 0.9))
    p.setCompositionMode(QPainter.CompositionMode_SourceOver)
    p.end()
    return img


# -------------------------------------------------------------- glacier
def paint_glacier(w: int, h: int, pal: Palette) -> QImage:
    """A bright polar morning: icy peaks, floating ice, falling snow and a faint aurora."""
    rnd = random.Random(41)
    shore = h * 0.63
    img, p = new_image(w, h)
    vertical(p, QRectF(0, 0, w, h), [(0, pal.water_top), (0.7, pal.water_mid), (1, "#F4FBFF")])
    p.setBrush(Qt.NoBrush)
    for y0, color, a in ((0.21, "#6EE7D2", 0.22), (0.29, "#A98BFF", 0.16)):
        band = QPainterPath(QPointF(-0.05 * w, y0 * h))
        band.cubicTo(QPointF(0.2 * w, (y0 - 0.13) * h), QPointF(0.4 * w, (y0 + 0.08) * h), QPointF(0.64 * w, (y0 - 0.07) * h))
        band.cubicTo(QPointF(0.8 * w, (y0 - 0.14) * h), QPointF(0.94 * w, (y0 - 0.06) * h), QPointF(1.05 * w, (y0 - 0.13) * h))
        for width, k in ((0.11, 0.4), (0.04, 1.0)):
            p.setPen(QPen(rgba(color, a * k), width * h, Qt.SolidLine, Qt.RoundCap))
            p.drawPath(band)

    peaks = [(0, 0.46), (0.09, 0.37), (0.16, 0.43), (0.26, 0.29), (0.35, 0.4), (0.44, 0.34), (0.55, 0.46),
             (0.64, 0.32), (0.73, 0.4), (0.83, 0.27), (0.92, 0.39), (1.0, 0.34)]
    g = QLinearGradient(QPointF(0, h * 0.27), QPointF(0, shore))
    g.setColorAt(0, QColor("#FFFFFF"))
    g.setColorAt(1, QColor("#CFE7F6"))
    p.setBrush(QBrush(g))
    p.setPen(QPen(QColor("#FFFFFF"), 2))
    p.drawPolygon(QPolygonF([QPointF(0, shore)] + [QPointF(x * w, y * h) for x, y in peaks] + [QPointF(w, shore)]))
    p.setPen(Qt.NoPen)
    p.setBrush(rgba("#B9DCF2", 0.7))
    for i in range(1, len(peaks) - 1):   # shaded faces
        x, y = peaks[i]
        if y < peaks[i - 1][1] and y < peaks[i + 1][1]:
            p.drawPolygon(QPolygonF([QPointF(x * w, y * h), QPointF((x + 0.04) * w, shore),
                                     QPointF(peaks[i + 1][0] * w, peaks[i + 1][1] * h)]))

    vertical(p, QRectF(0, shore, w, h - shore), [(0, "#7FC3E8"), (1, "#C6E8F8")])
    p.setPen(QPen(QColor("#FFFFFF"), 3))
    p.drawLine(QPointF(0, shore), QPointF(w, shore))
    for _ in range(14):   # ice floes
        cx, cy = rnd.uniform(0, w), rnd.uniform(shore + h * 0.05, h)
        fw = rnd.uniform(0.05, 0.11) * w
        fh = fw * 0.22
        p.setBrush(QColor("#FFFFFF"))
        p.setPen(QPen(QColor("#A9D4EE"), 2))
        p.drawPolygon(QPolygonF([QPointF(cx - fw / 2, cy), QPointF(cx - fw / 3, cy - fh), QPointF(cx + fw / 4, cy - fh * 1.1),
                                 QPointF(cx + fw / 2, cy - fh * 0.2), QPointF(cx + fw / 3, cy + fh * 0.5),
                                 QPointF(cx - fw / 3, cy + fh * 0.45)]))
    p.setPen(Qt.NoPen)
    for _ in range(int(w * h / 9000)):   # snow
        r = rnd.uniform(1.0, 2.6)
        p.setBrush(rgba("#FFFFFF", rnd.uniform(0.6, 1.0)))
        p.drawEllipse(QPointF(rnd.uniform(0, w), rnd.uniform(0, h)), r, r)
    p.end()
    return img


# ----------------------------------------------------------------- image
def load_image(path: str) -> QImage | None:
    """Reads a picture the user chose. Returns None for anything that isn't a reasonable image file."""
    from fisch_macro.settings.schema import is_network_path
    if not path or is_network_path(path):
        return None
    try:
        file = Path(path)
        if file.suffix.lower() not in IMAGE_TYPES or not file.is_file() or file.stat().st_size > MAX_IMAGE_BYTES:
            return None
    except OSError:
        return None
    reader = QImageReader(str(file))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and size.width() * size.height() > 40_000_000:
        return None
    img = reader.read()
    return None if img.isNull() else img


def cover(img: QImage, w: int, h: int) -> QImage:
    """Scales and crops the image to fill w x h without stretching it."""
    scaled = img.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x, y = (scaled.width() - w) // 2, (scaled.height() - h) // 2
    return scaled.copy(QRect(x, y, w, h)).convertToFormat(QImage.Format_ARGB32_Premultiplied)


# --------------------------------------------------------------- dispatch
def paint_plain(w: int, h: int, pal: Palette) -> QImage:
    img, p = new_image(w, h)
    vertical(p, QRectF(0, 0, w, h), [(0, pal.water_top), (0.28, pal.water_mid), (0.72, pal.water_low),
                                     (1, pal.water_floor)])
    p.end()
    return img


def paint_background(w: int, h: int, pal: Palette, decorations: bool = True) -> QImage:
    if not decorations:
        return paint_plain(w, h, pal)
    if pal.scene == "ocean":
        from fisch_macro.ui.decor import paint_scene
        return paint_scene(w, h, pal)
    painter = {"aurora": paint_aurora, "sunset": paint_sunset, "abyss": paint_abyss, "pearl": paint_pearl,
               "retrowave": paint_retrowave, "grid": paint_grid, "neon_rain": paint_neon_rain, "magma": paint_magma,
               "glacier": paint_glacier}.get(pal.scene, paint_plain)
    return painter(w, h, pal)

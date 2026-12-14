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
    painter = {"aurora": paint_aurora, "sunset": paint_sunset, "abyss": paint_abyss, "pearl": paint_pearl}.get(
        pal.scene, paint_plain)
    return painter(w, h, pal)

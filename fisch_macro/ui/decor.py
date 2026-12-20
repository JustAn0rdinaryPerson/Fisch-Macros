"""The background scene behind the app, and the liquid glass panels on top of it.

The deep glow look shows painted art (assets/art, see backgrounds.paint_painted) with glowing motes drifting
over it, and violet glass with a faint triangle mosaic. The older ocean look painted rippling water in code. The still parts are painted once per window size and kept as a
picture, plus a blurred copy that glass panels show through. "Reduce
decorations" leaves only the water gradient; bubbles stop while the macro runs.
"""
from __future__ import annotations

import math
import random
import re

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QBrush, QColor, QConicalGradient, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from fisch_macro.ui.theme import DEEP_SEA, Palette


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


_RGBA = re.compile(r"rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([\d.]+)\s*\)")


def qcolor(text: str) -> QColor:
    """A QColor from "#RRGGBB" or the "rgba(r, g, b, a)" strings used in the palette."""
    m = _RGBA.fullmatch(text.strip())
    if m:
        c = QColor(int(m[1]), int(m[2]), int(m[3]))
        c.setAlphaF(float(m[4]))
        return c
    return QColor(text)


def _alpha(color: str, a: float) -> QColor:
    c = qcolor(color)
    c.setAlphaF(a)
    return c


def _soften(img: QImage, factor: int) -> QImage:
    """Cheap blur: shrink, then grow back with smooth scaling."""
    w, h = img.width(), img.height()
    small = img.scaled(max(1, w // factor), max(1, h // factor), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    small = small.scaled(max(1, w // (factor // 2 or 1)), max(1, h // (factor // 2 or 1)),
                         Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return small.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def paint_water(p: QPainter, w: int, h: int, pal: Palette) -> None:
    grad = QLinearGradient(0, 0, 0, h)
    grad.setColorAt(0.0, QColor(pal.water_top))
    grad.setColorAt(0.28, QColor(pal.water_mid))
    grad.setColorAt(0.72, QColor(pal.water_low))
    grad.setColorAt(1.0, QColor(pal.water_floor))
    p.fillRect(QRect(0, 0, w, h), QBrush(grad))


def paint_scene(w: int, h: int, pal: Palette) -> QImage:
    """The still part of the background, at full size: bright, rippling ocean water seen from above."""
    rnd = random.Random(7)
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    paint_water(p, w, h, pal)

    # sunlight spreading over the water from the top
    sun = QRadialGradient(QPointF(w * 0.5, -h * 0.15), max(w, h) * 0.75)
    sun.setColorAt(0, _alpha("#FFFFFF", 0.30))
    sun.setColorAt(0.5, _alpha("#FFFFFF", 0.08))
    sun.setColorAt(1, _alpha("#FFFFFF", 0.0))
    p.fillRect(QRect(0, 0, w, h), QBrush(sun))

    # ripples: rows of gentle wavy lines, darker troughs under bright crests
    p.setBrush(Qt.NoBrush)
    row = 13.0
    y = -row
    while y < h + row:
        x = rnd.uniform(-160, 0)
        while x < w:
            length = rnd.uniform(70, 230)
            amp = rnd.uniform(2.0, 5.0)
            yy = y + rnd.uniform(-4, 4)
            waves = max(1, round(length / 60))
            for color, alpha, dy, width in (("#0A4FA8", rnd.uniform(0.10, 0.22), 2.6, rnd.uniform(2.0, 3.6)),
                                            ("#FFFFFF", rnd.uniform(0.10, 0.30), 0.0, rnd.uniform(1.0, 2.2))):
                path = QPainterPath(QPointF(x, yy + dy))
                step = length / (waves * 2)
                for i in range(waves * 2):
                    sign = -1 if i % 2 == 0 else 1
                    sx = x + step * i
                    path.quadTo(sx + step / 2, yy + dy + sign * amp, sx + step, yy + dy)
                pen = QPen(_alpha(color, alpha), width)
                pen.setCapStyle(Qt.RoundCap)
                p.setPen(pen)
                p.drawPath(path)
            x += length + rnd.uniform(10, 90)
        y += row

    # a few bright glints where the light catches a crest
    p.setPen(Qt.NoPen)
    for _ in range(max(20, w * h // 9000)):
        c = QPointF(rnd.uniform(0, w), rnd.uniform(0, h))
        r = rnd.uniform(1.5, 4.0)
        g = QRadialGradient(c, r * 3)
        g.setColorAt(0, _alpha("#FFFFFF", rnd.uniform(0.25, 0.55)))
        g.setColorAt(1, _alpha("#FFFFFF", 0.0))
        p.setBrush(QBrush(g))
        p.drawEllipse(c, r * 3, r * 3)
    p.end()
    return _soften(img, 2)


def bubble(p: QPainter, c: QPointF, r: float, alpha: float = 1.0) -> None:
    p.setBrush(_alpha("#FFFFFF", 0.08 * alpha))
    p.setPen(QPen(_alpha("#FFFFFF", 0.55 * alpha), max(1.0, r / 6)))
    p.drawEllipse(c, r, r)
    p.setPen(Qt.NoPen)
    p.setBrush(_alpha("#FFFFFF", 0.7 * alpha))
    p.drawEllipse(QPointF(c.x() - r * 0.35, c.y() - r * 0.35), r * 0.22, r * 0.22)


# How the background and glass look; set from the "Look and feel" settings (MainWindow keeps it in sync).
LOOK = {"style": "liquid", "blur": 26, "opacity": 100, "dim": 0, "image": ""}
_image_cache: dict[str, QImage | None] = {}


def look_image() -> QImage | None:
    path = LOOK["image"]
    if path not in _image_cache:
        from fisch_macro.ui.backgrounds import load_image
        _image_cache.clear()
        _image_cache[path] = load_image(path)
    return _image_cache[path]


def forget_image() -> None:
    _image_cache.clear()


class SeaBackground(QWidget):
    """The theme's background picture. Glass panels inside it show a blurred copy of it.

    (Named for the original ocean theme; it draws every theme's scene, or the user's own picture.)
    """

    def __init__(self, pal: Palette, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.decorations = True
        self.animate = True
        self.scene: QPixmap | None = None
        self.frosted: QPixmap | None = None
        self.lens: QPixmap | None = None
        self.serial = 0            # changes whenever the pictures do, so glass panels know to refresh
        self._scene_size = QSize()
        self._rebuild = QTimer(self)
        self._rebuild.setSingleShot(True)
        self._rebuild.setInterval(140)
        self._rebuild.timeout.connect(self.update)
        rnd = random.Random(3)
        self._bubbles = []
        for col_x, count in ((0.83, 14), (0.035, 10), (0.97, 8), (0.62, 5), (0.3, 6)):
            for _ in range(count):
                self._bubbles.append({
                    "x": col_x + rnd.uniform(-0.02, 0.02), "y": rnd.uniform(0, 1),
                    "r": rnd.uniform(2.0, 7.5), "speed": rnd.uniform(0.0012, 0.0035),
                    "phase": rnd.uniform(0, 6.28), "alpha": rnd.uniform(0.5, 1.0),
                    "color": rnd.choice(("#7DF9FF", "#C08BFF", "#FF7AD9")), "k": len(self._bubbles),
                })
        self._t = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._step)
        self._sync_timer()

    @property
    def particles(self) -> str:
        return self.pal.particles if self.decorations else "none"

    # ------------------------------------------------------------ settings
    def set_palette(self, pal: Palette) -> None:
        self.pal = pal
        self.refresh()

    def refresh(self) -> None:
        """Repaints the background after a theme or look setting changed."""
        self._scene_size = QSize()
        self.scene = None
        self._sync_timer()
        self.update()
        for w in self.findChildren(QWidget):
            w.update()

    def set_decorations(self, on: bool) -> None:
        self.decorations = on
        self.refresh()

    def set_animate(self, on: bool) -> None:
        self.animate = on
        self._sync_timer()

    def _sync_timer(self) -> None:
        if self.animate and self.particles in ("bubbles", "motes"):
            self._timer.start()
        else:
            self._timer.stop()

    # ------------------------------------------------------------- picture
    def ensure_scene(self) -> None:
        from fisch_macro.ui.backgrounds import blur, cover, paint_background
        size = self.size()
        if size == self._scene_size and self.scene is not None:
            return
        if self.scene is not None and self._rebuild.isActive():
            return   # still resizing: keep the old picture (stretched) until the size settles
        self._scene_size = size
        w, h = max(1, size.width()), max(1, size.height())
        custom = look_image()
        img = cover(custom, w, h) if custom is not None else paint_background(w, h, self.pal, self.decorations)
        if LOOK["dim"]:
            p = QPainter(img)
            p.fillRect(img.rect(), _alpha("#000000", LOOK["dim"] / 100))
            p.end()
        self.scene = QPixmap.fromImage(img)
        liquid = LOOK["style"] == "liquid"
        self.frosted = QPixmap.fromImage(blur(img, LOOK["blur"], 1.35 if liquid else 1.1))
        self.lens = QPixmap.fromImage(blur(img, 1.5, 1.2)) if liquid else self.frosted
        self.serial += 1

    def _bubble_rect(self, b) -> QRect:
        w, h = self.width(), self.height()
        x = b["x"] * w + math.sin(self._t / 14 + b["phase"]) * 4
        y = b["y"] * h
        r = b["r"] + 2 if self.particles == "bubbles" else b["r"] * 2.2
        return QRect(int(x - r), int(y - r), int(2 * r) + 2, int(2 * r) + 2)

    def _step(self) -> None:
        if not self.isVisible():
            return
        self._t += 1
        slow = 0.35 if self.particles == "motes" else 1.0
        for b in self._bubbles:
            b["y"] -= b["speed"] * slow
            if b["y"] < 0.02:
                b["y"] = 1.02
        for b in self._bubbles:
            self.update(self._bubble_rect(b).adjusted(-6, -12, 6, 12))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._rebuild.start()

    def paintEvent(self, event) -> None:
        self.ensure_scene()
        p = QPainter(self)
        if self.scene.size() != self.size():
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawPixmap(self.rect(), self.scene)
        else:
            p.drawPixmap(event.rect(), self.scene, event.rect())
        kind = self.particles
        if kind not in ("bubbles", "motes"):
            return
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        for b in self._bubbles:
            rect = self._bubble_rect(b)
            if not rect.intersects(event.rect()):
                continue
            fade = max(0.0, min(1.0, (b["y"] - 0.02) / 0.15) * b["alpha"]) if b["y"] * h > 0 else 0
            if kind == "bubbles":
                bubble(p, QPointF(rect.center()), b["r"], fade)
            else:
                colors = self.pal.mote_colors
                color = colors[b["k"] % len(colors)] if colors else b["color"]
                mote(p, QPointF(rect.center()), b["r"] * 0.5, color, fade)


def mote(p: QPainter, c: QPointF, r: float, color: str, alpha: float) -> None:
    """A tiny glowing speck of light (the bioluminescent theme)."""
    g = QRadialGradient(c, r * 4)
    g.setColorAt(0, _alpha(color, 0.9 * alpha))
    g.setColorAt(0.25, _alpha(color, 0.35 * alpha))
    g.setColorAt(1, _alpha(color, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(g))
    p.drawEllipse(c, r * 4, r * 4)


def find_sea(widget: QWidget) -> SeaBackground | None:
    w = widget.parentWidget()
    while w is not None:
        if isinstance(w, SeaBackground):
            return w
        w = w.parentWidget()
    return None


_masks: dict[tuple, QImage] = {}


def _soft_mask(w: int, h: int, radius: float, rim: float) -> QImage:
    """White inside the glass, fading out towards the edge over `rim` pixels."""
    key = (w, h, round(radius), round(rim))
    mask = _masks.get(key)
    if mask is None:
        from fisch_macro.ui.backgrounds import blur
        if len(_masks) > 96:
            _masks.clear()
        mask = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        mask.fill(Qt.transparent)
        p = QPainter(mask)
        p.setRenderHint(QPainter.Antialiasing)
        inset = rim * 0.75
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawRoundedRect(QRectF(inset, inset, w - 2 * inset, h - 2 * inset), max(2.0, radius - inset),
                          max(2.0, radius - inset))
        p.end()
        mask = blur(mask, rim * 0.4)
        _masks[key] = mask
    return mask


def _glass_body(widget: QWidget, sea: SeaBackground, rect: QRect, radius: float) -> QPixmap:
    """What shows through the glass: the blurred background, and in liquid style a sharper,
    slightly magnified rim, like light bending through the edge of thick glass. Kept per widget
    until it moves, resizes or the background changes."""
    off = widget.mapTo(sea, QPoint(0, 0))
    src = rect.translated(off)
    key = (rect.width(), rect.height(), src.x(), src.y(), sea.serial, round(radius), LOOK["style"])
    cached = getattr(widget, "_glass_cache", None)
    if cached is not None and cached[0] == key:
        return cached[1]
    w, h = max(1, rect.width()), max(1, rect.height())
    if LOOK["style"] == "liquid":
        img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        rim = max(6.0, min(18.0, min(w, h) * 0.14))
        m = rim * 0.8
        p.drawPixmap(QRectF(0, 0, w, h), sea.lens, QRectF(src).adjusted(m, m, -m, -m))
        frost = sea.frosted.copy(src).toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied)
        fp = QPainter(frost)
        fp.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        fp.drawImage(0, 0, _soft_mask(w, h, radius, rim))
        fp.end()
        p.drawImage(0, 0, frost)
        p.end()
        pix = QPixmap.fromImage(img)
    else:
        pix = sea.frosted.copy(src)
    widget._glass_cache = (key, pix)
    return pix


def _scaled(color: str, factor: float) -> QColor:
    c = qcolor(color)
    c.setAlphaF(max(0.0, min(1.0, c.alphaF() * factor)))
    return c


def paint_glass(widget: QWidget, p: QPainter, pal: Palette | None = None, radius: float = 18.0,
                rect: QRectF | None = None, strength: float = 1.0) -> None:
    """Liquid glass: the background seen through a lens, a tint, and light catching the edges."""
    r = QRectF(rect or QRectF(widget.rect())).adjusted(0.5, 0.5, -0.5, -0.5)
    sea = find_sea(widget)
    if pal is None:
        pal = sea.pal if sea is not None else DEEP_SEA
    radius = max(2.0, radius * pal.corner)
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setClipPath(path)
    opacity = LOOK["opacity"] / 100
    liquid = LOOK["style"] == "liquid"
    if sea is not None:
        sea.ensure_scene()
        area = r.toAlignedRect()
        p.drawPixmap(area.topLeft(), _glass_body(widget, sea, area, radius))
    p.fillPath(path, _scaled(pal.glass_shade, opacity))
    if pal.mosaic:
        origin = widget.mapTo(sea, QPoint(0, 0)) if sea is not None else QPoint(0, 0)
        p.save()
        p.setOpacity(min(1.0, opacity * strength))
        p.drawTiledPixmap(r.toAlignedRect(), mosaic_tile(), QPoint(origin.x() + r.toAlignedRect().x(),
                                                                   origin.y() + r.toAlignedRect().y()))
        p.restore()
    sheen = QLinearGradient(r.topLeft(), r.bottomLeft())
    tint = _scaled(pal.glass_tint, opacity * strength)
    top = QColor(tint)
    top.setAlphaF(min(1.0, tint.alphaF() * 1.7))
    sheen.setColorAt(0, top)
    sheen.setColorAt(0.45, tint)
    sheen.setColorAt(1, tint)
    p.fillPath(path, QBrush(sheen))
    if liquid:
        # a soft glare in the top-left corner
        glare = QRadialGradient(QPointF(r.left() + r.width() * 0.18, r.top()), max(r.width(), r.height()) * 0.55)
        glare.setColorAt(0, _alpha("#FFFFFF", 0.10 * strength))
        glare.setColorAt(1, _alpha("#FFFFFF", 0.0))
        p.fillPath(path, QBrush(glare))
        # inner light along the top edge and a little depth along the bottom
        inner = QPainterPath()
        inner.addRoundedRect(r.adjusted(1.2, 1.2, -1.2, -1.2), max(1.0, radius - 1.2), max(1.0, radius - 1.2))
        hi = QLinearGradient(r.topLeft(), r.bottomLeft())
        hi.setColorAt(0, _alpha("#FFFFFF", 0.55 * strength))
        hi.setColorAt(min(0.45, 26 / max(1.0, r.height())), _alpha("#FFFFFF", 0.0))
        hi.setColorAt(max(0.55, 1 - 26 / max(1.0, r.height())), _alpha("#000000", 0.0))
        hi.setColorAt(1, _alpha("#000000", (0.22 if pal.dark else 0.06) * strength))
        p.setPen(QPen(QBrush(hi), 1.6))
        p.setBrush(Qt.NoBrush)
        p.drawPath(inner)
    p.setClipping(False)
    p.setBrush(Qt.NoBrush)
    border = qcolor(pal.glass_border)
    base = border.alphaF()
    if liquid:
        # light catches the top-left and bottom-right edges, like Apple's liquid glass
        edge = QConicalGradient(r.center(), 0)
        for t, k in ((0.0, 0.55), (0.10, 0.9), (0.37, 2.6), (0.52, 0.9), (0.62, 0.35), (0.80, 0.9),
                     (0.88, 1.8), (1.0, 0.55)):
            c = QColor(border)
            c.setAlphaF(min(1.0, base * k))
            edge.setColorAt(t, c)
        p.setPen(QPen(QBrush(edge), 1.3))
    else:
        edge = QLinearGradient(r.topLeft(), r.bottomRight())
        edge.setColorAt(0, border)
        faded = QColor(border)
        faded.setAlphaF(base * 0.45)
        edge.setColorAt(1, faded)
        p.setPen(QPen(QBrush(edge), 1.0))
    p.drawPath(path)
    if pal.neon:
        _neon_edge(p, path, pal.neon, strength)
    if pal.brackets:
        _brackets(p, r, pal.brackets, strength)
    p.restore()


def _neon_edge(p: QPainter, path: QPainterPath, color: str, strength: float) -> None:
    """A glowing neon tube along the glass edge (the glow falls inside, where the widget can paint)."""
    p.save()
    p.setClipPath(path)
    for width, a in ((9.0, 0.10), (5.0, 0.18), (2.6, 0.45)):
        p.setPen(QPen(_alpha(color, a * strength), width))
        p.drawPath(path)
    p.restore()
    p.setPen(QPen(_alpha(color, 0.95 * strength), 1.2))
    p.drawPath(path)


def _brackets(p: QPainter, r: QRectF, color: str, strength: float) -> None:
    """Bright L-shaped marks on the four corners, like a sci-fi heads-up display."""
    arm = max(6.0, min(16.0, min(r.width(), r.height()) * 0.22))
    inset = 1.5
    a = r.adjusted(inset, inset, -inset, -inset)
    corners = ((a.topLeft(), 1, 1), (a.topRight(), -1, 1), (a.bottomLeft(), 1, -1), (a.bottomRight(), -1, -1))
    for width, alpha in ((6.0, 0.22), (2.4, 1.0)):
        p.setPen(QPen(_alpha(color, alpha * strength), width, Qt.SolidLine, Qt.SquareCap))
        for c, sx, sy in corners:
            p.drawLine(c, QPointF(c.x() + sx * arm, c.y()))
            p.drawLine(c, QPointF(c.x(), c.y() + sy * arm))


_MOSAIC: list[QPixmap] = []
MOSAIC_COLORS = ("#8B5CFF", "#5B7CFF", "#C45CFF", "#4B39C9", "#6E8BFF", "#7DF1FF")


def mosaic_tile() -> QPixmap:
    """A seamless tile of faint glowing triangles that the glass panels show (the deep glow look).

    Panels draw it at their place in the window, so the pattern runs on from one panel to the next."""
    if not _MOSAIC:
        side, rows, cols = 36.0, 10, 20          # 20 half-steps across and an even row count: seamless
        tri_h = 31.0
        w, h = int(side * cols / 2), int(tri_h * rows)
        img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        rnd = random.Random(11)
        for r in range(rows):
            for c in range(-1, cols + 1):
                x, y = c * side / 2 - side / 2, r * tri_h
                if (c + r) % 2 == 0:
                    pts = [QPointF(x, y + tri_h), QPointF(x + side / 2, y), QPointF(x + side, y + tri_h)]
                else:
                    pts = [QPointF(x, y), QPointF(x + side, y), QPointF(x + side / 2, y + tri_h)]
                a = rnd.uniform(-0.05, 0.15)
                if a < 0.02:
                    continue
                color = rnd.choice(MOSAIC_COLORS[:-1]) if rnd.random() > 0.04 else MOSAIC_COLORS[-1]
                p.setBrush(_alpha(color, a))
                p.drawPolygon(QPolygonF(pts))
        p.end()
        _MOSAIC.append(QPixmap.fromImage(img))
    return _MOSAIC[0]


class GlassPanel(QWidget):
    """A plain widget painted as frosted glass (used for the sidebar and top bar)."""

    def __init__(self, pal: Palette, radius: float = 22.0, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.radius = radius

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        paint_glass(self, p, self.pal, self.radius)


class AlertPanel(QWidget):
    """A glossy pink-to-violet panel that stands out from the glass (the emergency stop card)."""

    def __init__(self, radius: float = 18.0, colors: tuple[str, str] = ("#C81E86", "#6F2BD6"), parent=None):
        super().__init__(parent)
        self.radius = radius
        self.colors = colors

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        grad = QLinearGradient(r.topLeft(), r.bottomRight())
        grad.setColorAt(0, QColor(self.colors[0]))
        grad.setColorAt(1, QColor(self.colors[1]))
        p.setBrush(QBrush(grad))
        p.setPen(QPen(_alpha("#FFB3E6", 0.7), 1.2))
        p.drawRoundedRect(r, self.radius, self.radius)
        shine = QLinearGradient(r.topLeft(), r.bottomLeft())
        shine.setColorAt(0, _alpha("#FFFFFF", 0.22))
        shine.setColorAt(0.5, _alpha("#FFFFFF", 0.0))
        p.setBrush(QBrush(shine))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(r.adjusted(1, 1, -1, -1), self.radius - 1, self.radius - 1)


class BrandMark(QWidget):
    """The app's logo: the glass loop picture (assets/icon.png), or a drawn bubble with a fish if it is missing."""

    def __init__(self, pal: Palette, size: int = 44, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.setFixedSize(size, size)
        from fisch_macro.paths import resource_dir
        picture = resource_dir() / "assets" / "icon.png"
        self.picture = QPixmap(str(picture)) if picture.is_file() else QPixmap()
        if not self.picture.isNull():     # shrink once, smoothly, with room for display scaling
            self.picture = self.picture.scaled(size * 3, size * 3, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        s = self.width()
        if not self.picture.isNull():
            p.drawPixmap(QRect(0, 0, s, s), self.picture)
            return
        r = QRectF(1, 1, s - 2, s - 2)
        grad = QRadialGradient(QPointF(s * 0.35, s * 0.3), s * 0.8)
        grad.setColorAt(0, _alpha(self.pal.seafoam_text, 0.55))
        grad.setColorAt(1, _alpha(self.pal.water_low, 0.55))
        p.setBrush(QBrush(grad))
        p.setPen(QPen(_alpha("#FFFFFF", 0.6), 1.2))
        p.drawEllipse(r)
        pen = QPen(QColor("#FFFFFF"), max(1.6, s / 20))
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        for i, y in enumerate((0.56, 0.70)):
            path = QPainterPath(QPointF(s * 0.22, s * y))
            path.cubicTo(s * 0.38, s * (y - 0.09), s * 0.5, s * (y + 0.09), s * (0.78 - i * 0.04), s * (y - 0.03))
            p.drawPath(path)
        fish(p, s * 0.52, s * 0.34, "#FFFFFF", s / 52, facing_left=False, eye=self.pal.water_low)

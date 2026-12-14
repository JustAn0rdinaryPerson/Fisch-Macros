"""Clickable previews of every theme, shown at the top of the General page."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QGridLayout

from fisch_macro.settings import schema
from fisch_macro.ui import theme
from fisch_macro.ui.backgrounds import blur, paint_background
from fisch_macro.ui.decor import qcolor
from fisch_macro.ui.widgets import Card, label

THUMB = QSize(196, 110)
_thumbs: dict[tuple[str, int], QPixmap] = {}


def thumbnail(key: str, scale: float = 2.0) -> QPixmap:
    """A small picture of the theme: its background with a mini glass window on top."""
    cache_key = (key, round(scale * 100))
    if cache_key in _thumbs:
        return _thumbs[cache_key]
    pal = theme.PALETTES[key]
    w, h = round(THUMB.width() * scale), round(THUMB.height() * scale)
    # paint the scene at a window-like size, then shrink it, so the details keep their proportions
    big = paint_background(960, 540, pal)
    img = big.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    soft = blur(img, 8 * scale, 1.3)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    s = scale

    def glass(rect: QRectF, radius: float) -> None:
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        p.save()
        p.setClipPath(path)
        p.drawImage(rect, soft, rect)
        p.fillPath(path, qcolor(pal.glass_shade))
        p.fillPath(path, qcolor(pal.glass_tint))
        p.restore()
        p.setPen(QPen(qcolor(pal.glass_border), 1.0 * s))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)

    glass(QRectF(8 * s, 8 * s, 40 * s, h - 16 * s), 8 * s)                 # sidebar
    glass(QRectF(54 * s, 8 * s, w - 62 * s, 20 * s), 7 * s)                # top bar
    glass(QRectF(54 * s, 34 * s, (w - 68 * s) * 0.62, h - 42 * s), 8 * s)  # big card
    glass(QRectF(54 * s + (w - 68 * s) * 0.62 + 6 * s, 34 * s, (w - 68 * s) * 0.38, h - 42 * s), 8 * s)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(pal.seafoam))
    p.drawRoundedRect(QRectF(59 * s, 12 * s, 26 * s, 12 * s), 6 * s, 6 * s)     # start button
    ring = QRectF(54 * s + (w - 68 * s) * 0.31 - 17 * s, 34 * s + (h - 42 * s) / 2 - 17 * s, 34 * s, 34 * s)
    p.setPen(QPen(QColor(pal.seafoam), 4 * s, Qt.SolidLine, Qt.RoundCap))
    p.drawArc(ring, 90 * 16, -250 * 16)
    text = QColor(pal.text)
    text.setAlphaF(0.75)
    p.setPen(Qt.NoPen)
    p.setBrush(text)
    for i in range(5):
        p.drawRoundedRect(QRectF(14 * s, (18 + i * 12) * s, 26 * s, 3 * s), 1.5 * s, 1.5 * s)
    p.end()
    pix = QPixmap.fromImage(img)
    pix.setDevicePixelRatio(scale)
    _thumbs[cache_key] = pix
    return pix


class ThemeTile(QAbstractButton):
    def __init__(self, key: str, name: str, pal: theme.Palette, parent=None):
        super().__init__(parent)
        self.key = key
        self.name = name
        self.pal = pal
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"Use the {name} theme")
        self.setAccessibleName(f"{name} theme")
        self.setFixedSize(THUMB.width() + 8, THUMB.height() + 34)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        img = QRectF(4, 4, THUMB.width(), THUMB.height())
        path = QPainterPath()
        path.addRoundedRect(img, 12, 12)
        p.save()
        p.setClipPath(path)
        p.drawPixmap(img.toRect(), thumbnail(self.key, max(1.0, self.devicePixelRatioF())))
        p.restore()
        if self.isChecked() or self.underMouse():
            pen = QPen(QColor(self.pal.seafoam), 3 if self.isChecked() else 1.5)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(img.adjusted(-1.5, -1.5, 1.5, 1.5), 13, 13)
        else:
            p.setPen(QPen(qcolor(self.pal.glass_border), 1))
            p.drawPath(path)
        f = QFont(theme.BODY_FAMILY)
        f.setPixelSize(13)
        f.setWeight(QFont.DemiBold if self.isChecked() else QFont.Medium)
        p.setFont(f)
        p.setPen(QColor(self.pal.seafoam_text if self.isChecked() else self.pal.text))
        text = QRectF(4, img.bottom() + 6, img.width(), 20)
        if self.isChecked():
            p.setBrush(QColor(self.pal.seafoam))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(text.left() + 6, text.center().y()), 4, 4)
            p.setPen(QColor(self.pal.seafoam_text))
            text.adjust(16, 0, 0, 0)
        theme.draw_outlined_text(p, text, Qt.AlignLeft | Qt.AlignVCenter, self.name)

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)


class ThemeGallery(Card):
    """A row of theme previews; clicking one switches the theme."""

    def __init__(self, ctx, parent=None):
        super().__init__("Theme", parent)
        self.ctx = ctx
        self.body.addWidget(label("Pick a look. The glass, accent color and background can be fine-tuned under "
                                  "Look and feel below.", "Muted", wrap=True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        self.tiles: list[ThemeTile] = []
        current = ctx.get("general.theme")
        for i, (key, name) in enumerate(schema.setting("general.theme").options):
            tile = ThemeTile(key, name, ctx.palette)
            tile.setChecked(key == current)
            tile.clicked.connect(lambda _c=False, k=key: self._pick(k))
            grid.addWidget(tile, i // 3, i % 3)
            self.tiles.append(tile)
        grid.setColumnStretch(3, 1)
        self.body.addLayout(grid)
        ctx.setting_changed.connect(self._changed)

    def _pick(self, key: str) -> None:
        for t in self.tiles:
            t.setChecked(t.key == key)
        if self.ctx.get("general.theme") != key:
            self.ctx.set("general.theme", key)

    def _changed(self, path: str, value) -> None:
        if path == "general.theme":
            for t in self.tiles:
                t.setChecked(t.key == value)

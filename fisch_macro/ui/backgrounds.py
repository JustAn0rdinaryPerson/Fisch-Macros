"""The background picture: the painted deep glow art (assets/art), or the user's own picture.

The older ocean scene is painted in code by decor.paint_scene. It is painted once per window size; the result
is kept as a picture, plus blurred copies that the glass panels show through. A picture the user
picks (Settings > Look) replaces the painted scene.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QImageReader, QLinearGradient, QPainter, QRadialGradient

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


def new_image(w: int, h: int) -> tuple[QImage, QPainter]:
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    return img, p


# --------------------------------------------------------------- aurora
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


_ART: dict[str, QImage | None] = {}


def art(name: str) -> QImage | None:
    """A picture bundled with the app (assets/art), read once. None if it is missing."""
    if name not in _ART:
        from fisch_macro.paths import resource_dir
        img = QImage(str(resource_dir() / "assets" / "art" / name))
        _ART[name] = None if img.isNull() else img
    return _ART[name]


def paint_painted(w: int, h: int, pal: Palette) -> QImage:
    """The deep glow look: the painted swirls (assets/art), a little darker in the middle where the panels sit."""
    picture = art("deep_glow_background.jpg")
    if picture is None:
        return paint_plain(w, h, pal)
    img = cover(picture, w, h)
    p = QPainter(img)
    p.fillRect(QRectF(0, 0, w, h), rgba(pal.abyss, 0.32))   # keeps text written straight on the art readable
    calm = QRadialGradient(QPointF(w * 0.52, h * 0.5), max(w, h) * 0.62)
    calm.setColorAt(0.0, rgba(pal.abyss, 0.55))
    calm.setColorAt(0.6, rgba(pal.abyss, 0.25))
    calm.setColorAt(1.0, rgba(pal.abyss, 0.0))
    p.fillRect(QRectF(0, 0, w, h), QBrush(calm))
    p.end()
    return img


def paint_background(w: int, h: int, pal: Palette, decorations: bool = True) -> QImage:
    if not decorations:
        return paint_plain(w, h, pal)
    if pal.scene == "painted":
        return paint_painted(w, h, pal)
    if pal.scene == "ocean":
        from fisch_macro.ui.decor import paint_scene
        return paint_scene(w, h, pal)
    return paint_plain(w, h, pal)

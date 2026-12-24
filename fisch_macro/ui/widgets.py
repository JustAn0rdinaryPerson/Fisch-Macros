"""Reusable widgets: cards, stat tiles, charts, the toggle switch and setting rows."""
from __future__ import annotations

import html
import math
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QAbstractButton, QColorDialog, QComboBox, QCompleter, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from fisch_macro.core import hotkeys, rods
from fisch_macro.core.state import MacroState
from fisch_macro.settings.schema import Setting
from fisch_macro.ui import icons, theme
from fisch_macro.ui.decor import paint_glass


def label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


WIKI_PREFIX = "https://fischipedia.org/wiki/"


def safe_wiki_link(url: str, text: str) -> str:
    """An HTML link to a page on the official Fisch Wiki, or plain escaped text for any other address.

    Labels open links in the browser, so a hand-edited data file must never be able to point one at
    a local program or another site.
    """
    if isinstance(url, str) and url.startswith(WIKI_PREFIX) and not any(c in url for c in '"<>\'\\ '):
        return f'<a href="{html.escape(url, quote=True)}">{html.escape(text)}</a>'
    return html.escape(text)


def connect_alive(signal, owner, slot) -> None:
    """Connects `slot` (often a lambda) to a signal that outlives `owner`, and disconnects it when
    `owner` is deleted, so a theme change doesn't leave slots poking at deleted widgets."""
    signal.connect(slot)

    def drop(*_args) -> None:
        try:
            signal.disconnect(slot)
        except (RuntimeError, TypeError, SystemError):
            pass
    owner.destroyed.connect(drop)


def repolish(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)


class Card(QFrame):
    """A frosted glass card."""

    radius = 18.0

    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 14, 18, 16)
        self.body.setSpacing(8)
        if title:
            self.title = label(title, "CardTitle")
            self.body.addWidget(self.title)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        paint_glass(self, p, radius=self.radius)


class StatCard(Card):
    def __init__(self, title: str, parent=None):
        super().__init__(parent=parent)
        self.body.setSpacing(2)
        self.name = label(title, "StatLabel")
        self.value = label("0", "StatValue")
        self.sub = label("", "StatSub")
        for w in (self.name, self.value, self.sub):
            self.body.addWidget(w)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set(self, value: str, sub: str = "") -> None:
        self.value.setText(value)
        self.sub.setText(sub)


class StateChip(QLabel):
    def __init__(self, parent=None):
        super().__init__(MacroState.IDLE.label, parent)
        self.setObjectName("Chip")
        self.setAlignment(Qt.AlignCenter)

    def set_state(self, state: MacroState) -> None:
        self.setText(state.label)
        self.setProperty("active", state.active and state != MacroState.FAILED)
        self.setProperty("failed", state == MacroState.FAILED)
        repolish(self)


class ToggleSwitch(QAbstractButton):
    def __init__(self, pal: theme.Palette, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(42, 24)

    def sizeHint(self) -> QSize:
        return QSize(42, 24)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        p.setPen(QPen(QColor(self.pal.seafoam if on else self.pal.border_hi), 1))
        p.setBrush(QColor(self.pal.seafoam if on else self.pal.grid))
        p.drawRoundedRect(QRectF(1, 2, 40, 20), 10, 10)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.pal.on_accent if on else self.pal.mist))
        x = 30 if on else 12
        p.drawEllipse(QPointF(x, 12), 7, 7)


def _glow_color(color: str, alpha: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(alpha)
    return c


def _smooth_path(pts: list[QPointF]) -> QPainterPath:
    path = QPainterPath(pts[0])
    for a, b in zip(pts, pts[1:]):
        mid = (a.x() + b.x()) / 2
        path.cubicTo(QPointF(mid, a.y()), QPointF(mid, b.y()), b)
    return path


def glow_stroke(p: QPainter, path: QPainterPath, color: str, width: float) -> None:
    """A line with a soft glow around it."""
    p.setBrush(Qt.NoBrush)
    for extra, alpha in ((10, 0.06), (6, 0.12), (3, 0.22)):
        pen = QPen(_glow_color(color, alpha), width + extra)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.drawPath(path)
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.drawPath(path)


def glow_dot(p: QPainter, c: QPointF, color: str, r: float = 4.0) -> None:
    p.setPen(Qt.NoPen)
    for rr, alpha in ((r * 3, 0.12), (r * 2, 0.25)):
        p.setBrush(_glow_color(color, alpha))
        p.drawEllipse(c, rr, rr)
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(c, r * 0.9, r * 0.9)


class LineChart(QWidget):
    """Smooth glowing line chart of catches per time bucket."""

    def __init__(self, pal: theme.Palette, height: int = 150, show_axis: bool = True, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.values: list[float] = []
        self.show_axis = show_axis
        self.setMinimumHeight(height)

    def set_values(self, values: list[float]) -> None:
        self.values = values
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        left = 26 if self.show_axis else 8
        bottom_pad = 18 if self.show_axis else 8
        r = QRectF(left, 10, self.width() - left - 10, self.height() - 10 - bottom_pad)
        top = max(list(self.values) + [4])
        grid = _glow_color(self.pal.text, 0.12)
        for i in range(3):
            y = r.top() + r.height() * i / 2
            p.setPen(QPen(grid, 1, Qt.DashLine if i < 2 else Qt.SolidLine))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            if self.show_axis:
                p.setPen(QColor(self.pal.faint))
                theme.draw_outlined_text(p, QRectF(0, y - 8, left - 6, 16), Qt.AlignRight | Qt.AlignVCenter,
                                         str(round(top * (1 - i / 2))))
        if self.show_axis:
            p.setPen(QColor(self.pal.faint))
            theme.draw_outlined_text(p, QRectF(r.left(), r.bottom() + 2, 120, 16), Qt.AlignLeft, "2 h ago")
            theme.draw_outlined_text(p, QRectF(r.right() - 120, r.bottom() + 2, 120, 16), Qt.AlignRight, "now")
        if len(self.values) < 2:
            return
        n = len(self.values)
        pts = [QPointF(r.left() + r.width() * i / (n - 1), r.bottom() - r.height() * v / top)
               for i, v in enumerate(self.values)]
        line = _smooth_path(pts)
        fill = QPainterPath(line)
        fill.lineTo(pts[-1].x(), r.bottom())
        fill.lineTo(pts[0].x(), r.bottom())
        fill.closeSubpath()
        grad = QLinearGradient(0, r.top(), 0, r.bottom())
        grad.setColorAt(0, _glow_color(self.pal.glow, 0.30))
        grad.setColorAt(1, _glow_color(self.pal.glow, 0.0))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(grad))
        p.drawPath(fill)
        glow_stroke(p, line, self.pal.glow, 2.2)
        glow_dot(p, pts[-1], self.pal.glow)


class BarChart(QWidget):
    """Rounded glowing bars with a label under each."""

    def __init__(self, pal: theme.Palette, height: int = 160, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.values: list[float] = []
        self.labels: list[str] = []
        self.setMinimumHeight(height)

    def set_values(self, values: list[float], labels: list[str]) -> None:
        self.values, self.labels = values, labels
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n = len(self.values)
        if not n:
            return
        r = QRectF(4, 8, self.width() - 8, self.height() - 30)
        top = max(list(self.values) + [4])
        p.setPen(QPen(_glow_color(self.pal.text, 0.12), 1, Qt.DashLine))
        for i in range(3):
            y = r.top() + r.height() * i / 2
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        slot = r.width() / n
        bw = max(6.0, min(26.0, slot * 0.45))
        for i, v in enumerate(self.values):
            cx = r.left() + slot * (i + 0.5)
            h = max(4.0, r.height() * v / top) if v else 4.0
            bar = QRectF(cx - bw / 2, r.bottom() - h, bw, h)
            grad = QLinearGradient(bar.topLeft(), bar.bottomLeft())
            grad.setColorAt(0, QColor(self.pal.glow) if v else _glow_color(self.pal.text, 0.18))
            grad.setColorAt(1, _glow_color(self.pal.seafoam, 0.35) if v else _glow_color(self.pal.text, 0.10))
            if v:
                p.setPen(Qt.NoPen)
                p.setBrush(_glow_color(self.pal.glow, 0.15))
                p.drawRoundedRect(bar.adjusted(-4, -4, 4, 2), 8, 8)
            p.setPen(QPen(_glow_color("#FFFFFF", 0.45 if v else 0.1), 1))
            p.setBrush(QBrush(grad))
            p.drawRoundedRect(bar, 5, 5)
            if i < len(self.labels):
                p.setPen(QColor(self.pal.mist))
                theme.draw_outlined_text(p, QRectF(cx - slot / 2, r.bottom() + 6, slot, 16), Qt.AlignCenter,
                                         self.labels[i])


class SpikeBars(QWidget):
    """Thin glowing bars, one per recent catch (like an audio meter)."""

    def __init__(self, pal: theme.Palette, height: int = 56, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.values: list[float] = []
        self.setMinimumHeight(height)

    def set_values(self, values: list[float]) -> None:
        self.values = values
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        slots = 40
        r = QRectF(2, 2, self.width() - 4, self.height() - 4)
        step = r.width() / slots
        top = max(list(self.values) + [1])
        vals = ([0.0] * slots + list(self.values))[-slots:]
        for i, v in enumerate(vals):
            h = max(3.0, r.height() * v / top) if v else 3.0
            x = r.left() + step * (i + 0.5)
            pen = QPen(QColor(self.pal.glow) if v else _glow_color(self.pal.text, 0.18), max(2.0, step * 0.4))
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(x, r.bottom() - 1), QPointF(x, r.bottom() - h + 1))


class RingGauge(QWidget):
    """Large glowing progress ring with a number in the middle."""

    def __init__(self, pal: theme.Palette, size: int = 200, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.fraction = 0.0
        self.big, self.unit, self.sub = "0", "", ""
        self.setMinimumSize(size, size)

    def set(self, fraction: float, big: str, unit: str, sub: str = "") -> None:
        self.fraction = max(0.0, min(1.0, fraction))
        self.big, self.unit, self.sub = big, unit, sub
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        side = min(self.width(), self.height()) - 30
        r = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        track = QPen(_glow_color(self.pal.text, 0.14), 14)
        p.setPen(track)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(r)
        inner = r.adjusted(18, 18, -18, -18)
        p.setPen(QPen(_glow_color(self.pal.text, 0.10), 1))
        p.drawEllipse(inner)
        if self.fraction > 0:
            span = -int(360 * 16 * self.fraction)
            for extra, alpha in ((14, 0.08), (8, 0.16)):
                pen = QPen(_glow_color(self.pal.glow, alpha), 14 + extra)
                pen.setCapStyle(Qt.RoundCap)
                p.setPen(pen)
                p.drawArc(r, 90 * 16, span)
            grad = QConicalGradient(r.center(), 90)
            grad.setColorAt(0, QColor(self.pal.glow))
            grad.setColorAt(0.5, QColor(self.pal.seafoam))
            grad.setColorAt(1, QColor(self.pal.glow))
            pen = QPen(QBrush(grad), 14)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawArc(r, 90 * 16, span)
            ang = math.radians(90 - 360 * self.fraction)
            end = QPointF(r.center().x() + math.cos(ang) * r.width() / 2,
                          r.center().y() - math.sin(ang) * r.height() / 2)
            glow_dot(p, end, self.pal.glow, 3.5)
        c = r.center()
        p.setPen(QColor(self.pal.text))
        p.setFont(theme.heading_font(max(22, int(side * 0.2))))
        theme.draw_outlined_text(p, QRectF(r.left(), c.y() - side * 0.24, r.width(), side * 0.26), Qt.AlignCenter, self.big)
        p.setFont(QFont(theme.BODY_FAMILY, -1))
        f = p.font()
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(QColor(self.pal.mist))
        theme.draw_outlined_text(p, QRectF(r.left(), c.y() + side * 0.03, r.width(), 18), Qt.AlignCenter, self.unit)
        p.setPen(QColor(self.pal.seafoam_text))
        theme.draw_outlined_text(p, QRectF(r.left(), c.y() + side * 0.03 + 20, r.width(), 18), Qt.AlignCenter, self.sub)


class GlowProgress(QWidget):
    """A rounded progress bar with a glowing fill."""

    def __init__(self, pal: theme.Palette, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.fraction = 0.0
        self.setFixedHeight(14)

    def set_fraction(self, f: float) -> None:
        self.fraction = max(0.0, min(1.0, f))
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 3, self.width() - 2, 8)
        p.setPen(Qt.NoPen)
        p.setBrush(_glow_color(self.pal.text, 0.14))
        p.drawRoundedRect(r, 4, 4)
        if self.fraction > 0:
            fill = QRectF(r.left(), r.top(), max(8.0, r.width() * self.fraction), r.height())
            p.setBrush(_glow_color(self.pal.glow, 0.2))
            p.drawRoundedRect(fill.adjusted(-2, -3, 2, 3), 7, 7)
            grad = QLinearGradient(fill.topLeft(), fill.topRight())
            grad.setColorAt(0, QColor(self.pal.seafoam))
            grad.setColorAt(1, QColor(self.pal.glow))
            p.setBrush(QBrush(grad))
            p.drawRoundedRect(fill, 4, 4)


class IconBadge(QWidget):
    """A round badge with a line icon, as used in the dashboard's bottom strip.

    With `colors` (two "#RRGGBB") it is a glossy, glowing gradient ball; without, a ring of glass."""

    def __init__(self, pal: theme.Palette, icon_name: str, size: int = 46, colors: tuple[str, str] | None = None,
                 parent=None):
        super().__init__(parent)
        self.pal = pal
        self.colors = colors
        self.pix = icons.icon(icon_name, "#FFFFFF" if colors else pal.text, 22).pixmap(22, 22)
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(4, 4, self.width() - 8, self.height() - 8) if self.colors else QRectF(1, 1, self.width() - 2,
                                                                                            self.height() - 2)
        if self.colors:
            glow = QRadialGradient(r.center(), self.width() / 2)
            glow.setColorAt(0.6, _glow_color(self.colors[0], 0.45))
            glow.setColorAt(1.0, _glow_color(self.colors[0], 0.0))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(glow))
            p.drawEllipse(QRectF(self.rect()))
            fill = QLinearGradient(r.topLeft(), r.bottomRight())
            fill.setColorAt(0, QColor(self.colors[0]))
            fill.setColorAt(1, QColor(self.colors[1]))
            p.setBrush(QBrush(fill))
            p.setPen(QPen(_glow_color("#FFFFFF", 0.35), 1.0))
            p.drawEllipse(r)
        else:
            p.setBrush(_glow_color(self.pal.text, 0.10))
            p.setPen(QPen(_glow_color(self.pal.glow, 0.6), 1.2))
            p.drawEllipse(r)
        p.drawPixmap(int(r.center().x() - 11), int(r.center().y() - 11), self.pix)


class HotkeyButton(QPushButton):
    """Click it, then press a key combination."""

    captured = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Hotkey")
        self.setCursor(Qt.PointingHandCursor)
        self._listening = False
        self._value = ""
        self.clicked.connect(self._listen)

    def set_value(self, text: str) -> None:
        self._value = text
        self.setText(text or "None")

    def _listen(self) -> None:
        self._listening = True
        self.setText("Press a key…")
        self.setProperty("listening", True)
        repolish(self)
        self.grabKeyboard()

    def _done(self, text: str | None) -> None:
        self.releaseKeyboard()
        self._listening = False
        self.setProperty("listening", False)
        repolish(self)
        if text is not None:
            self.set_value(text)
            self.captured.emit(text)
        else:
            self.set_value(self._value)

    def keyPressEvent(self, event) -> None:
        if not self._listening:
            return super().keyPressEvent(event)
        key = event.key()
        if key == Qt.Key_Escape:
            self._done(None)
            return
        if key in (Qt.Key_Backspace,):
            self._done("")
            return
        if key in (Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta):
            return
        text = hotkeys.from_qt(key, event.modifiers())
        if text:
            self._done(text)
        else:
            self.setText("Use F1–F24, or Ctrl/Alt/Shift + a key")

    def focusOutEvent(self, event) -> None:
        if self._listening:
            self._done(None)
        super().focusOutEvent(event)


class ColorPicker(QWidget):
    changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.swatch = QPushButton()
        self.swatch.setFixedSize(30, 26)
        self.swatch.setCursor(Qt.PointingHandCursor)
        self.edit = QLineEdit()
        self.edit.setMaxLength(7)
        self.edit.setFixedWidth(90)
        lay.addWidget(self.swatch)
        lay.addWidget(self.edit)
        lay.addStretch(1)
        self.swatch.clicked.connect(self._pick)
        self.edit.editingFinished.connect(lambda: self.changed.emit(self.edit.text().strip()))

        self.edit.setPlaceholderText("Blue to violet")

    def set_value(self, value: str) -> None:
        self.edit.setText(value)
        if value:
            self.swatch.setStyleSheet(f"background: {value}; border-radius: 13px; border: 1px solid #888;")
        else:   # empty = the theme's own color
            self.swatch.setStyleSheet("background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #3F6FF0, "
                                      "stop:1 #7B4DFF); border-radius: 13px; border: 1px solid #888;")
        self.swatch.setToolTip("Pick a color" if value else "Using the usual blue to violet. Click to pick your own.")

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor(self.edit.text() or "#3F6FF0"), self, "Pick a color")
        if c.isValid():
            self.set_value(c.name().upper())
            self.changed.emit(c.name().upper())


class ImagePicker(QWidget):
    """A picture file on this PC: its name, plus Choose and Clear buttons."""

    changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.name = label("", "Muted")
        self.name.setTextFormat(Qt.PlainText)
        self.choose = QPushButton("Choose…")
        self.choose.setObjectName("Outline")
        self.clear = QPushButton("Clear")
        lay.addWidget(self.choose)
        lay.addWidget(self.clear)
        lay.addWidget(self.name, 1)
        self.choose.clicked.connect(self._pick)
        self.clear.clicked.connect(lambda: self.changed.emit(""))
        self.value = ""

    def set_value(self, value: str) -> None:
        from pathlib import Path
        self.value = value
        self.name.setText(Path(value).name if value else "None (painted ocean)")
        self.name.setToolTip(value)
        self.clear.setEnabled(bool(value))

    def _pick(self) -> None:
        from pathlib import Path
        start = str(Path(self.value).parent) if self.value else str(Path.home() / "Pictures")
        path, _ = QFileDialog.getOpenFileName(self, "Choose a background picture", start,
                                              "Pictures (*.png *.jpg *.jpeg *.webp *.bmp)")
        if path:
            self.set_value(path)
            self.changed.emit(path)


class SettingRow(QFrame):
    """One setting: name, info button, control, value box, summary line, expandable tip, reset link."""

    changed = Signal(str, object)  # setting path, new value

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        paint_glass(self, p, radius=14, strength=0.8)

    def __init__(self, setting: Setting, pal: theme.Palette, parent=None):
        super().__init__(parent)
        self.s = setting
        self.pal = pal
        self.setObjectName("SettingRow")
        self._value: Any = setting.default
        self._updating = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 12, 16, 12)
        outer.setSpacing(4)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(12)
        outer.addLayout(self.grid)

        name_box = QHBoxLayout()
        name_box.setContentsMargins(0, 0, 0, 0)
        name_box.setSpacing(6)
        name = label(setting.name)
        name.setStyleSheet("font-weight: 600;")
        name_box.addWidget(name)
        self.info = QPushButton("i")
        self.info.setObjectName("Info")
        self.info.setCursor(Qt.PointingHandCursor)
        self.info.setToolTip(setting.details)
        self.info.setAccessibleName(f"More about {setting.name}")
        self.info.clicked.connect(self._toggle_tip)
        name_box.addWidget(self.info)
        name_box.addStretch(1)
        self.reset_link = QPushButton("Reset")
        self.reset_link.setObjectName("Link")
        self.reset_link.setCursor(Qt.PointingHandCursor)
        self.reset_link.setToolTip(f"Back to the default: {setting.format_value(setting.default)}")
        self.reset_link.clicked.connect(lambda: self._emit(self.s.default, update_controls=True))
        name_box.addWidget(self.reset_link)
        name_w = QWidget()
        name_w.setLayout(name_box)
        name_w.setMinimumWidth(min(max(200, name_w.sizeHint().width()), 330))
        name_w.setMaximumWidth(330)
        self.grid.addWidget(name_w, 0, 0)

        self.control = self._build_control()
        self.grid.addWidget(self.control, 0, 1)
        self.grid.setColumnStretch(1, 1)

        self.summary = label(setting.summary, "Muted", wrap=True)
        outer.addWidget(self.summary)
        self.tip = label(f"{setting.details} {setting.describe_range()}", "Tip", wrap=True)
        self.tip.hide()
        outer.addWidget(self.tip)

    # ----------------------------------------------------------- controls
    def _build_control(self) -> QWidget:
        s = self.s
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        t = s.type
        if t == "bool":
            self.toggle = ToggleSwitch(self.pal)
            self.toggle.toggled.connect(lambda on: self._emit(on))
            lay.addWidget(self.toggle)
            self.state_label = label("", "Muted")
            lay.addWidget(self.state_label)
            lay.addStretch(1)
        elif t in ("int", "float"):
            self.slider = QSlider(Qt.Horizontal)
            self.slider.setCursor(Qt.PointingHandCursor)
            steps = int(round((s.max - s.min) / (s.step or 1)))
            self.slider.setRange(0, steps)
            self.slider.setPageStep(max(1, steps // 10))
            self.slider.setAccessibleName(s.name)
            if t == "int":
                self.spin = QSpinBox()
                self.spin.setRange(int(s.min), int(s.max))
            else:
                self.spin = QDoubleSpinBox()
                self.spin.setDecimals(2)
                self.spin.setRange(s.min, s.max)
            self.spin.setSingleStep(s.step or 1)
            self.spin.setFixedWidth(100)
            if s.unit:
                self.spin.setSuffix(f" {s.unit}")
            self.spin.setAccessibleName(f"{s.name} value")
            self.slider.valueChanged.connect(self._slider_moved)
            self.slider.sliderReleased.connect(lambda: self._emit(self.spin.value()))
            self.spin.editingFinished.connect(lambda: self._emit(self.spin.value(), update_controls=True))
            lay.addWidget(self.slider, 1)
            lay.addWidget(self.spin)
        elif t == "choice":
            self.combo = QComboBox()
            for value, text in s.options:
                self.combo.addItem(text, value)
            self.combo.currentIndexChanged.connect(lambda _i: self._emit(self.combo.currentData()))
            lay.addWidget(self.combo)
            lay.addStretch(1)
        elif t in ("rod", "enchant", "enchant2", "affix"):
            self.combo = QComboBox()
            self.combo.setEditable(True)
            self.combo.setInsertPolicy(QComboBox.NoInsert)
            if t == "rod":
                for r in rods.rods():
                    self.combo.addItem(r.name, r.name)
            else:
                self.combo.addItem("None", "")
                if t == "enchant":
                    items = rods.main_enchants()
                elif t == "enchant2":
                    items = rods.enchants("secondary")
                else:
                    items = rods.affixes(s.key.removeprefix("affix_"))
                for e in items:
                    self.combo.addItem(f"{e.name}  ·  {e.category.replace('_', ' ')}", e.name)
            comp = self.combo.completer()
            comp.setFilterMode(Qt.MatchContains)
            comp.setCompletionMode(QCompleter.PopupCompletion)
            self.combo.setMinimumWidth(260)
            self.combo.activated.connect(lambda _i: self._emit(self.combo.currentData()))
            self.combo.lineEdit().editingFinished.connect(self._combo_typed)
            lay.addWidget(self.combo)
            lay.addStretch(1)
        elif t == "color":
            self.color = ColorPicker()
            self.color.changed.connect(lambda v: self._emit(v))
            lay.addWidget(self.color)
        elif t == "image":
            self.image = ImagePicker()
            self.image.changed.connect(lambda v: self._emit(v))
            lay.addWidget(self.image, 1)
        elif t in ("appraise_mutations", "relic_mutations"):
            from fisch_macro.ui.mutation_picker import MutationPicker
            self.mutations = MutationPicker(t)
            self.mutations.changed.connect(lambda v: self._emit(v))
            lay.addWidget(self.mutations, 1)
        elif t == "events":
            from fisch_macro.ui.event_picker import EventPicker
            self.events = EventPicker()
            self.events.changed.connect(lambda v: self._emit(v))
            lay.addWidget(self.events, 1)
        elif t == "text":
            self.text = QLineEdit()
            self.text.setMaxLength(300)
            self.text.setPlaceholderText(s.summary[:80])
            self.text.setAccessibleName(s.name)
            self.text.editingFinished.connect(lambda: self._emit(self.text.text(), update_controls=True))
            lay.addWidget(self.text, 1)
        elif t == "hotkey":
            self.hotkey = HotkeyButton()
            self.hotkey.captured.connect(lambda v: self._emit(v))
            lay.addWidget(self.hotkey)
            lay.addStretch(1)
        elif t == "region":
            self.region = []
            lay.setDirection(QHBoxLayout.TopToBottom)
            spins = QHBoxLayout()
            spins.setSpacing(8)
            lay.addLayout(spins)
            for part in ("x", "y", "width", "height"):
                sp = QSpinBox()
                sp.setRange(0, 16000)
                sp.setPrefix(f"{part[0]} ")
                sp.setFixedWidth(84)
                sp.setAccessibleName(f"Capture region {part}")
                sp.editingFinished.connect(lambda: self._emit([w.value() for w in self.region]))
                self.region.append(sp)
                spins.addWidget(sp)
            spins.addStretch(1)
            self.pick_button = QPushButton("Pick region on screen")
            self.pick_button.setObjectName("Outline")
            lay.addWidget(self.pick_button, 0, Qt.AlignLeft)
        return box

    def _combo_typed(self) -> None:
        idx = self.combo.findText(self.combo.currentText(), Qt.MatchStartsWith)
        if idx >= 0:
            self.combo.setCurrentIndex(idx)
            self._emit(self.combo.itemData(idx))
        else:
            self.set_value(self._value)

    def _slider_moved(self, pos: int) -> None:
        if self._updating:
            return
        value = self.s.min + pos * (self.s.step or 1)
        self.spin.blockSignals(True)
        self.spin.setValue(value if self.s.type == "float" else int(round(value)))
        self.spin.blockSignals(False)
        if not self.slider.isSliderDown():
            self._emit(self.spin.value())

    def _toggle_tip(self) -> None:
        self.tip.setVisible(not self.tip.isVisible())

    def _emit(self, value: Any, update_controls: bool = False) -> None:
        if self._updating:
            return
        try:
            value = self.s.coerce(value)
        except ValueError:
            self.set_value(self._value)
            return
        is_new = value != self._value
        if update_controls:
            self.set_value(value)          # this sets _value too, so compare first
        if is_new:
            self._value = value
            self._sync_reset()
            self.changed.emit(self.s.path, value)

    # ------------------------------------------------------------- update
    def set_value(self, value: Any) -> None:
        self._updating = True
        self._value = value
        t = self.s.type
        try:
            if t == "bool":
                self.toggle.setChecked(bool(value))
                self.state_label.setText("On" if value else "Off")
            elif t in ("int", "float"):
                self.spin.setValue(value)
                self.slider.setValue(int(round((value - self.s.min) / (self.s.step or 1))))
            elif t in ("choice", "rod", "enchant", "enchant2", "affix"):
                idx = self.combo.findData(value)
                self.combo.setCurrentIndex(max(idx, 0))
            elif t == "color":
                self.color.set_value(value)
            elif t == "image":
                self.image.set_value(value)
            elif t == "hotkey":
                self.hotkey.set_value(value)
            elif t == "text":
                self.text.setText(value)
            elif t == "events":
                self.events.set_value(value)
            elif t in ("appraise_mutations", "relic_mutations"):
                self.mutations.set_value(value)
            elif t == "region":
                for sp, v in zip(self.region, value):
                    sp.setValue(v)
        finally:
            self._updating = False
        self._sync_reset()

    def _sync_reset(self) -> None:
        self.reset_link.setVisible(self._value != self.s.default)
        if self.s.type == "bool":
            self.state_label.setText("On" if self._value else "Off")

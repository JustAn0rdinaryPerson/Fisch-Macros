"""Reusable widgets: cards, stat tiles, charts, the toggle switch and setting rows."""
from __future__ import annotations

import html
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QColorDialog, QComboBox, QCompleter, QDoubleSpinBox, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from fisch_macro.core import hotkeys, rods
from fisch_macro.core.state import MacroState
from fisch_macro.settings.schema import Setting
from fisch_macro.ui import theme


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


def repolish(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)


class Card(QFrame):
    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(14, 12, 14, 14)
        self.body.setSpacing(8)
        if title:
            self.title = label(title, "CardTitle")
            self.body.addWidget(self.title)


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


class LineChart(QWidget):
    """Simple line chart of catches per time bucket."""

    def __init__(self, pal: theme.Palette, height: int = 150, show_axis: bool = True, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.values: list[int] = []
        self.show_axis = show_axis
        self.setMinimumHeight(height)

    def set_values(self, values: list[int]) -> None:
        self.values = values
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        left = 26 if self.show_axis else 2
        bottom_pad = 18 if self.show_axis else 2
        r = QRectF(left, 6, self.width() - left - 4, self.height() - 6 - bottom_pad)
        top = max(self.values + [4])
        p.setPen(QPen(QColor(self.pal.grid), 1))
        for i in range(3):
            y = r.top() + r.height() * i / 2
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            if self.show_axis:
                p.setPen(QColor(self.pal.faint))
                p.drawText(QRectF(0, y - 8, left - 6, 16), Qt.AlignRight | Qt.AlignVCenter,
                           str(round(top * (1 - i / 2))))
                p.setPen(QPen(QColor(self.pal.grid), 1))
        p.setPen(QPen(QColor(self.pal.border), 1))
        p.drawLine(QPointF(r.left(), r.bottom()), QPointF(r.right(), r.bottom()))
        if self.show_axis:
            p.setPen(QColor(self.pal.faint))
            p.drawText(QRectF(r.left(), r.bottom() + 2, 120, 16), Qt.AlignLeft, "2 h ago")
            p.drawText(QRectF(r.right() - 120, r.bottom() + 2, 120, 16), Qt.AlignRight, "now")
        if len(self.values) < 2:
            return
        n = len(self.values)
        pts = [QPointF(r.left() + r.width() * i / (n - 1), r.bottom() - r.height() * v / top)
               for i, v in enumerate(self.values)]
        fill = QPainterPath(QPointF(pts[0].x(), r.bottom()))
        for pt in pts:
            fill.lineTo(pt)
        fill.lineTo(pts[-1].x(), r.bottom())
        c = QColor(self.pal.seafoam)
        c.setAlphaF(0.15)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawPath(fill)
        p.setPen(QPen(QColor(self.pal.seafoam), 2.5))
        p.setBrush(Qt.NoBrush)
        p.drawPolyline(pts)


class Donut(QWidget):
    def __init__(self, pal: theme.Palette, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.ok = 0
        self.bad = 0
        self.setFixedSize(110, 110)

    def set_counts(self, ok: int, bad: int) -> None:
        self.ok, self.bad = ok, bad
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(12, 12, 86, 86)
        total = self.ok + self.bad
        pen = QPen(QColor(self.pal.coral if total else self.pal.grid), 16)
        pen.setCapStyle(Qt.FlatCap)
        p.setPen(pen)
        p.drawArc(r, 0, 360 * 16)
        if total:
            pen.setColor(QColor(self.pal.seafoam))
            p.setPen(pen)
            p.drawArc(r, 90 * 16, -int(360 * 16 * self.ok / total))
        p.setPen(QColor(self.pal.text))
        p.setFont(theme.heading_font(16))
        p.drawText(r, Qt.AlignCenter, f"{round(100 * self.ok / total)}%" if total else "–")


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

    def set_value(self, value: str) -> None:
        self.edit.setText(value)
        self.swatch.setStyleSheet(f"background: {value}; border-radius: 6px; border: 1px solid #888;")

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor(self.edit.text()), self, "Pick a color")
        if c.isValid():
            self.set_value(c.name().upper())
            self.changed.emit(c.name().upper())


class SettingRow(QFrame):
    """One setting: name, info button, control, value box, summary line, expandable tip, reset link."""

    changed = Signal(str, object)  # setting path, new value

    def __init__(self, setting: Setting, pal: theme.Palette, parent=None):
        super().__init__(parent)
        self.s = setting
        self.pal = pal
        self.setObjectName("SettingRow")
        self._value: Any = setting.default
        self._updating = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(4)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(12)
        outer.addLayout(self.grid)

        name_box = QHBoxLayout()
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
        name_w.setMinimumWidth(200)
        name_w.setMaximumWidth(260)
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
        elif t in ("rod", "enchant", "enchant2"):
            self.combo = QComboBox()
            self.combo.setEditable(True)
            self.combo.setInsertPolicy(QComboBox.NoInsert)
            if t == "rod":
                for r in rods.rods():
                    self.combo.addItem(r.name, r.name)
            else:
                self.combo.addItem("None", "")
                for e in rods.enchants("primary" if t == "enchant" else "secondary"):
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
        elif t == "hotkey":
            self.hotkey = HotkeyButton()
            self.hotkey.captured.connect(lambda v: self._emit(v))
            lay.addWidget(self.hotkey)
            lay.addStretch(1)
        elif t == "region":
            self.region = []
            for part in ("x", "y", "width", "height"):
                sp = QSpinBox()
                sp.setRange(0, 16000)
                sp.setPrefix(f"{part[0]} ")
                sp.setFixedWidth(84)
                sp.setAccessibleName(f"Capture region {part}")
                sp.editingFinished.connect(lambda: self._emit([w.value() for w in self.region]))
                self.region.append(sp)
                lay.addWidget(sp)
            self.pick_button = QPushButton("Pick region on screen")
            self.pick_button.setObjectName("Outline")
            lay.addWidget(self.pick_button)
            lay.addStretch(1)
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
        if update_controls:
            self.set_value(value)
        if value != self._value:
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
            elif t in ("choice", "rod", "enchant", "enchant2"):
                idx = self.combo.findData(value)
                self.combo.setCurrentIndex(max(idx, 0))
            elif t == "color":
                self.color.set_value(value)
            elif t == "hotkey":
                self.hotkey.set_value(value)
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

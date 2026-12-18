"""Mouse wheel only scrolls pages, never changes a setting.

Qt lets the wheel change a drop-down, number box or slider when the pointer is
over it, which is easy to do by accident while scrolling a long page. This
filter, installed once on the application, stops that: the wheel over one of
those controls scrolls the page around it instead. Clicking and typing still
work as before, and an open drop-down list still scrolls normally.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import (
    QAbstractScrollArea, QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox, QScrollBar, QWidget,
)


def _guarded(obj: QObject) -> bool:
    if isinstance(obj, QScrollBar):
        return False
    return isinstance(obj, (QComboBox, QAbstractSpinBox, QAbstractSlider))


def _scroll_area(widget: QWidget) -> QAbstractScrollArea | None:
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QAbstractScrollArea):
            return parent
        parent = parent.parentWidget()
    return None


class WheelGuard(QObject):
    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt name)
        if event.type() != QEvent.Wheel or not _guarded(obj):
            return False
        area = _scroll_area(obj)
        if area is not None:
            viewport = area.viewport()
            pos = viewport.mapFromGlobal(event.globalPosition().toPoint())
            forwarded = QWheelEvent(
                pos.toPointF(), event.globalPosition(), event.pixelDelta(), event.angleDelta(),
                event.buttons(), event.modifiers(), event.phase(), event.inverted(), event.source(),
            )
            QApplication.sendEvent(viewport, forwarded)
        return True        # the control itself never sees the wheel


_guard: WheelGuard | None = None


def install(app: QApplication) -> WheelGuard:
    """Install the guard on the app (safe to call more than once)."""
    global _guard
    if _guard is None:
        _guard = WheelGuard(app)
        app.installEventFilter(_guard)
    return _guard

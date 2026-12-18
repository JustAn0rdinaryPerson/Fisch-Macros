"""The mouse wheel scrolls the page and never changes a setting."""
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDoubleSpinBox, QScrollArea, QSlider, QSpinBox, QVBoxLayout, QWidget,
)


def wheel(widget, steps=-1):
    local = QPointF(widget.width() / 2, widget.height() / 2)
    glob = QPointF(widget.mapToGlobal(local.toPoint()))
    ev = QWheelEvent(local, glob, QPoint(), QPoint(0, 120 * steps), Qt.NoButton, Qt.NoModifier,
                     Qt.NoScrollPhase, False)
    QApplication.sendEvent(widget, ev)


def test_wheel_scrolls_page_not_settings(qapp):
    from fisch_macro.ui import wheel_guard
    wheel_guard.install(qapp)

    area = QScrollArea()
    area.setWidgetResizable(True)
    inner = QWidget()
    lay = QVBoxLayout(inner)
    combo = QComboBox(); combo.addItems(["a", "b", "c"])
    editable = QComboBox(); editable.setEditable(True); editable.addItems(["x", "y", "z"])
    spin = QSpinBox(); spin.setRange(0, 100); spin.setValue(50)
    dspin = QDoubleSpinBox(); dspin.setRange(0, 10); dspin.setValue(5)
    slider = QSlider(Qt.Horizontal); slider.setRange(0, 100); slider.setValue(50)
    for w in (combo, editable, spin, dspin, slider):
        lay.addWidget(w)
    lay.addSpacing(3000)
    area.setWidget(inner)
    area.resize(300, 300)
    area.show()
    qapp.processEvents()

    bar = area.verticalScrollBar()
    assert bar.maximum() > 0
    for w in (combo, editable, spin, dspin, slider):
        w.setFocus()
        before = bar.value()
        wheel(w)
        qapp.processEvents()
        assert bar.value() > before, type(w).__name__
    wheel(editable.lineEdit())
    assert combo.currentIndex() == 0
    assert editable.currentIndex() == 0
    assert spin.value() == 50
    assert dspin.value() == 5
    assert slider.value() == 50

    # The page's own scrollbar still works with the wheel.
    bar.setValue(0)
    wheel(bar)
    assert bar.value() > 0
    area.close()

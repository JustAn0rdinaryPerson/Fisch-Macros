"""Full-screen overlay to drag a capture region over the game."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget


class RegionPicker(QWidget):
    """Covers every screen; drag a box, release to accept, Esc to cancel.

    Emits the region in physical screen pixels (what screen capture uses),
    so it stays right with Windows display scaling.
    """

    picked = Signal(list)   # [x, y, width, height]
    cancelled = Signal()

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setCursor(Qt.CrossCursor)
        geo = QRect()
        for screen in QGuiApplication.screens():
            geo = geo.united(screen.geometry())
        self.setGeometry(geo)
        self._start: QPoint | None = None
        self._end: QPoint | None = None

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(2, 17, 32, 110))
        p.setPen(QColor("#E8F7FF"))
        p.drawText(self.rect().adjusted(0, 40, 0, 0), Qt.AlignHCenter | Qt.AlignTop,
                   "Drag a box over the shake and reel area of Roblox. Release to save, Esc to cancel.")
        if self._start and self._end:
            r = QRect(self._start, self._end).normalized()
            p.setCompositionMode(QPainter.CompositionMode_Clear)
            p.fillRect(r, Qt.transparent)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            p.setPen(QPen(QColor("#4FE3C8"), 2))
            p.drawRect(r)
            phys = self._physical(r)
            p.drawText(r.bottomLeft() + QPoint(4, 18), f"{phys[2]} × {phys[3]} at {phys[0]}, {phys[1]}")

    def _physical(self, r: QRect) -> list[int]:
        glob = r.translated(self.geometry().topLeft())
        screen = QGuiApplication.screenAt(glob.center()) or QGuiApplication.primaryScreen()
        ratio = screen.devicePixelRatio()
        sg = screen.geometry()
        x = sg.x() + (glob.x() - sg.x()) * ratio
        y = sg.y() + (glob.y() - sg.y()) * ratio
        return [max(0, round(x)), max(0, round(y)), round(glob.width() * ratio), round(glob.height() * ratio)]

    def mousePressEvent(self, e) -> None:
        self._start = self._end = e.position().toPoint()
        self.update()

    def mouseMoveEvent(self, e) -> None:
        if self._start:
            self._end = e.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, e) -> None:
        if not self._start:
            return
        r = QRect(self._start, e.position().toPoint()).normalized()
        if r.width() < 20 or r.height() < 20:
            self._start = self._end = None
            self.update()
            return
        self.picked.emit(self._physical(r))
        self.close()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Escape:
            self.cancelled.emit()
            self.close()

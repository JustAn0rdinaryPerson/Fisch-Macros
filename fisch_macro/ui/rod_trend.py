"""A small line chart: catch rate and centering score of one rod, day by day.

Both are shares (0 to 100%), so they share one axis. Colors are the first two slots of a
color-blind-safe categorical palette, with a legend and labels at the line ends so color is never
the only cue. Hover a day to see its numbers.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from fisch_macro.core.history import RodDay
from fisch_macro.ui import theme

SERIES = {"dark": ("#338CED", "#E76624"), "light": ("#257DE0", "#F47230")}


def _is_light(pal) -> bool:
    return not pal.dark


class RodTrendChart(QWidget):
    def __init__(self, pal, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.days: list[RodDay] = []
        self.setMinimumHeight(190)
        self.setMouseTracking(True)

    def set_days(self, days: list[RodDay]) -> None:
        self.days = days
        self.update()

    def colors(self) -> tuple[QColor, QColor]:
        a, b = SERIES["light" if _is_light(self.pal) else "dark"]
        return QColor(a), QColor(b)

    def _plot(self) -> QRectF:
        return QRectF(40, 30, max(10, self.width() - 40 - 96), max(10, self.height() - 30 - 24))

    def _x(self, r: QRectF, i: int) -> float:
        n = len(self.days)
        return r.center().x() if n < 2 else r.left() + r.width() * i / (n - 1)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self._plot()
        faint = QColor(self.pal.faint)
        grid = QColor(self.pal.text)
        grid.setAlphaF(0.12)
        for v in (0, 50, 100):
            y = r.bottom() - r.height() * v / 100
            p.setPen(QPen(grid, 1, Qt.SolidLine if v == 0 else Qt.DashLine))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(faint)
            theme.draw_outlined_text(p, QRectF(0, y - 8, r.left() - 6, 16), Qt.AlignRight | Qt.AlignVCenter, f"{v}%")
        rate_c, cent_c = self.colors()
        # legend, one row above the plot
        x = r.left()
        for name, c in (("Catch rate", rate_c), ("Fish centered in bar", cent_c)):
            p.setPen(QPen(c, 2))
            p.drawLine(QPointF(x, 13), QPointF(x + 16, 13))
            p.setPen(QColor(self.pal.text))
            theme.draw_outlined_text(p, QRectF(x + 22, 4, 170, 18), Qt.AlignLeft | Qt.AlignVCenter, name)
            x += 200
        if not self.days:
            p.setPen(faint)
            theme.draw_outlined_text(p, r, Qt.AlignCenter, "No reels with this rod in these dates yet.")
            return
        p.setPen(faint)
        theme.draw_outlined_text(p, QRectF(r.left(), r.bottom() + 4, 120, 16), Qt.AlignLeft,
                                 time.strftime("%b %d", time.localtime(self.days[0].day)))
        theme.draw_outlined_text(p, QRectF(r.right() - 120, r.bottom() + 4, 120, 16), Qt.AlignRight,
                                 time.strftime("%b %d", time.localtime(self.days[-1].day)))
        ends = []
        for getter, c, name in ((lambda d: d.rate, rate_c, "Catch rate"),
                                (lambda d: d.centered, cent_c, "Centered")):
            pts = [(QPointF(self._x(r, i), r.bottom() - r.height() * v)) for i, d in enumerate(self.days)
                   if (v := getter(d)) is not None]
            if not pts:
                continue
            path = QPainterPath(pts[0])
            for pt in pts[1:]:
                path.lineTo(pt)
            p.setPen(QPen(c, 2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
            p.setPen(QPen(QColor(self.pal.panel), 2))         # a surface ring around each dot
            p.setBrush(c)
            for pt in pts:
                p.drawEllipse(pt, 4, 4)
            last = pts[-1]
            ends.append([last.y(), f"{name} {round(100 * (r.bottom() - last.y()) / r.height())}%"])
        if len(ends) == 2 and abs(ends[0][0] - ends[1][0]) < 18:      # keep the end labels apart
            mid = (ends[0][0] + ends[1][0]) / 2
            up, down = sorted(ends, key=lambda e: e[0])
            up[0], down[0] = mid - 9, mid + 9
        p.setPen(QColor(self.pal.text))
        for y, text in ends:
            theme.draw_outlined_text(p, QRectF(r.right() + 8, y - 9, 92, 18), Qt.AlignLeft | Qt.AlignVCenter, text)

    def mouseMoveEvent(self, e) -> None:
        if not self.days:
            return
        r = self._plot()
        i = min(range(len(self.days)), key=lambda k: abs(self._x(r, k) - e.position().x()))
        d = self.days[i]
        cent = "not measured" if d.centered is None else f"{d.centered * 100:.0f}%"
        QToolTip.showText(e.globalPosition().toPoint(),
                          f"{time.strftime('%a %b %d', time.localtime(d.day))}\n"
                          f"Caught {d.caught} of {d.reels} ({d.rate * 100:.0f}%)\nFish centered in bar: {cent}", self)

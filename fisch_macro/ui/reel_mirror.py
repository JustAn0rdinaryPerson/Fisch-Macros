"""Reel mirror (F4): a plain copy of the reel drawn on the screen just above the real one.

The game's reel is busy (see-through track, arrows, effects, gradients). The mirror redraws it
in plain shapes so it is easy to see what the macro is doing:

- a black track the size of the real one,
- a white block where the macro READ your bar in this frame (missing when it couldn't read it),
- a grey line where it read the fish, and a thin blue line where it thinks the fish is,
- a green outline where the macro THINKS your bar is (what it steers on; it keeps going for a
  moment when a frame can't be read),
- an arrow showing which way it is pushing the bar (right while it holds the button).

Like the live overlay it is see-through, clicks go straight through it, and screen captures leave
it out, so the macro never reads its own drawing. If Windows can't leave it out, it won't open.
"""
from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF

from fisch_macro.core.trackview import ReelSample, TrackStats
from fisch_macro.ui.overlay import LiveOverlay

log = logging.getLogger("fisch_macro")

TRACK_FILL = QColor(0, 0, 0)
BAR_FILL = QColor(255, 255, 255)
FISH_READ = QColor(70, 70, 78)
FISH_GUESS = QColor(40, 140, 255)
GUESS = QColor(40, 230, 60)
ARROW = QColor(90, 90, 96)
LIFT = 3.7          # the mirror's top sits this many track heights above the real track's top


def mirror_rect(top: float, bottom: float, left: float, right: float) -> tuple[float, float, float, float]:
    """Where the mirror of a track (given in screen-local pixels) is drawn: x, y, w, h."""
    h = max(6.0, bottom - top)
    y = max(0.0, top - LIFT * h)
    return left, y, max(1.0, right - left), h


class ReelMirror(LiveOverlay):
    """Draws the mirror; everything else (click-through, capture exclusion) is the live overlay's."""

    def __init__(self, controller, parent=None):
        super().__init__(controller, parent)
        self.setWindowTitle("Fischy Macro reel mirror")
        self.stats = [TrackStats(), TrackStats()]

    def showEvent(self, e):
        # The live overlay's own check would name itself in the warning; say what closed here.
        super(LiveOverlay, self).showEvent(e)
        from fisch_macro.ui.reel_view import exclude_from_capture
        self.excluded = exclude_from_capture(self)
        if sys.platform == "win32" and not self.excluded:
            log.warning("The reel mirror (F4) can't be hidden from screen captures on this version of Windows, "
                        "so it was closed (the macro would read its drawing as a reel).")
            self.close()

    def add(self, s: ReelSample) -> None:
        if s.ended:
            for st in self.stats:
                st.clear()
        else:
            for i, r in enumerate(s.readings[:2]):
                self.stats[i].add(s.t, r, s.held[i] if i < len(s.held) else False)
        super().add(s)

    def paintEvent(self, _e):
        s = self.sample
        if s is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for i in range(min(2, max(len(s.readings), len(s.guesses)))):
            r = s.readings[i] if i < len(s.readings) else None
            g = s.guesses[i] if i < len(s.guesses) else None
            held = s.held[i] if i < len(s.held) else False
            self._draw_mirror(p, s, r, g, held, self.stats[i].summary())

    def _x(self, s: ReelSample, x: float, y: float) -> float:
        return self._local(s, x, y)[0]

    def _draw_mirror(self, p: QPainter, s: ReelSample, r, g, held: bool, stats: dict) -> None:
        t = (g or r).track if (g or r) is not None else None
        if t is None:
            return
        a, b = self._local(s, t.left, t.top), self._local(s, t.right, t.bottom)
        if a is None or b is None:
            return
        x, y, w, h = mirror_rect(a[1], b[1], a[0], b[0])
        p.setPen(Qt.NoPen)
        p.setBrush(TRACK_FILL)
        p.drawRect(QRectF(x, y, w, h))
        if r is not None and r.bar_left is not None and r.bar_right is not None:
            l, rr = self._x(s, r.bar_left, t.top), self._x(s, r.bar_right, t.top)
            p.setBrush(BAR_FILL)
            p.drawRect(QRectF(l, y, rr - l, h))
        if r is not None and r.fish_x is not None:
            fx = self._x(s, r.fish_x, t.top)
            p.setBrush(FISH_READ)
            p.drawRect(QRectF(fx - 3, y, 6, h))
        if g is not None:
            if g.fish_x is not None:
                p.setPen(QPen(FISH_GUESS, 2))
                fx = self._x(s, g.fish_x, t.top)
                p.drawLine(QPointF(fx, y), QPointF(fx, y + h))
            if g.bar_left is not None and g.bar_right is not None:
                l, rr = self._x(s, g.bar_left, t.top), self._x(s, g.bar_right, t.top)
                inset = h * 0.3
                p.setPen(QPen(GUESS, 2))
                p.setBrush(Qt.NoBrush)
                p.drawRect(QRectF(l, y + inset, rr - l, h - 2 * inset))
                self._arrow(p, (l + rr) / 2, y + h / 2, h * 0.45, held)
        self._caption(p, x, y, w, stats)

    @staticmethod
    def _arrow(p: QPainter, cx: float, cy: float, size: float, right: bool) -> None:
        d = 1 if right else -1
        p.setPen(QPen(ARROW, max(2.0, size / 4), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawLine(QPointF(cx - d * size, cy), QPointF(cx + d * size, cy))
        p.drawPolyline(QPolygonF([QPointF(cx + d * size * 0.2, cy - size * 0.7),
                                  QPointF(cx + d * size, cy),
                                  QPointF(cx + d * size * 0.2, cy + size * 0.7)]))

    def _caption(self, p: QPainter, x: float, y: float, w: float, stats: dict) -> None:
        def pct(v):
            return "-" if v is None else f"{round(v * 100)}%"
        text = f"Bar and fish read {pct(stats['found'])}   Fish in bar {pct(stats['inside'])}"
        f = QFont(self.font())
        f.setPointSizeF(8.5)
        f.setBold(True)
        p.setFont(f)
        box = QRectF(x, max(0.0, y - 20), w, 18)
        p.setPen(QColor(0, 0, 0, 200))
        p.drawText(box.translated(1, 1), Qt.AlignLeft | Qt.AlignVCenter, text)
        p.setPen(QColor(255, 255, 255))
        p.drawText(box, Qt.AlignLeft | Qt.AlignVCenter, text)


def toggle_mirror(controller, current: ReelMirror | None) -> ReelMirror | None:
    """Opens the mirror, or closes it if it is open. Returns the open mirror, or None."""
    if current is not None:
        try:
            if current.isVisible():
                current.close()
                return None
        except RuntimeError:
            pass
    m = ReelMirror(controller)
    m.show()
    try:
        return m if m.isVisible() else None
    except RuntimeError:
        return None

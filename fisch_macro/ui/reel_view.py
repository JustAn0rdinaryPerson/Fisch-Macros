"""Reel tracking: a small live window that shows what the macro reads during the reel minigame.

On top: the latest picture of the reel with what the macro found drawn over it (the track, your
bar, the fish, and whether the mouse button is held). Below: the last few seconds as a graph
(your bar as a band, the fish as a line), and how well it is tracking: how often the reel was
read, how often the fish sat inside your bar, and how often the button changed.

Opened with the Reel tracking hotkey (F4 by default) or the button under Fishing setup > Detection.
The window is left out of screen captures, so the macro never sees it, even over the game.
Nothing is clicked in the game.
"""
from __future__ import annotations

import ctypes
import sys

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from fisch_macro.core.trackview import ReelSample, TrackStats

GRAPH_S = 6.0
BG = QColor(12, 18, 28)
TRACK = QColor(95, 227, 245)
BAR = QColor(120, 230, 140)
FISH = QColor(255, 159, 107)
TEXT = QColor(220, 230, 240)
MUTED = QColor(140, 155, 170)
WDA_EXCLUDEFROMCAPTURE = 0x11


def exclude_from_capture(widget: QWidget) -> bool:
    """Keeps a window out of screenshots and screen captures (Windows 10 2004 and newer)."""
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.user32.SetWindowDisplayAffinity(int(widget.winId()), WDA_EXCLUDEFROMCAPTURE))
    except (AttributeError, OSError):
        return False


def _qimage(img: np.ndarray) -> QImage:
    rgb = np.ascontiguousarray(img[:, :, :3][:, :, ::-1])
    h, w = rgb.shape[:2]
    return QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()


class ReelView(QWidget):
    def __init__(self, controller, parent=None):
        super().__init__(parent, Qt.Window | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Reel tracking")
        self.resize(720, 420)
        self.setMinimumSize(420, 300)
        self.controller = controller
        self.sample: ReelSample | None = None
        self.qimg: QImage | None = None
        self.stats = [TrackStats(), TrackStats()]
        self.history: list[list[tuple[float, tuple | None, float | None]]] = [[], []]
        self.reeling = False
        controller.reel_sample.connect(self.add)
        controller.set_view(True)

    def showEvent(self, e):
        super().showEvent(e)
        exclude_from_capture(self)

    def closeEvent(self, e):
        try:
            self.controller.set_view(False)
            self.controller.reel_sample.disconnect(self.add)
        except (RuntimeError, TypeError):
            pass
        super().closeEvent(e)

    # ------------------------------------------------------------ data
    def add(self, s: ReelSample) -> None:
        if s.ended:
            self.reeling = False
            self.update()
            return
        if not self.reeling:                     # a new reel: start the numbers over
            self.reeling = True
            for st in self.stats:
                st.clear()
            self.history = [[], []]
        self.sample = s
        self.qimg = _qimage(s.image) if s.image is not None else None
        for i, r in enumerate(s.readings[:2]):
            held = s.held[i] if i < len(s.held) else False
            self.stats[i].add(s.t, r, held)
            p = self.stats[i].points[-1]
            self.history[i].append((s.t, p.bar, p.fish))
            self.history[i] = [h for h in self.history[i] if h[0] >= s.t - GRAPH_S]
        self.update()

    # ------------------------------------------------------------ drawing
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), BG)
        w, h = self.width(), self.height()
        f = QFont(self.font())
        f.setPointSizeF(9.5)
        p.setFont(f)
        if self.sample is None:
            p.setPen(MUTED)
            p.drawText(self.rect(), Qt.AlignCenter,
                       "Waiting for a reel...\nStart the macro and this shows what it reads in the reel minigame.")
            return
        n = max(1, len([r for r in self.sample.readings[:2]]))
        pic_h = self._draw_picture(p, QRectF(8, 8, w - 16, int(h * 0.42)))
        graph_top = 8 + pic_h + 8
        stats_h = 22 * n + 6
        gh = (h - graph_top - stats_h - 8) / n
        for i in range(n):
            label = ("Left reel" if i == 0 else "Right reel") if n == 2 else "Reel"
            self._draw_graph(p, QRectF(8, graph_top + i * gh, w - 16, gh - 6), i, label)
        y = h - stats_h
        for i in range(n):
            self._draw_stats(p, QRectF(8, y + i * 22, w - 16, 20), i, n)
        if not self.reeling:
            p.setPen(MUTED)
            p.drawText(QRectF(8, 8, w - 24, 20), Qt.AlignRight, "reel over")

    def _draw_picture(self, p: QPainter, box: QRectF) -> float:
        """Draws the reel picture at the top of box; returns the height it took."""
        if self.qimg is None:
            return 0.0
        iw, ih = self.qimg.width(), self.qimg.height()
        # Show the rows around the reels, the full width.
        rs = [r for r in self.sample.readings if r is not None]
        top = max(0, min(r.track.top for r in rs) - 40) if rs else 0
        bottom = min(ih, max(r.track.bottom for r in rs) + 80) if rs else ih
        src = QRectF(0, top, iw, max(1, bottom - top))
        k = min(box.width() / src.width(), box.height() / src.height())
        dst = QRectF(box.x() + (box.width() - src.width() * k) / 2, box.y(), src.width() * k, src.height() * k)
        p.drawImage(dst, self.qimg, src)

        def X(x):
            return dst.x() + x * k

        def Y(y):
            return dst.y() + (y - top) * k

        for i, r in enumerate(self.sample.readings[:2]):
            if r is None:
                continue
            t = r.track
            p.setPen(QPen(TRACK, 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(X(t.left), Y(t.top), (t.right - t.left) * k, (t.bottom - t.top) * k))
            if r.bar_left is not None:
                c = QColor(BAR)
                c.setAlpha(70)
                p.setBrush(c)
                p.setPen(QPen(BAR, 2))
                p.drawRect(QRectF(X(r.bar_left), Y(t.top) - 3, (r.bar_right - r.bar_left) * k, (t.bottom - t.top) * k + 6))
            if r.fish_x is not None:
                p.setPen(QPen(FISH, 2.5))
                p.drawLine(QPointF(X(r.fish_x), Y(t.top) - 10), QPointF(X(r.fish_x), Y(t.bottom) + 10))
            held = i < len(self.sample.held) and self.sample.held[i]
            p.setPen(BAR if held else MUTED)
            tag = ("L " if i == 0 else "R ") if len(self.sample.readings) > 1 else ""
            prog = "" if r.progress is None else f"  {r.progress * 100:.0f}%"
            p.drawText(QPointF(X(t.left), Y(t.bottom + 70)), f"{tag}{'HOLD' if held else 'release'}{prog}")
        return dst.height()

    def _draw_graph(self, p: QPainter, box: QRectF, i: int, label: str) -> None:
        p.setPen(QPen(QColor(40, 55, 72), 1))
        p.setBrush(QColor(18, 26, 38))
        p.drawRoundedRect(box, 6, 6)
        p.setPen(MUTED)
        p.drawText(box.adjusted(8, 4, 0, 0), Qt.AlignLeft | Qt.AlignTop, label)
        hist = self.history[i]
        if len(hist) < 2:
            return
        t1 = hist[-1][0]
        t0 = t1 - GRAPH_S

        def X(t):
            return box.x() + (t - t0) / GRAPH_S * box.width()

        def Y(v):                                 # 0 = left end of the track (bottom), 1 = right (top)
            return box.bottom() - 4 - max(0.0, min(1.0, v)) * (box.height() - 8)

        band = QColor(BAR)
        band.setAlpha(80)
        for (ta, ba, _), (tb, bb, _) in zip(hist, hist[1:]):
            if ba is None:
                continue
            p.fillRect(QRectF(X(ta), Y(ba[1]), max(1.0, X(tb) - X(ta)), Y(ba[0]) - Y(ba[1])), band)
        path = QPainterPath()
        drawing = False
        for t, _b, fish in hist:
            if fish is None:
                drawing = False
                continue
            if drawing:
                path.lineTo(X(t), Y(fish))
            else:
                path.moveTo(X(t), Y(fish))
                drawing = True
        p.setPen(QPen(FISH, 2))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)

    def _draw_stats(self, p: QPainter, box: QRectF, i: int, n: int) -> None:
        s = self.stats[i].summary()

        def pct(v):
            return "-" if v is None else f"{v * 100:.0f}%"

        name = (("Left: " if i == 0 else "Right: ") if n == 2 else "")
        text = (f"{name}reel read {pct(s['seen'])} of frames  ·  bar and fish found {pct(s['found'])}  ·  "
                f"fish inside your bar {pct(s['inside'])}  ·  {s['presses']:.1f} button changes/s")
        p.setPen(TEXT)
        p.drawText(box, Qt.AlignLeft | Qt.AlignVCenter, text)


def open_reel_view(controller, current: ReelView | None = None) -> ReelView:
    """Opens the window, or brings the open one to the front."""
    if current is not None:
        try:
            current.show()
            current.raise_()
            current.activateWindow()
            return current
        except RuntimeError:              # it was closed (deleted)
            pass
    view = ReelView(controller)
    view.show()
    return view

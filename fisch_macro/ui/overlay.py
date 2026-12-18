"""Live overlay: a see-through outline over the game showing what the macro reads during the reel.

It draws the track, your bar and the fish line right on top of Roblox, plus a small label with
what the macro is doing. It is an alternative to the Reel tracking window (F4) for people who want
to watch the game itself.

Safety:
- Clicks go straight through it to the game (it never takes the mouse or keyboard).
- Screen captures leave it out (Windows 10 2004 and newer), so the macro never sees its own
  drawings. If Windows can't leave it out, the overlay refuses to open, because its outlines would
  confuse detection.
- It only draws what the engine already found; it reads nothing from the screen itself.

Opened with the Live overlay hotkey (F3 by default) or the button under Fishing setup > Detection.
"""
from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from fisch_macro.core.state import MacroState
from fisch_macro.core.trackview import ReelSample
from fisch_macro.ui.reel_view import BAR, FISH, TRACK, exclude_from_capture

log = logging.getLogger("fisch_macro")
HELD = QColor(255, 215, 90)


def to_screen(sample: ReelSample, x: float, y: float) -> tuple[float, float] | None:
    """A point in the sample's (shrunk) picture, in screen pixels. None without a picture."""
    if sample.region is None or sample.image is None:
        return None
    rx, ry, rw, rh = sample.region
    ih, iw = sample.image.shape[:2]
    return rx + x * rw / max(1, iw), ry + y * rh / max(1, ih)


class LiveOverlay(QWidget):
    def __init__(self, controller, parent=None):
        flags = (Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                 | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        super().__init__(parent, flags)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setWindowTitle("Fischy Macro overlay")
        self.controller = controller
        self.sample: ReelSample | None = None
        self.state = getattr(controller, "state", MacroState.IDLE)
        screen = QGuiApplication.primaryScreen()
        self.dpr = screen.devicePixelRatio() if screen else 1.0
        self.setGeometry(screen.geometry() if screen else self.geometry())
        controller.reel_sample.connect(self.add)
        controller.state_changed.connect(self._state)
        controller.set_view(True)
        self.excluded = False

    def showEvent(self, e):
        super().showEvent(e)
        self.excluded = exclude_from_capture(self)
        if sys.platform == "win32" and not self.excluded:
            log.warning("The live overlay can't be hidden from screen captures on this version of Windows, "
                        "so it was closed (its outlines would confuse detection). Use Reel tracking (F4) instead.")
            self.close()

    def closeEvent(self, e):
        try:
            self.controller.set_view(False)
            self.controller.reel_sample.disconnect(self.add)
            self.controller.state_changed.disconnect(self._state)
        except (RuntimeError, TypeError):
            pass
        super().closeEvent(e)

    # ------------------------------------------------------------ data
    def add(self, s: ReelSample) -> None:
        self.sample = None if s.ended else s
        self.update()

    def _state(self, state) -> None:
        self.state = state
        self.update()

    # ------------------------------------------------------------ drawing
    def _local(self, sample: ReelSample, x: float, y: float):
        pt = to_screen(sample, x, y)
        if pt is None:
            return None
        g = self.geometry()
        return pt[0] / self.dpr - g.x(), pt[1] / self.dpr - g.y()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont(self.font())
        f.setPointSizeF(10)
        f.setBold(True)
        p.setFont(f)
        label = f"Fischy Macro: {getattr(self.state, 'label', str(self.state))}"
        s = self.sample
        if s is not None:
            for i, r in enumerate(s.readings[:2]):
                if r is None:
                    continue
                self._draw_reading(p, s, r, s.held[i] if i < len(s.held) else False)
        box = QRectF(12, 12, 260, 26)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(10, 16, 26, 170))
        p.drawRoundedRect(box, 8, 8)
        p.setPen(QColor(220, 235, 245))
        p.drawText(box.adjusted(10, 0, -6, 0), Qt.AlignVCenter | Qt.AlignLeft, label)

    def _draw_reading(self, p: QPainter, s: ReelSample, r, held: bool) -> None:
        t = r.track
        a, b = self._local(s, t.left, t.top), self._local(s, t.right, t.bottom)
        if a is None or b is None:
            return
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(TRACK, 2))
        p.drawRect(QRectF(a[0] - 3, a[1] - 3, b[0] - a[0] + 6, b[1] - a[1] + 6))
        if r.bar_left is not None and r.bar_right is not None:
            l, rr = self._local(s, r.bar_left, t.top), self._local(s, r.bar_right, t.bottom)
            p.setPen(QPen(HELD if held else BAR, 3))
            p.drawRect(QRectF(l[0], l[1], rr[0] - l[0], rr[1] - l[1]))
        if r.fish_x is not None:
            top, bottom = self._local(s, r.fish_x, t.top), self._local(s, r.fish_x, t.bottom)
            p.setPen(QPen(FISH, 3))
            p.drawLine(int(top[0]), int(top[1] - 10), int(bottom[0]), int(bottom[1] + 10))


def toggle_overlay(controller, current: LiveOverlay | None) -> LiveOverlay | None:
    """Opens the overlay, or closes it if it is open. Returns the open overlay, or None."""
    if current is not None:
        try:
            if current.isVisible():
                current.close()
                return None
        except RuntimeError:          # it was closed (deleted)
            pass
    ov = LiveOverlay(controller)
    ov.show()
    try:
        return ov if ov.isVisible() else None
    except RuntimeError:
        return None

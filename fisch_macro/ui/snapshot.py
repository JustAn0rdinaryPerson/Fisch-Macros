"""Freeze screen: a still picture of the screen to outline the reel bar and pick colors on.

Opened with the Freeze screen hotkey (F10 by default). It takes one picture
of every screen, shows it full screen, and offers:
- drag a box around the reel bar's dark track (Reel bar area)
- drag a box for the area the macro watches (Capture region)
- an eyedropper for the shake button, fish line and Perfect cast colors
- what detection finds on the picture, drawn on top
- saving the picture as a PNG in the app's data folder (never uploaded); only the Roblox window
  is saved, not every screen

Nothing is clicked or typed in the game while it is open.
"""
from __future__ import annotations

import logging
from datetime import datetime

import numpy as np
from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QButtonGroup, QFrame, QGridLayout, QLabel, QPushButton, QWidget

from fisch_macro import paths
from fisch_macro.core import screen, vision

log = logging.getLogger("fisch_macro")

MODES = [
    ("reel", "Outline reel bar", "Drag a box tightly around the dark reel track (not the progress bar under it)."),
    ("region", "Outline watched area", "Drag a box over the whole game. Shake buttons can appear anywhere in it."),
    ("detection.shake_button_color", "Pick shake color", "Click the dark fill of a SHAKE button (not the white text)."),
    ("detection.fish_line_color", "Pick fish line color", "Click the thin dark line that marks the fish."),
    ("casting.perfect_color", "Pick Perfect color", "Click the green of the power bar when it is full."),
    ("scan_bar", "Scan reel bar", "Click your bar in the reel: its colors and size are saved for this profile's rod."),
]


def grab_all_screens() -> tuple[np.ndarray, int, int]:
    """One picture of every screen (physical pixels) and the screen position of its top-left corner."""
    import mss
    with mss.MSS() as sct:
        mon = sct.monitors[0]
        shot = sct.grab(mon)
        return np.asarray(shot)[:, :, :3].copy(), mon["left"], mon["top"]


def game_area(origin: tuple[int, int], shape: tuple[int, ...]) -> tuple[int, int, int, int]:
    """The part of a picture of every screen that is the Roblox window (x, y, w, h in the picture).
    Without a Roblox window: the main screen."""
    from fisch_macro.core import win32
    hwnd = win32.find_roblox()
    rect = win32.client_rect(hwnd) if hwnd else None
    if rect is None:
        try:
            import mss
            with mss.MSS() as sct:
                m = sct.monitors[1]
            rect = (m["left"], m["top"], m["width"], m["height"])
        except Exception:  # no screen info: keep the whole picture
            return 0, 0, shape[1], shape[0]
    x, y = rect[0] - origin[0], rect[1] - origin[1]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(shape[1], x + rect[2]), min(shape[0], y + rect[3])
    if x1 - x0 < 50 or y1 - y0 < 50:
        return 0, 0, shape[1], shape[0]
    return x0, y0, x1 - x0, y1 - y0


def sample_color(img: np.ndarray, x: int, y: int, r: int = 2) -> str:
    """Median color around a pixel, as #RRGGBB."""
    h, w = img.shape[:2]
    patch = img[max(0, y - r): min(h, y + r + 1), max(0, x - r): min(w, x + r + 1)].reshape(-1, 3)
    b, g, rr = (int(v) for v in np.median(patch, axis=0))
    return f"#{rr:02X}{g:02X}{b:02X}"


class SnapshotTool(QWidget):
    def __init__(self, ctx, img: np.ndarray, origin: tuple[int, int]):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.ctx = ctx
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.img = img
        self.origin = origin
        h, w = img.shape[:2]
        rgb = np.ascontiguousarray(img[:, :, ::-1])
        self.qimg = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
        geo = QRect()
        for s in QGuiApplication.screens():
            geo = geo.united(s.geometry())
        self.setGeometry(geo)
        self.setMouseTracking(True)
        self.mode = "reel"
        self._start: QPoint | None = None
        self._end: QPoint | None = None
        self._hover: QPoint | None = None
        self._found = None
        self._build_bar()
        self._detect()

    # ---------------------------------------------------------------- UI
    def _build_bar(self) -> None:
        bar = QFrame(self)
        bar.setObjectName("SnapshotBar")
        bar.setStyleSheet("#SnapshotBar { background: rgba(6, 30, 52, 230); border-radius: 12px; }"
                          "QLabel { color: #E8F7FF; } QPushButton { padding: 6px 10px; }")
        lay = QGridLayout(bar)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(6)
        group = QButtonGroup(self)
        buttons = []
        for i, (key, text, _tip) in enumerate(MODES):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _c=False, k=key: self._set_mode(k))
            group.addButton(b)
            buttons.append(b)
        save = QPushButton("Save picture")
        save.clicked.connect(self._save)
        close = QPushButton("Close (Esc)")
        close.clicked.connect(self.close)
        buttons += [save, close]
        self.bar = bar
        self.hint = QLabel(self)
        self.hint.setTextFormat(Qt.PlainText)
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: #E8F7FF; background: rgba(6, 30, 52, 210); padding: 6px 10px;"
                                " border-radius: 8px;")
        # Keep the toolbar on one screen (the one with the mouse), in as many rows as it needs.
        area = self._home_screen()
        cols = len(buttons)
        while cols > 1:
            for i, b in enumerate(buttons):
                lay.addWidget(b, i // cols, i % cols)
            bar.adjustSize()
            if bar.sizeHint().width() <= area.width() - 40:
                break
            for b in buttons:
                lay.removeWidget(b)
            cols -= 1
        bar.adjustSize()
        bar.move(area.x() + (area.width() - bar.width()) // 2, area.y() + 16)
        self._set_mode("reel")

    def _home_screen(self) -> QRect:
        """The screen under the mouse (else the main one), in this window's coordinates."""
        scr = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        g = scr.availableGeometry() if scr else QRect(0, 0, self.width(), self.height())
        return g.translated(-self.geometry().x(), -self.geometry().y())

    def _set_mode(self, key: str) -> None:
        self.mode = key
        tip = next(t for k, _n, t in MODES if k == key)
        self.hint.setText(tip + "  Esc closes.")
        area = self._home_screen()
        self.hint.setMaximumWidth(max(200, area.width() - 40))
        self.hint.adjustSize()
        self.hint.move(area.x() + (area.width() - self.hint.width()) // 2, self.bar.y() + self.bar.height() + 10)
        self.setCursor(Qt.CrossCursor)
        self._start = self._end = None
        self.update()

    # ---------------------------------------------------------- mapping
    def _scale(self) -> tuple[float, float]:
        return self.qimg.width() / max(1, self.width()), self.qimg.height() / max(1, self.height())

    def _to_img(self, p: QPoint) -> tuple[int, int]:
        sx, sy = self._scale()
        return int(p.x() * sx), int(p.y() * sy)

    def _to_widget(self, x: float, y: float) -> QPoint:
        sx, sy = self._scale()
        return QPoint(int(x / sx), int(y / sy))

    # -------------------------------------------------------- detection
    def _detect(self) -> None:
        get = self.ctx.get
        tol = get("detection.color_tolerance")
        h = self.img.shape[0]
        sc = screen.screen_size(get)[1] / screen.BASE_H if h > 0 else 1.0
        buttons = vision.find_shake_buttons(self.img, get("detection.shake_button_color"), tol, sc)
        known = None
        rr = list(get("detection.reel_region"))
        if any(rr):
            x, y, w, hh = rr[0] - self.origin[0], rr[1] - self.origin[1], rr[2], rr[3]
            known = vision.Track(y, y + hh, x, x + w)
        reel = vision.find_reel(self.img, get("detection.fish_line_color"), tol, sc, known)
        self._found = (buttons, reel)
        parts = [f"{len(buttons)} shake button(s)" if buttons else "no shake button"]
        if reel:
            parts.append("the reel" + ("" if reel.bar_found else " (but not your bar)"))
        else:
            parts.append("no reel")
        log.info("Freeze screen: found %s", ", ".join(parts))

    # ------------------------------------------------------------ paint
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(QRectF(self.rect()), self.qimg)
        p.fillRect(self.rect(), QColor(2, 17, 32, 40))
        buttons, reel = self._found or ([], None)
        cyan, orange = QColor("#5FE3F5"), QColor("#FF9F6B")
        p.setPen(QPen(cyan, 2))
        for b in buttons:
            p.drawRect(QRect(self._to_widget(b.x, b.y), self._to_widget(b.x + b.w, b.y + b.h)))
        if reel:
            t = reel.track
            p.setPen(QPen(orange, 2))
            p.drawRect(QRect(self._to_widget(t.left, t.top), self._to_widget(t.right, t.bottom)))
            if reel.bar_left is not None:
                p.setPen(QPen(cyan, 3))
                p.drawRect(QRect(self._to_widget(reel.bar_left, t.top - 3), self._to_widget(reel.bar_right, t.bottom + 3)))
            if reel.fish_x is not None:
                p.setPen(QPen(orange, 4))
                p.drawLine(self._to_widget(reel.fish_x, t.top - 14), self._to_widget(reel.fish_x, t.bottom + 14))
        if self._start and self._end and self.mode in ("reel", "region"):
            p.setPen(QPen(QColor("#4FE3C8"), 2))
            p.drawRect(QRect(self._start, self._end).normalized())
        if self._hover and self.mode not in ("reel", "region"):
            self._paint_loupe(p, self._hover)

    def _paint_loupe(self, p: QPainter, at: QPoint) -> None:
        x, y = self._to_img(at)
        size, zoom = 15, 8
        src = QRect(x - size // 2, y - size // 2, size, size)
        box = QRect(at + QPoint(24, 24), at + QPoint(24 + size * zoom, 24 + size * zoom))
        p.drawImage(QRectF(box), self.qimg, QRectF(src))
        p.setPen(QPen(QColor("#E8F7FF"), 1))
        p.drawRect(box)
        c = box.center()
        p.drawRect(QRect(c - QPoint(zoom // 2, zoom // 2), c + QPoint(zoom // 2, zoom // 2)))
        h, w = self.img.shape[:2]
        if 0 <= x < w and 0 <= y < h:
            p.fillRect(QRect(box.bottomLeft() + QPoint(0, 6), box.bottomRight() + QPoint(0, 30)),
                       QColor(sample_color(self.img, x, y)))
            p.drawText(box.bottomLeft() + QPoint(4, 48), sample_color(self.img, x, y))

    # ------------------------------------------------------------ mouse
    def mousePressEvent(self, e) -> None:
        pos = e.position().toPoint()
        if self.mode in ("reel", "region"):
            self._start = self._end = pos
        elif self.mode == "scan_bar":
            self._scan_bar(*self._to_img(pos))
        else:
            x, y = self._to_img(pos)
            h, w = self.img.shape[:2]
            if 0 <= x < w and 0 <= y < h:
                color = sample_color(self.img, x, y)
                self.ctx.set(self.mode, color)
                log.info("Picked %s for %s", color, self.mode.split(".")[-1].replace("_", " "))
                self._detect()
        self.update()

    def _scan_bar(self, x: int, y: int) -> None:
        """Saves the clicked reel bar's colors and width for this profile's rod."""
        reel = self._found[1] if self._found else None
        if reel is None:
            self._say("No reel found in this picture. Freeze the screen while reeling.")
            return
        tr = reel.track
        if not (tr.left <= x < tr.right and tr.top - 10 <= y < tr.bottom + 10):
            self._say("Click on your bar inside the reel.")
            return
        bar = (reel.bar_left, reel.bar_right) if reel.bar_found and reel.bar_left <= x < reel.bar_right \
            else vision.bar_around(self.img, tr, x)
        if bar is None:
            self._say("Could not tell where your bar starts and ends there. Click the middle of it.")
            return
        colors, frac = vision.bar_signature(self.img, tr, bar)
        if not colors:
            self._say("That bar is too small to scan.")
            return
        self.ctx.save_bar_scan(colors, frac)
        self._say(f"Saved this rod's bar: {', '.join(colors)}, {frac * 100:.0f}% of the track.")

    def _say(self, text: str) -> None:
        self.hint.setText(text)
        self.hint.adjustSize()
        log.info("Freeze screen: %s", text)

    def mouseMoveEvent(self, e) -> None:
        self._hover = e.position().toPoint()
        if self._start:
            self._end = self._hover
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        if not self._start:
            return
        r = QRect(self._start, e.position().toPoint()).normalized()
        self._start = self._end = None
        if r.width() < 10 or r.height() < 6:
            self.update()
            return
        x0, y0 = self._to_img(r.topLeft())
        x1, y1 = self._to_img(r.bottomRight())
        region = [x0 + self.origin[0], y0 + self.origin[1], x1 - x0, y1 - y0]
        key = "detection.reel_region" if self.mode == "reel" else "detection.region"
        self.ctx.set(key, region)
        log.info("Saved %s: %s", "Reel bar area" if self.mode == "reel" else "Capture region", region)
        self._detect()
        self.update()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Escape:
            self.close()

    def _save(self) -> None:
        import cv2
        folder = paths.debug_dir()
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{datetime.now():%Y%m%d-%H%M%S}-frozen.png"
        x, y, w, h = game_area(self.origin, self.img.shape)     # only the Roblox window
        ok, data = cv2.imencode(".png", self.img[y:y + h, x:x + w])
        if ok:
            path.write_bytes(data.tobytes())
            log.info("Saved the frozen picture as %s", path.name)
            self.hint.setText(f"Saved {path.name} in the app's debug_screenshots folder.")
            self.hint.adjustSize()


def open_snapshot(ctx) -> SnapshotTool | None:
    """Freezes the screen and opens the tool. Pauses a running session first."""
    c = ctx.controller
    if c.running and not c.paused:
        c.toggle_pause()
    try:
        img, left, top = grab_all_screens()
    except Exception as exc:  # screen capture can fail on locked or remote screens
        log.warning("Could not take a picture of the screen: %s", exc)
        return None
    tool = SnapshotTool(ctx, img, (left, top))
    tool.show()
    tool.activateWindow()
    return tool

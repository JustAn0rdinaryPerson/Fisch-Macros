"""Detection page: preview of the capture region and the detection settings."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QBoxLayout, QFileDialog, QFrame, QPushButton, QVBoxLayout

from fisch_macro.core import screen, vision
from fisch_macro.core.screen import capture_region, screen_size
from fisch_macro.ui.pages.base import Page, SettingsBlock
from fisch_macro.ui.region_picker import RegionPicker
from fisch_macro.ui.widgets import connect_alive, label


class Preview(QFrame):
    """Shows the last tested picture with what detection found drawn on it."""

    def __init__(self, pal, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.setObjectName("Preview")
        self.setMinimumHeight(240)
        self.image: QImage | None = None

    def show_frame(self, bgr) -> None:
        h, w = bgr.shape[:2]
        rgb = bgr[:, :, ::-1].copy()
        self.image = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        w, h = self.width(), self.height()
        if self.image is None:
            p.setPen(QColor(self.pal.faint))
            p.drawText(QRectF(16, 0, w - 32, h), Qt.AlignCenter | Qt.TextWordWrap,
                       "Press Test on screen with Roblox open, or Test a screenshot, to see what the macro finds. "
                       "Shake buttons and your bar get a cyan box, the fish line gets an orange line.")
            return
        img = self.image.scaled(w - 8, h - 8, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p.drawImage((w - img.width()) // 2, (h - img.height()) // 2, img)


class DetectionPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Detection",
                         "How the macro finds the shake buttons and the reel minigame on your screen.",
                         max_width=960, parent=parent)
        row = self.preview_row = QBoxLayout(QBoxLayout.LeftToRight)
        row.setSpacing(16)
        self.preview = Preview(self.pal)
        row.addWidget(self.preview, 3)
        side = QVBoxLayout()
        self.test = QPushButton("Test on screen")
        self.test.setObjectName("Primary")
        self.test.setToolTip("Hides this window for a moment, takes one picture of the area the macro watches "
                             "and shows what it found. Nothing is clicked.")
        self.test.clicked.connect(self.test_screen)
        side.addWidget(self.test)
        self.test_file = QPushButton("Test a screenshot")
        self.test_file.setObjectName("Outline")
        self.test_file.setToolTip("Runs detection on a full-screen screenshot you saved, for example one of "
                                  "the shake buttons or the reel minigame.")
        self.test_file.clicked.connect(self.test_screenshot)
        side.addWidget(self.test_file)
        self.freeze_button = QPushButton("Freeze screen")
        self.freeze_button.setObjectName("Outline")
        self.freeze_button.setToolTip("Hides this window, freezes a picture of the screen, and lets you outline the "
                                      "reel bar and pick colors with an eyedropper. The Freeze screen hotkey (F10) "
                                      "does the same from inside Roblox.")
        self.freeze_button.clicked.connect(self.freeze)
        side.addWidget(self.freeze_button)
        self.view_button = QPushButton("Reel tracking")
        self.view_button.setObjectName("Outline")
        self.view_button.setToolTip("Shows or hides a plain copy of the reel just above the real one: a black track, "
                                    "a white block where the macro reads your bar, the fish line, and a green box "
                                    "where the macro thinks your bar is. Clicks pass through it. The Reel tracking "
                                    "hotkey (F4) does the same from inside Roblox.")
        self.view_button.clicked.connect(self.reel_view)
        side.addWidget(self.view_button)
        self.stats_button = QPushButton("Reel stats")
        self.stats_button.setObjectName("Outline")
        self.stats_button.setToolTip("Opens a small window with a live picture of the reel and how well the macro "
                                     "keeps the fish inside your bar.")
        self.stats_button.clicked.connect(self.reel_stats)
        side.addWidget(self.stats_button)
        self.overlay_button = QPushButton("Live overlay")
        self.overlay_button.setObjectName("Outline")
        self.overlay_button.setToolTip("Shows or hides see-through outlines right over the game: the track, your bar "
                                       "and the fish, as the macro reads them. Clicks pass through it. The Live "
                                       "overlay hotkey (F3) does the same from inside Roblox.")
        self.overlay_button.clicked.connect(lambda: (self.ctx.actions.get("overlay") or (lambda: None))())
        side.addWidget(self.overlay_button)
        self.result = label("", "Muted", wrap=True)
        side.addWidget(self.result)
        self.screen_info = label("", "Faint", wrap=True)
        side.addWidget(self.screen_info)
        side.addStretch(1)
        row.addLayout(side, 2)
        self.content.addLayout(row)
        self.block = SettingsBlock(ctx, ["detection"], show_titles=False)
        self.add_view_toggle()
        self.content.addWidget(self.block)
        self.content.addStretch(1)
        region_row = self.block.rows["detection.region"]
        region_row.pick_button.clicked.connect(self.pick_region)
        reel_row = self.block.rows["detection.reel_region"]
        reel_row.pick_button.setText("Outline on a frozen screen")
        reel_row.pick_button.clicked.connect(self.freeze)
        self._picker = None
        self._update_screen_info()
        connect_alive(ctx.setting_changed, self,
                      lambda path, _v: path.startswith("detection.") and self._update_screen_info())
        ctx.values_reloaded.connect(self._update_screen_info)

    def pick_region(self) -> None:
        win = self.window()
        win.showMinimized()
        def open_picker():
            self._picker = RegionPicker()
            self._picker.picked.connect(self._picked)
            self._picker.destroyed.connect(lambda: getattr(win, "reapply_mode", win.showNormal)())
            self._picker.show()
            self._picker.activateWindow()
        QTimer.singleShot(350, open_picker)

    # ---------------------------------------------------------- testing
    def _detect(self, img, scale: float) -> None:
        get = self.ctx.get
        tol = get("detection.color_tolerance")
        buttons = vision.find_shake_buttons(img, get("detection.shake_button_color"), tol, scale)
        reel = vision.find_reel(img, get("detection.fish_line_color"), tol, scale, self._known_track(img))
        self.preview.show_frame(vision.annotate(img, buttons, reel))
        parts = []
        if buttons:
            parts.append(f"Found {len(buttons)} shake button{'s' if len(buttons) > 1 else ''}.")
        if reel:
            if reel.bar_found:
                where = "inside" if reel.fish_inside else ("right of" if reel.error() > 0 else "left of")
                parts.append(f"Reel minigame found: the fish is {where} your bar "
                             f"(bar {reel.bar_width} px wide).")
            else:
                parts.append("Found the reel track and the fish line, but not your bar.")
            if reel.progress is not None:
                parts.append(f"Progress {round(reel.progress * 100)}%.")
        if not parts:
            parts.append("Nothing found. That is right while waiting for a bite. If a shake button or the "
                         "reel was showing, try a higher Color tolerance, and check that Roblox runs at the "
                         "Resolution preset you picked.")
        self.result.setText(" ".join(parts))

    def _known_track(self, img):
        """The Reel bar area as a track inside `img`, if one is set and fits (screen-sized pictures only)."""
        rr = list(self.ctx.get("detection.reel_region"))
        h, w = img.shape[:2]
        if not any(rr) or (w, h) != screen_size(self.ctx.get):
            return None
        return vision.Track(rr[1], rr[1] + rr[3], rr[0], rr[0] + rr[2])

    def test_screen(self) -> None:
        win = self.window()
        win.showMinimized()

        def shoot():
            try:
                from fisch_macro.core.capture import Grabber, watch_region
                region, scale = watch_region(self.ctx.get)
                g = Grabber()
                try:
                    img = g.grab(region).copy()
                finally:
                    g.close()
                self._detect(img, scale)
            except Exception as exc:  # show capture problems instead of crashing the app
                self.result.setText(f"Could not take a picture of the screen: {exc}")
            getattr(win, "reapply_mode", win.showNormal)()
        QTimer.singleShot(600, shoot)

    def reel_stats(self) -> None:
        opener = getattr(self.window(), "toggle_reel_view", None)
        if opener:
            opener()

    def reel_view(self) -> None:
        action = self.ctx.actions.get("reel_view")
        if action:
            action()

    def freeze(self) -> None:
        win = self.window()
        win.showMinimized()

        def go():
            from fisch_macro.ui.snapshot import open_snapshot
            self._snap = open_snapshot(self.ctx)
            if self._snap is not None:
                self._snap.destroyed.connect(lambda: getattr(win, "reapply_mode", win.showNormal)())
            else:
                getattr(win, "reapply_mode", win.showNormal)()
        QTimer.singleShot(600, go)

    def test_screenshot(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Pick a screenshot", "", "Images (*.png *.jpg *.jpeg)")
        if path:
            self.run_on_file(path)

    def run_on_file(self, path: str) -> None:
        try:
            img = vision.read_image_file(path)
        except (OSError, ValueError) as exc:
            self.result.setText(str(exc))
            return
        h, w = img.shape[:2]
        # A full-screen screenshot: look at the same area the macro would, fitted to the picture's size.
        picked = list(self.ctx.get("detection.region"))
        if any(picked) and (w, h) == screen_size(self.ctx.get):
            x, y, rw, rh = picked
        else:
            x, y, rw, rh = screen.scale_region(screen.DEFAULT_REGION, (w, h))
        crop = img[max(0, y): y + rh, max(0, x): x + rw]
        self._detect(crop if crop.size else img, h / screen.BASE_H)

    def _picked(self, region: list) -> None:
        self.ctx.set("detection.region", region)

    def _update_screen_info(self) -> None:
        get = self.ctx.get
        w, h = screen_size(get)
        x, y, rw, rh = capture_region(get)
        source = "picked by you" if any(get("detection.region")) else "default for this resolution"
        self.screen_info.setText(f"Screen: {w} × {h} at {get('detection.display_scale')}% scaling. "
                                 f"Watching x {x}, y {y}, {rw} × {rh} ({source}).")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        wide = self.viewport().width() >= 820
        self.preview_row.setDirection(QBoxLayout.LeftToRight if wide else QBoxLayout.TopToBottom)

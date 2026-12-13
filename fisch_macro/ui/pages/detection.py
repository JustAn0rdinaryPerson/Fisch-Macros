"""Detection page: preview of the capture region and the detection settings."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QBoxLayout, QFrame, QPushButton, QVBoxLayout

from fisch_macro.core.screen import capture_region, screen_size
from fisch_macro.ui.pages.base import Page, SettingsBlock
from fisch_macro.ui.region_picker import RegionPicker
from fisch_macro.ui.widgets import label


class PreviewMock(QFrame):
    """Placeholder for the live preview: shows what the detection overlay will look like."""

    def __init__(self, pal, parent=None):
        super().__init__(parent)
        self.pal = pal
        self.setObjectName("Preview")
        self.setMinimumHeight(240)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QColor(self.pal.faint))
        p.drawText(QRectF(12, 8, w - 24, 20), Qt.AlignLeft, "Live preview of the capture region")
        p.drawText(QRectF(12, 28, w - 24, 20), Qt.AlignLeft, "Example only: the real preview arrives with the fishing loop.")
        track = QRectF(w * 0.15, h - 86, w * 0.7, 26)
        p.setPen(QPen(QColor(self.pal.seafoam), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(track, 4, 4)
        bar = QColor(self.pal.seafoam)
        bar.setAlphaF(0.25)
        p.fillRect(QRectF(w * 0.44, h - 86, w * 0.22, 26), bar)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.pal.coral))
        p.drawRoundedRect(QRectF(w * 0.52, h - 82, 10, 18), 2, 2)
        p.setPen(QColor(self.pal.seafoam_text))
        p.drawText(QRectF(w * 0.15, h - 54, w * 0.7, 20), Qt.AlignLeft, "reel bar found · fish at 0.54")


class DetectionPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Detection",
                         "How the macro finds the shake buttons and the reel minigame on your screen.",
                         max_width=960, parent=parent)
        row = self.preview_row = QBoxLayout(QBoxLayout.LeftToRight)
        row.setSpacing(16)
        row.addWidget(PreviewMock(self.pal), 3)
        side = QVBoxLayout()
        self.test = QPushButton("Test detection")
        self.test.setObjectName("Primary")
        self.test.setEnabled(False)
        self.test.setToolTip("Detection is built in the next step, together with the fishing loop.")
        side.addWidget(self.test)
        side.addWidget(label("Test detection, the live preview and the color picker from a screenshot "
                             "come with the fishing loop. You can already set your resolution and "
                             "pick the capture region.", "Faint", wrap=True))
        self.screen_info = label("", "Faint", wrap=True)
        side.addWidget(self.screen_info)
        side.addStretch(1)
        row.addLayout(side, 2)
        self.content.addLayout(row)
        self.block = SettingsBlock(ctx, ["detection"], show_titles=False)
        self.content.addWidget(self.block)
        self.content.addStretch(1)
        region_row = self.block.rows["detection.region"]
        region_row.pick_button.clicked.connect(self.pick_region)
        self._picker = None
        self._update_screen_info()
        ctx.setting_changed.connect(lambda path, _v: path.startswith("detection.") and self._update_screen_info())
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

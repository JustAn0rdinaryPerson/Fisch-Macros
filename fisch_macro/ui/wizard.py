"""First-run wizard: resolution and rod, capture region, test detection."""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from fisch_macro.settings import schema
from fisch_macro.ui.region_picker import RegionPicker
from fisch_macro.ui.widgets import SettingRow, label


class FirstRunWizard(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Welcome to Fischy Macro")
        self.setMinimumSize(620, 460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        self.step_label = label("", "Faint")
        lay.addWidget(self.step_label)
        self.steps = QStackedWidget()
        lay.addWidget(self.steps, 1)

        # Step 1: resolution and rod
        s1 = self._step("Your screen and rod",
                        "Pick the resolution Roblox runs at and the rod you fish with. You can change both later.")
        for path in ("detection.resolution", "detection.display_scale", "rod.name", "rod.enchant"):
            row = SettingRow(schema.setting(path), ctx.palette)
            row.set_value(ctx.get(path))
            row.changed.connect(ctx.set)
            s1.layout().addWidget(row)
        s1.layout().addStretch(1)

        # Step 2: capture region
        s2 = self._step("Capture region",
                        "Open Roblox, then drag a box over the area where the shake buttons and the reel bar "
                        "appear. Skip this to use the preset area for your resolution.")
        self.region_text = label("", "Muted")
        pick = QPushButton("Pick region on screen")
        pick.setObjectName("Outline")
        pick.clicked.connect(self._pick)
        s2.layout().addWidget(pick)
        s2.layout().addWidget(self.region_text)
        s2.layout().addStretch(1)
        self._show_region()

        # Step 3: test detection
        s3 = self._step("Test detection",
                        "Under Fishing setup > Detection, Test on screen shows what the macro sees, and Test a screenshot "
                        "checks a picture you saved of the shake buttons or reel minigame. When things are found, "
                        "click into Roblox and press Start (F6). The macro only clicks while Roblox is the "
                        "focused window. To try the app without the game, set Fishing mode to Demo.")
        s3.layout().addStretch(1)

        nav = QHBoxLayout()
        self.skip = QPushButton("Skip setup")
        self.skip.clicked.connect(self.accept)
        self.back = QPushButton("Back")
        self.back.clicked.connect(lambda: self._go(-1))
        self.next = QPushButton("Next")
        self.next.setObjectName("Primary")
        self.next.clicked.connect(lambda: self._go(1))
        nav.addWidget(self.skip)
        nav.addStretch(1)
        nav.addWidget(self.back)
        nav.addWidget(self.next)
        lay.addLayout(nav)
        self._go(0)

    def _step(self, title: str, text: str) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        v.addWidget(label(title, "H1"))
        v.addWidget(label(text, "Muted", wrap=True))
        self.steps.addWidget(w)
        return w

    def _go(self, delta: int) -> None:
        i = self.steps.currentIndex() + delta
        if i >= self.steps.count():
            self.accept()
            return
        self.steps.setCurrentIndex(max(0, i))
        i = self.steps.currentIndex()
        self.step_label.setText(f"Step {i + 1} of {self.steps.count()}")
        self.back.setEnabled(i > 0)
        self.next.setText("Finish" if i == self.steps.count() - 1 else "Next")

    def _show_region(self) -> None:
        x, y, w, h = self.ctx.get("detection.region")
        self.region_text.setText("Using the preset area." if not w else f"Region: {w} × {h} at {x}, {y}")

    def _pick(self) -> None:
        self.hide()

        def open_picker():
            picker = RegionPicker()
            picker.picked.connect(lambda r: (self.ctx.set("detection.region", r), self._show_region()))
            picker.destroyed.connect(self.show)
            picker.show()
            picker.activateWindow()
        QTimer.singleShot(250, open_picker)

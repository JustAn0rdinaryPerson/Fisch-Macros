"""The calibration window: learns a rod's reel, then fishes until it catches enough in a row.

Steps, shown as a list that ticks itself off:
1. Learn the reel. Either you reel a few fish yourself while the macro only watches (it sends no
   clicks), or the macro reels from the start with its general reader.
2. The macro takes over (after a 5 second countdown when you were reeling).
3. It fishes until it catches the goal in a row (learning.calibration_streak), learning as it goes.

It also shows what was learned: the bar's widths and main colors, the fish's colors, and the symbols
found on the bar and riding on the fish.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton,
                               QRadioButton, QVBoxLayout)

from fisch_macro.ui.widgets import connect_alive, label

STEPS = ("Learn the reel", "Macro takes over", "Catch {goal} in a row")


def symbol_pixmap(patch: np.ndarray, size: int = 48) -> QPixmap:
    h, w = patch.shape[:2]
    rgb = np.ascontiguousarray(patch[:, :, ::-1])
    img = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
    return QPixmap.fromImage(img).scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def parts_text(look) -> str:
    """Which parts of the reel are learned so far, one mark each."""
    if look is None:
        return ""
    have = [("Track", bool(look.track)), ("Bar size", bool(look.widths)), ("Bar colors", bool(look.bar)),
            ("Fish colors", bool(look.fish) or bool(look.fish_out))]
    marks = [f"{'✓' if ok else '○'} {name}" for name, ok in have]
    marks.append(f"{'✓' if look.bar_symbol else '–'} Symbol on the bar{'' if look.bar_symbol else ' (none seen)'}")
    marks.append(f"{'✓' if look.fish_symbol else '–'} Symbol with the fish{'' if look.fish_symbol else ' (none seen)'}")
    return "    ".join(marks)


class CalibrationDialog(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Calibrate this rod")
        self.setMinimumWidth(520)
        self.goal = int(ctx.get("learning.calibration_streak") or 10)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        rod = ctx.get("rod.name") or "your rod"
        lay.addWidget(label(f"Calibrate {rod}", "H2"))
        lay.addWidget(label(
            "The macro learns how this rod's reel looks (the bar's size and every color it turns, the fish line, "
            "and any symbols on them), then fishes until it catches "
            f"{self.goal} in a row. Equip the rod, stand at the water, press Start and click into Roblox.",
            "Muted", wrap=True))
        self.watch = QRadioButton("I'll reel the first 3 fish myself, the macro watches (recommended)")
        self.auto = QRadioButton("Let the macro reel from the start")
        self.watch.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.watch)
        group.addButton(self.auto)
        lay.addWidget(self.watch)
        lay.addWidget(self.auto)

        self.step_labels = []
        for text in STEPS:
            lab = label("", "")
            self.step_labels.append((lab, text.format(goal=self.goal)))
            lay.addWidget(lab)
        self.progress = QProgressBar()
        self.progress.setRange(0, self.goal)
        self.progress.setFormat("%v of %m in a row")
        lay.addWidget(self.progress)
        self.detail = label("", "Muted", wrap=True)
        lay.addWidget(self.detail)

        learned = QFrame()
        learned.setObjectName("Transparent")
        row = QHBoxLayout(learned)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        row.addWidget(label("Learned:", "StatLabel"))
        self.chips = QHBoxLayout()
        self.chips.setSpacing(4)
        row.addLayout(self.chips)
        self.bar_symbol = QLabel()
        self.fish_symbol = QLabel()
        for w, tip in ((self.bar_symbol, "Symbol on the bar"), (self.fish_symbol, "Symbol that moves with the fish")):
            w.setToolTip(tip)
            w.setFixedSize(52, 52)
            w.setAlignment(Qt.AlignCenter)
            row.addWidget(w)
        row.addStretch(1)
        lay.addWidget(learned)
        self.parts = label("", "Muted", wrap=True)
        lay.addWidget(self.parts)
        self.summary = label("Nothing learned for this rod yet.", "Faint", wrap=True)
        lay.addWidget(self.summary)

        buttons = QHBoxLayout()
        self.start = QPushButton("Start")
        self.start.setObjectName("Primary")
        self.stop = QPushButton("Stop")
        self.stop.setObjectName("Outline")
        close = QPushButton("Close")
        close.setObjectName("Outline")
        buttons.addStretch(1)
        buttons.addWidget(self.start)
        buttons.addWidget(self.stop)
        buttons.addWidget(close)
        lay.addLayout(buttons)
        self.start.clicked.connect(self._start)
        self.stop.clicked.connect(lambda: ctx.controller.stop("calibration stopped by you"))
        close.clicked.connect(self.close)

        self.info: dict = {}
        self.phase = "idle"
        connect_alive(ctx.calibration_progress, self, self._progress)
        connect_alive(ctx.controller.running_changed, self, self._running)
        self._show_look(self._saved_look())
        self._running(ctx.controller.running)

    # ------------------------------------------------------------------ actions
    def _start(self) -> None:
        self.info = {}
        self.phase = "watch" if self.watch.isChecked() else "macro"
        if not self.ctx.calibrate(watch=self.watch.isChecked()):
            self.phase = "idle"
            self.detail.setText("Calibration needs Real fishing (General settings) and no session running.")
        self._render()

    def _running(self, running: bool) -> None:
        self.start.setEnabled(not running)
        self.stop.setEnabled(running and self.ctx.controller.calibrating)
        self.watch.setEnabled(not running)
        self.auto.setEnabled(not running)
        if not running and self.phase not in ("idle", "done"):
            best = int(self.info.get("best", 0))
            self.phase = "done" if best >= self.goal else "stopped"
        self._render()

    def _progress(self, info: dict) -> None:
        self.info.update(info)
        if info.get("phase"):
            self.phase = info["phase"]
        if info.get("look") is not None:
            self._show_look(info["look"])
        self._render()

    # ------------------------------------------------------------------ showing
    def _saved_look(self):
        st = self.ctx.current_tuning()
        if not st or not st.look:
            return None
        from fisch_macro.core.reellook import ReelLook
        return ReelLook.from_json(st.look)

    def _show_look(self, look) -> None:
        while self.chips.count():
            w = self.chips.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        for pix in (self.bar_symbol, self.fish_symbol):
            pix.clear()
        self.parts.setText(parts_text(look))
        if look is None:
            return
        for color in look.bar.colors[:6] + look.fish.colors[:2]:
            chip = QLabel()
            chip.setFixedSize(18, 18)
            chip.setToolTip(color)
            chip.setStyleSheet(f"background: {color}; border: 1px solid rgba(255,255,255,90); border-radius: 4px;")
            self.chips.addWidget(chip)
        if look.bar_symbol is not None:
            self.bar_symbol.setPixmap(symbol_pixmap(look.bar_symbol.patch))
        if look.fish_symbol is not None:
            self.fish_symbol.setPixmap(symbol_pixmap(look.fish_symbol.patch))
        self.summary.setText("This rod's reel: " + look.summary() + ".")

    def _render(self) -> None:
        order = {"idle": -1, "watch": 0, "handover": 1, "macro": 2, "done": 3, "stopped": -2}
        at = order.get(self.phase, -1)
        skip_handover = not self.watch.isChecked()
        for i, (lab, text) in enumerate(self.step_labels):
            if i == 1 and skip_handover:
                lab.setText(f"–  {text} (not needed)")
                continue
            done = at > i or self.phase == "done"
            mark = "✓" if done else ("●" if at == i else "○")
            lab.setText(f"{mark}  {text}")
        streak = int(self.info.get("streak", 0))
        self.progress.setValue(min(self.goal, streak))
        parts = []
        if self.phase == "watch":
            parts.append(f"Reel {self.info.get('need', 3)} fish yourself: {self.info.get('watched', 0)} recorded so far. "
                         "The macro sends no clicks yet.")
        elif self.phase == "handover":
            parts.append("Let go of the mouse: the macro takes over in 5 seconds.")
        elif self.phase == "macro":
            parts.append(f"Fishing on its own: {streak} in a row (best {self.info.get('best', 0)}) after "
                         f"{self.info.get('reels', 0)} reels.")
        elif self.phase == "done":
            parts.append(f"Done: {self.goal} in a row. This rod is calibrated, and keeps fine-tuning as you fish.")
        elif self.phase == "stopped":
            parts.append("Calibration stopped. What it learned so far is kept; press Start to carry on.")
        if self.info.get("learning"):
            parts.append("Learning the reel from what it just saw...")
        if self.info.get("score"):
            parts.append(f"It reads the bar and fish in {self.info['score'] * 100:.0f}% of reel frames.")
        if self.info.get("last_centered") is not None:
            parts.append(f"Last reel the fish sat {self.info['last_centered'] * 100:.0f}% centered in the bar.")
        self.detail.setText(" ".join(parts))


def open_calibration(ctx, parent=None) -> CalibrationDialog:
    dlg = CalibrationDialog(ctx, parent)
    dlg.setAttribute(Qt.WA_DeleteOnClose)
    dlg.show()
    return dlg

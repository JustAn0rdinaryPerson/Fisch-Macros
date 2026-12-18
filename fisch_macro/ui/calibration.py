"""The calibration window: learns a rod's reel, then fishes until it catches enough in a row.

Steps, shown as a list that ticks itself off:
1. Learn the reel. Either you reel a few fish yourself while the macro only watches (it sends no
   clicks), or the macro reels from the start with its general reader.
2. The macro takes over (after a 5 second countdown when you were reeling).
3. It fishes until it catches the goal in a row (learning.calibration_streak), learning as it goes.

It also shows what was learned: the bar's widths and main colors, the fish's colors, and the symbols
found on the bar and riding on the fish, plus a list that grows after every cast with what that cast
taught it (core/learnreport.py): new colors, a color gradient, new symbols circled in a picture.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton,
                               QRadioButton, QScrollArea, QVBoxLayout, QWidget)

from fisch_macro.ui.widgets import connect_alive, label

STEPS = ("Learn the reel", "Macro takes over", "Catch {goal} in a row")
MAX_NOTES = 40
PICTURE_W = 420


def picture_pixmap(pic: np.ndarray, width: int = PICTURE_W) -> QPixmap:
    h, w = pic.shape[:2]
    rgb = np.ascontiguousarray(pic[:, :, ::-1])
    img = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
    pix = QPixmap.fromImage(img)
    return pix.scaledToWidth(min(width, max(w * 2, 1)), Qt.SmoothTransformation)


def swatch(color: str) -> QLabel:
    chip = QLabel()
    chip.setFixedSize(18, 18)
    chip.setToolTip(color)
    chip.setStyleSheet(f"background: {color}; border: 1px solid rgba(255,255,255,90); border-radius: 4px;")
    return chip


def note_widget(note) -> QWidget:
    """One thing calibration learned: a title, a line, color swatches and a picture."""
    box = QFrame()
    box.setObjectName("Transparent")
    v = QVBoxLayout(box)
    v.setContentsMargins(0, 4, 0, 4)
    v.setSpacing(3)
    v.addWidget(label(note.title, "CardTitle", wrap=True))
    if note.detail:
        v.addWidget(label(note.detail, "Muted", wrap=True))
    if note.colors:
        row = QHBoxLayout()
        row.setSpacing(4)
        for c in note.colors[:10]:
            row.addWidget(swatch(c))
        row.addStretch(1)
        v.addLayout(row)
    if note.picture is not None:
        pic = QLabel()
        pic.setPixmap(picture_pixmap(note.picture))
        v.addWidget(pic)
    return box


def symbol_pixmap(patch: np.ndarray, size: int = 48) -> QPixmap:
    h, w = patch.shape[:2]
    rgb = np.ascontiguousarray(patch[:, :, ::-1])
    img = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
    return QPixmap.fromImage(img).scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def parts_text(look, cast: dict | None = None) -> str:
    """Which parts are learned so far, one mark each: the cast power bar, the shake button and the
    parts of the reel."""
    cast = cast or {}
    marks = [f"{'✓' if cast.get('power_learned') else '○'} Power bar",
             f"{'✓' if cast.get('zone_learned') else '○'} Perfect cast color",
             f"{'✓' if cast.get('shake_learned') else '○'} Shake button"]
    if look is None:
        return "    ".join(marks)
    have = [("Track", bool(look.track)), ("Bar size", bool(look.widths)), ("Bar colors", bool(look.bar)),
            ("Fish colors", bool(look.fish) or bool(look.fish_out))]
    marks += [f"{'✓' if ok else '○'} {name}" for name, ok in have]
    marks.append(f"{'✓' if look.bar_symbol else '–'} Symbol on the bar{'' if look.bar_symbol else ' (none seen)'}")
    marks.append(f"{'✓' if look.fish_symbol else '–'} Symbol with the fish{'' if look.fish_symbol else ' (none seen)'}")
    return "    ".join(marks)


class CalibrationDialog(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Calibrate this rod")
        self.setMinimumWidth(520)
        self.preset = ctx.preset_check_pending()
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        rod = ctx.get("rod.name") or "your rod"
        self.title = label("", "H2")
        lay.addWidget(self.title)
        self.intro = label("", "Muted", wrap=True)
        lay.addWidget(self.intro)
        self.full = QCheckBox("Calibrate fully instead (ignore the preset's check and learn from scratch)")
        self.full.setToolTip("The preset is kept as a starting point, but the macro fishes until it reaches "
                             "the full Calibration goal.")
        self.full.setVisible(self.preset)
        lay.addWidget(self.full)
        self._rod = rod
        self.watch = QRadioButton("I'll reel the first 3 fish myself, the macro watches (recommended)")
        self.auto = QRadioButton("Let the macro reel from the start")
        (self.auto if self.preset else self.watch).setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.watch)
        group.addButton(self.auto)
        lay.addWidget(self.watch)
        lay.addWidget(self.auto)

        self.step_labels = []
        for _text in STEPS:
            lab = label("", "")
            self.step_labels.append([lab, ""])
            lay.addWidget(lab)
        self.progress = QProgressBar()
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
        lay.addWidget(label("What it learned, cast by cast", "StatLabel"))
        self.notes_area = QScrollArea()
        self.notes_area.setWidgetResizable(True)
        self.notes_area.setMinimumHeight(180)
        holder = QWidget()
        self.notes = QVBoxLayout(holder)
        self.notes.setContentsMargins(4, 4, 4, 4)
        self.notes.setSpacing(6)
        self.notes_empty = label("After every cast, win or lose, new colors, gradients and symbols show up here.",
                                 "Faint", wrap=True)
        self.notes.addWidget(self.notes_empty)
        self.notes.addStretch(1)
        self.notes_area.setWidget(holder)
        lay.addWidget(self.notes_area, 1)
        self._notes_seen = 0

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
        self.cast = self._saved_cast()
        self.look = None
        self.phase = "idle"
        self.full.toggled.connect(lambda _on: self._set_goal())
        self._set_goal()
        connect_alive(ctx.calibration_progress, self, self._progress)
        connect_alive(ctx.controller.running_changed, self, self._running)
        self._show_look(self._saved_look())
        self._running(ctx.controller.running)

    def _set_goal(self) -> None:
        quick = self.preset and not self.full.isChecked()
        key = "learning.preset_check_streak" if quick else "learning.calibration_streak"
        self.goal = int(self.ctx.get(key) or (3 if quick else 10))
        if quick:
            self.title.setText(f"Quick check of {self._rod}")
            self.intro.setText(
                "This rod already has a preset (a finished calibration), so the macro only checks that it works "
                f"for you: it fishes until it catches {self.goal} in a row, fine-tuning as it goes. Equip the rod, "
                "stand at the water, press Start and click into Roblox.")
        else:
            self.title.setText(f"Calibrate {self._rod}")
            self.intro.setText(
                "The macro learns how this rod's cast power bar and shake button look, and how its reel looks "
                "(the bar's size and every color it turns, the fish line, and any symbols on them), then fishes until it catches {self.goal} in a row. Equip the "
                "rod, stand at the water, press Start and click into Roblox.")
        for entry, text in zip(self.step_labels, STEPS):
            entry[1] = text.format(goal=self.goal)
        self.progress.setRange(0, self.goal)
        self._render()

    # ------------------------------------------------------------------ actions
    def _start(self) -> None:
        self.info = {}
        self.phase = "watch" if self.watch.isChecked() else "macro"
        if not self.ctx.calibrate(watch=self.watch.isChecked(), full=self.full.isChecked()):
            self.phase = "idle"
            self.detail.setText("Calibration needs Real fishing (Settings > App & window) and no session running.")
        self._render()

    def _running(self, running: bool) -> None:
        self.start.setEnabled(not running)
        self.stop.setEnabled(running and self.ctx.controller.calibrating)
        self.watch.setEnabled(not running)
        self.auto.setEnabled(not running)
        self.full.setEnabled(not running)
        if not running and self.phase == "done":
            self.preset = self.ctx.preset_check_pending()
            self.full.setVisible(self.preset)
        if not running and self.phase not in ("idle", "done"):
            best = int(self.info.get("best", 0))
            self.phase = "done" if best >= self.goal else "stopped"
        self._render()

    def _progress(self, info: dict) -> None:
        self.info.update(info)
        if info.get("phase"):
            self.phase = info["phase"]
        cast = {k: info[k] for k in ("power_learned", "zone_learned", "shake_learned") if k in info}
        if cast:
            self.cast.update(cast)
            self.parts.setText(parts_text(self.look, self.cast))
        if info.get("look") is not None:
            self._show_look(info["look"])
        notes = info.get("notes")
        if notes and notes[0] != self._notes_seen:
            self._notes_seen = notes[0]
            self._add_notes(notes[1])
        self._render()

    def _add_notes(self, notes) -> None:
        """Newest cast on top."""
        self.notes_empty.hide()
        for note in reversed(notes):
            self.notes.insertWidget(1, note_widget(note))
        while self.notes.count() > MAX_NOTES + 2:
            w = self.notes.takeAt(self.notes.count() - 2).widget()
            if w is not None:
                w.deleteLater()
        self.notes_area.verticalScrollBar().setValue(0)

    # ------------------------------------------------------------------ showing
    def _saved_look(self):
        st = self.ctx.current_tuning()
        if not st or not st.look:
            return None
        from fisch_macro.core.reellook import ReelLook
        return ReelLook.from_json(st.look)

    def _saved_cast(self) -> dict:
        st = self.ctx.current_tuning()
        return {"power_learned": bool(st and getattr(st, "power_look", None)),
                "zone_learned": bool(st and getattr(st, "zone_color", "")),
                "shake_learned": bool(st and getattr(st, "shake_look", None))}

    def _show_look(self, look) -> None:
        self.look = look
        while self.chips.count():
            w = self.chips.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        for pix in (self.bar_symbol, self.fish_symbol):
            pix.clear()
        self.parts.setText(parts_text(look, self.cast))
        if look is None:
            return
        for color in look.bar.colors[:6] + look.fish.colors[:2]:
            self.chips.addWidget(swatch(color))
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
            parts.append(f"Done: {self.goal} in a row. This rod is calibrated, and keeps fine-tuning as you fish. "
                         "You can share it with Export preset under Fishing setup > Rod.")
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

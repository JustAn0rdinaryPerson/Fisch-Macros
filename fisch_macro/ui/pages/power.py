"""Auto Relic: how much power each rod with a Sovereign enchant has left, and the refill settings."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from fisch_macro.core import rods
from fisch_macro.ui.pages.base import SettingsPage
from fisch_macro.ui.widgets import Card, GlowProgress, connect_alive, label

HOW = ("A rod enchanted with a Sovereign Relic has a power level: the purple bar above your hotbar. Fishing "
       "drains it and each Enchant Relic adds 5% or each Exalted Relic 10%. The macro reads the bar between catches while it fishes.\n"
       "To let it refill by itself you need the gamepass that puts the Enchant Rod button in your inventory. "
       "Starred relics are never used, so star the ones you want to keep. Set Rod hotbar slot above to the "
       "key (1 to 9) your rod is on. Without the gamepass, refill at the altar; the macro can warn you on Discord when it's time.")


def ago(at: float, now: float | None = None) -> str:
    s = max(0, (time.time() if now is None else now) - at)
    if s < 90:
        return "just now"
    if s < 5400:
        return f"{round(s / 60)} min ago"
    if s < 129600:
        return f"{round(s / 3600)} h ago"
    return f"{round(s / 86400)} days ago"


def details(book, rod: str) -> str:
    """The small line under a rod's level: when it was read, and how long it will last."""
    e = book.get(rod)
    parts = [f"Read {ago(e['at'])}"]
    cost, left = book.per_catch(rod), book.catches_left(rod)
    if cost is not None:
        parts.append(f"about {cost:.2g}% per catch")
        parts.append(f"about {left:,} catches left")
    return " · ".join(parts)


class PowerCard(Card):
    """The picked rod's power on Home. Hidden for rods without a Sovereign enchant."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent=parent)
        self.ctx = ctx
        head = QHBoxLayout()
        self.title = label("Rod power", "CardTitle")
        head.addWidget(self.title)
        head.addStretch(1)
        self.level = label("", "CardTitle")
        head.addWidget(self.level)
        self.body.addLayout(head)
        self.bar = GlowProgress(ctx.palette)
        self.body.addWidget(self.bar)
        self.note = label("", "StatSub", wrap=True)
        foot = QHBoxLayout()
        foot.addWidget(self.note, 1)
        self.open = QPushButton("Auto Relic")
        self.open.setObjectName("Outline")
        self.open.setCursor(Qt.PointingHandCursor)
        self.open.setToolTip("Refill this rod's power with relics by itself")
        self.open.clicked.connect(self._open)
        foot.addWidget(self.open)
        self.body.addLayout(foot)
        connect_alive(ctx.power_changed, self, lambda _i: self.refresh())
        connect_alive(ctx.setting_changed, self,
                      lambda p, _v: p.startswith(("rod.", "power.")) and self.refresh())
        connect_alive(ctx.values_reloaded, self, lambda: self.refresh())
        connect_alive(ctx.controller.running_changed, self, lambda _r: self.refresh())
        self.refresh()

    def _open(self) -> None:
        full = getattr(self.window(), "full", None)
        if full is not None:
            full.open_tab("home", "Auto Relic")

    def refresh(self) -> None:
        self.open.setText(f"Auto Relic: {'on' if self.ctx.get('power.refill') else 'off'}")
        rod = self.ctx.get("rod.name")
        e = self.ctx.power.get(rod)
        first = rods.find_enchant(self.ctx.get("rod.enchant") or "")
        self.setVisible(bool(e) or bool(first and first.sovereign))
        self.title.setText(f"Rod power: {rod}")
        if e is None:
            self.level.setText("–")
            self.bar.set_fraction(0)
            self.note.setText("Not read yet. Start fishing with this rod and it shows here.")
            return
        self.level.setText(f"{e['power']:g}%")
        self.bar.set_fraction(e["power"] / 100)
        self.note.setText(details(self.ctx.power, rod))


class RodLevels(Card):
    """Every rod whose power bar was seen, the lowest first."""

    def __init__(self, ctx, parent=None):
        super().__init__("Your rods", parent=parent)
        self.ctx = ctx
        self.empty = label("No power bar seen yet. Fish with a rod that has a Sovereign enchant and it shows "
                           "up here.", "Muted", wrap=True)
        self.body.addWidget(self.empty)
        self.rows: dict[str, tuple] = {}
        self.lay = QVBoxLayout()
        self.lay.setSpacing(12)
        self.body.addLayout(self.lay)
        connect_alive(ctx.power_changed, self, lambda _i: self.refresh())
        self.refresh()

    def _row(self, rod: str) -> tuple:
        box = QWidget()
        box.setObjectName("Transparent")
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(3)
        head = QHBoxLayout()
        head.addWidget(label(rod, "CardTitle"))
        head.addStretch(1)
        level = label("", "CardTitle")
        head.addWidget(level)
        col.addLayout(head)
        bar = GlowProgress(self.ctx.palette)
        col.addWidget(bar)
        note = label("", "StatSub", wrap=True)
        col.addWidget(note)
        return box, level, bar, note

    def refresh(self) -> None:
        book = self.ctx.power
        self.empty.setVisible(not book.rods)
        for i, rod in enumerate(sorted(book.rods, key=lambda r: book.rods[r]["power"])):
            if rod not in self.rows:
                self.rows[rod] = self._row(rod)
            box, level, bar, note = self.rows[rod]
            self.lay.insertWidget(i, box)
            power = book.rods[rod]["power"]
            level.setText(f"{power:g}%")
            bar.set_fraction(power / 100)
            note.setText(details(book, rod))


def power_page(ctx) -> SettingsPage:
    top = QWidget()
    top.setObjectName("Transparent")
    lay = QVBoxLayout(top)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(12)
    how = Card("How it works")
    how.body.addWidget(label(HOW, "Muted", wrap=True))
    levels = RodLevels(ctx)
    lay.addWidget(levels)
    page = SettingsPage(ctx, "Auto Relic", "Refills the power of rods with a Sovereign enchant, using your relics.",
                        ["power"], top=top, extra=("casting.rod_slot",))
    page.content.insertWidget(page.content.indexOf(page.block) + 1, how)       # the switch first, then the reading
    page.levels = levels
    return page

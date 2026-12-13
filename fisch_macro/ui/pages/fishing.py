"""Fishing page: rod and enchant picker with its stats, then casting, shake and reel settings."""
from __future__ import annotations

import html
import math

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QPushButton

from fisch_macro.core import rods
from fisch_macro.ui.pages.base import Page, SettingsBlock
from fisch_macro.ui.widgets import Card, label, safe_wiki_link

STAT_ROWS = (
    ("lure_speed", "Lure speed", "%", "How fast fish bite. Anything above 99% does nothing extra."),
    ("luck", "Luck", "%", "Chance of rarer fish. Does not change how the macro plays."),
    ("control", "Control", "", "Size of your reel bar. Higher is easier to keep on the fish."),
    ("resilience", "Resilience", "%", "How calm the fish is while reeling. Higher means less jumping."),
    ("progress_speed", "Progress speed", "%", "How fast the reel fills."),
)


def _fmt(value: float, unit: str) -> str:
    if math.isinf(value):
        return ("+" if value > 0 else "-") + "infinite"
    text = f"{value:+g}" if unit else f"{value:+.3g}"
    return f"{text}{unit}"


class RodPanel(Card):
    def __init__(self, ctx, parent=None):
        super().__init__("Combined rod stats", parent)
        self.ctx = ctx
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(4)
        self.values = {}
        for i, (key, name, _unit, tip) in enumerate(STAT_ROWS):
            col = i % 3
            row = (i // 3) * 2
            n = label(name, "StatLabel")
            n.setToolTip(tip)
            v = label("0", "CardTitle")
            v.setToolTip(tip)
            grid.addWidget(n, row, col)
            grid.addWidget(v, row + 1, col)
            self.values[key] = v
        self.max_kg_name = label("Max kg", "StatLabel")
        self.max_kg = label("", "CardTitle")
        grid.addWidget(self.max_kg_name, 2, 2)
        grid.addWidget(self.max_kg, 3, 2)
        self.body.addLayout(grid)
        self.notes = label("", "Muted", wrap=True)
        self.notes.setOpenExternalLinks(True)
        self.body.addWidget(self.notes)
        self.suggest_title = label("Suggested settings for this rod", "StatLabel")
        self.body.addWidget(self.suggest_title)
        self.suggestions = label("", "Tip", wrap=True)
        self.body.addWidget(self.suggestions)
        bar = QHBoxLayout()
        self.apply = QPushButton("Apply suggestions now")
        self.apply.setObjectName("Outline")
        self.apply.clicked.connect(ctx.apply_rod_suggestions)
        bar.addWidget(self.apply)
        bar.addStretch(1)
        src = rods.sources()
        credit = label(f'Stats: <a href="https://fischipedia.org/wiki/Fishing_Rods">official Fisch Wiki</a> '
                       f'({src["rods_retrieved"]}). Edit <code>rods.json</code> when the game changes.', "Faint")
        credit.setOpenExternalLinks(True)
        bar.addWidget(credit)
        self.body.addLayout(bar)
        self.refresh()
        ctx.values_reloaded.connect(self.refresh)
        ctx.setting_changed.connect(lambda path, _v: path.startswith("rod.") and self.refresh())

    def refresh(self) -> None:
        c = self.ctx.rod_combo()
        for key, _name, unit, _tip in STAT_ROWS:
            self.values[key].setText(_fmt(getattr(c, key), unit))
        self.max_kg.setText("Infinite" if c.rod.max_kg is None else f"{c.rod.max_kg:,g}")
        # rods.json is meant to be edited by hand, so its text is escaped and only wiki links are made clickable.
        notes = [html.escape(n) for n in c.notes]
        for e in c.enchants:
            if not e.affects_reel:
                notes.append(html.escape(f"{e.name}: {e.effect}"))
        link = safe_wiki_link(c.rod.wiki, f"{c.rod.name} on the Fisch Wiki")
        if link:
            notes.append(f"{link} (abilities, how to get it)")
        self.notes.setText("<br>".join(notes))
        sug = rods.suggest(c)
        self.suggestions.setText("\n".join(sug.reasons))
        self.apply.setVisible(not self.ctx.get("rod.auto_tune"))


class FishingPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Fishing", "Every setting has a short description. Press the i button for tips.",
                         max_width=860, parent=parent)
        top = SettingsBlock(ctx, ["rod"])
        self.content.addWidget(top)
        self.content.addWidget(RodPanel(ctx))
        self.content.addWidget(SettingsBlock(ctx, ["casting", "shake", "reel"]))
        self.content.addStretch(1)


"""Calculators page: what a fish sells for, and how likely each fish is to bite where you fish.

Both use the official Fisch Wiki's numbers. The value tab follows the wiki's Fish Value Calculator
(core/worth.py); the chance tab follows the wiki's old Fish Chance Calculator (core/chance.py).
"""
from __future__ import annotations

import math

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QCompleter, QDoubleSpinBox, QGridLayout, QHBoxLayout,
    QHeaderView, QLineEdit, QPushButton, QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget,
)

from fisch_macro.core import chance, rods, worth
from fisch_macro.ui.pages.base import Page
from fisch_macro.ui.widgets import Card, label, safe_wiki_link

WIKI = "https://fischipedia.org/wiki/"
GLITCHED = ("Glitched", 0.0)    # the wiki calculator's extra attribute: a Glitched fish sells for nothing
CHANCE_COLUMNS = ["Fish", "Rarity", "Chance", "About 1 in"]


def searchable_combo(min_width: int = 240) -> QComboBox:
    """An editable drop-down you can type in to filter (matches anywhere in the name)."""
    combo = QComboBox()
    combo.setEditable(True)
    combo.setInsertPolicy(QComboBox.NoInsert)
    combo.setMaxVisibleItems(18)
    comp = combo.completer()
    comp.setFilterMode(Qt.MatchContains)
    comp.setCompletionMode(QCompleter.PopupCompletion)
    combo.setMinimumWidth(min_width)
    return combo


def plain(text: str, name: str = "", wrap: bool = False):
    """A label that never reads its text as HTML (names come from data files)."""
    lab = label(text, name, wrap)
    lab.setTextFormat(Qt.PlainText)
    return lab


def wiki_url(page: str) -> str:
    """The wiki page's address, with anything but plain letters and digits percent-encoded."""
    out = []
    for ch in page.replace(" ", "_"):
        if ch.isascii() and (ch.isalnum() or ch in "_()-.,"):
            out.append(ch)
        else:
            out.extend(f"%{b:02X}" for b in ch.encode("utf-8"))
    return WIKI + "".join(out)


def fmt_percent(p: float) -> str:
    """0..1 -> '12.34%', with more digits for tiny chances."""
    pct = p * 100
    if pct == 0:
        return "0%"
    if pct >= 1:
        return f"{pct:.2f}%"
    if pct >= 0.01:
        return f"{pct:.3f}%"
    return f"{pct:.2g}%"


def fmt_one_in(p: float) -> str:
    if p <= 0:
        return "never"
    n = 1 / p
    if n < 10:
        return f"{n:.1f}"
    return f"{round(n):,}"


def fmt_catches(n: float) -> str:
    return "never" if math.isinf(n) else f"{int(n):,}"


def select_data(combo: QComboBox, value) -> bool:
    i = combo.findData(value)
    if i >= 0:
        combo.setCurrentIndex(i)
    return i >= 0


class ValuePanel(QWidget):
    """Fish value: fish, weight, mutation and attributes -> what the merchant pays."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.setObjectName("Transparent")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        pick = Card("Your fish")
        pick.body.addWidget(label(
            "Pick a fish, type its weight and choose its mutation and any attributes. The value is what the "
            "merchant pays, worked out the same way as the official wiki's Fish Value Calculator: the price per "
            "kg times the weight, rounded up, then times the mutation and attributes, rounded up again. Event and "
            "weather sell boosts are not included.", "Muted", wrap=True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        self.fish = searchable_combo(280)
        self.fish.setAccessibleName("Fish")
        for f in worth.all_fish():
            self.fish.addItem(f.name, f.name)
        self.kg = QDoubleSpinBox()
        self.kg.setRange(0.01, 1e9)
        self.kg.setDecimals(2)
        self.kg.setSuffix(" kg")
        self.kg.setMinimumWidth(160)
        self.kg.setAccessibleName("Weight")
        self.kg.setToolTip("The fish's weight in kg, from the catch message. Starts at the fish's base weight.")
        reset = QPushButton("Base weight")
        reset.setToolTip("Sets the weight back to this fish's base weight from the wiki.")
        self.mutation = searchable_combo(240)
        self.mutation.setAccessibleName("Mutation")
        self.mutation.addItem("None", "")
        for name, mult in worth.mutations("mutation"):
            self.mutation.addItem(f"{name}  ·  ×{mult:g}", name)
        grid.addWidget(label("Fish", "Muted"), 0, 0)
        grid.addWidget(self.fish, 0, 1)
        grid.addWidget(label("Weight", "Muted"), 1, 0)
        row = QHBoxLayout()
        row.addWidget(self.kg)
        row.addWidget(reset)
        row.addStretch(1)
        grid.addLayout(row, 1, 1)
        grid.addWidget(label("Mutation", "Muted"), 2, 0)
        grid.addWidget(self.mutation, 2, 1)
        grid.addWidget(label("Attributes", "Muted"), 3, 0)
        attrs = QHBoxLayout()
        self.attrs: dict[str, tuple[QCheckBox, float]] = {}
        for name, mult in worth.mutations("attribute") + [GLITCHED]:
            box = QCheckBox(f"{name} ×{mult:g}")
            box.setToolTip(f"Tick if the fish is {name}. It multiplies the value by {mult:g}.")
            box.toggled.connect(self.update_value)
            self.attrs[name] = (box, mult)
            attrs.addWidget(box)
        attrs.addStretch(1)
        grid.addLayout(attrs, 3, 1)
        grid.setColumnStretch(1, 1)
        pick.body.addLayout(grid)
        lay.addWidget(pick)

        result = Card("Value")
        self.value = plain("", "StatValue")
        self.breakdown = plain("", "Muted", wrap=True)
        self.link = label("", "Faint")
        self.link.setOpenExternalLinks(True)
        result.body.addWidget(self.value)
        result.body.addWidget(self.breakdown)
        result.body.addWidget(self.link)
        lay.addWidget(result)
        lay.addStretch(1)

        self.fish.activated.connect(lambda _i: self.fish_changed())
        self.fish.lineEdit().editingFinished.connect(self._typed)
        self.mutation.activated.connect(lambda _i: self.update_value())
        self.mutation.lineEdit().editingFinished.connect(self._typed_mutation)
        self.kg.valueChanged.connect(self.update_value)
        reset.clicked.connect(self.fish_changed)
        self.fish_changed()

    def _typed(self) -> None:
        hit = worth.search(self.fish.currentText(), 1)
        if hit:
            select_data(self.fish, hit[0].name)
        self.fish_changed()

    def _typed_mutation(self) -> None:
        text = self.mutation.currentText().split("·")[0].strip()
        m = worth.mutation(text)
        if not select_data(self.mutation, m[0] if m and m[1] == "mutation" else ""):
            self.mutation.setCurrentIndex(0)
        self.update_value()

    def current_fish(self) -> worth.Fish | None:
        return worth.find_fish(self.fish.currentData() or "")

    def fish_changed(self) -> None:
        f = self.current_fish()
        if f:
            self.kg.blockSignals(True)
            self.kg.setValue(f.base_kg)
            self.kg.blockSignals(False)
        self.update_value()

    def update_value(self, *_a) -> None:
        f = self.current_fish()
        if not f:
            self.value.setText("Pick a fish")
            self.breakdown.setText("")
            self.link.setText("")
            return
        kg = self.kg.value()
        mut = self.mutation.currentData() or ""
        mult = worth.mutation(mut)[2] if mut else 1.0
        picked = [(n, m) for n, (box, m) in self.attrs.items() if box.isChecked()]
        attr_mult = math.prod(m for _n, m in picked)
        base = math.ceil(round(f.per_kg * kg, 6))
        total = max(0, math.ceil(round(base * mult * attr_mult, 6)))
        self.value.setText(worth.money(total))
        lines = [
            f"{f.name} ({f.rarity}): base {f.base_kg:,.6g} kg sells for {worth.money(f.base_value)}, "
            f"so {f.per_kg:,.4g} C$ per kg.",
            f"At {kg:,.2f} kg: {f.per_kg:,.4g} × {kg:,.2f} = {worth.money(base)} (rounded up).",
        ]
        if mut or picked:
            parts = ([f"{mut} ×{mult:g}"] if mut else []) + [f"{n} ×{m:g}" for n, m in picked]
            lines.append(f"Then {' × '.join(parts)} = ×{mult * attr_mult:,.4g}, rounded up: {worth.money(total)}.")
        self.breakdown.setText("\n".join(lines))
        self.link.setText(safe_wiki_link(wiki_url(f.name), f"{f.name} on the Fisch Wiki"))


class ChancePanel(QWidget):
    """Catch chances: where and how you fish -> each fish's chance per catch."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("Transparent")
        self.rows: list[chance.FishChance] = []
        self._loading = True
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        setup = Card("Where and how you fish")
        setup.body.addWidget(label(
            "Choose your spot and gear. The chances use the official Fisch Wiki's catch data and the rules of "
            "the wiki's chance calculator: luck, weather, season, time of day, bait and abundance all change "
            "them. Fish you can't land (too heavy for your rod) get 0%.", "Muted", wrap=True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)

        self.pool = searchable_combo(300)
        for p in chance.pools():
            self.pool.addItem(p["display"] + ("  (limited)" if p.get("limited") else ""), p["name"])
        self.abundance = QComboBox()
        self.abundance.setToolTip("Fishing in an abundance spot makes its fish much more common.")
        self.rod = searchable_combo(240)
        for name in chance.rod_names():
            self.rod.addItem(name, name)
        self.passive = QComboBox()
        self.passive.setToolTip("Some rods have a passive that changes luck while it is active.")
        self.enchant = searchable_combo(220)
        self.enchant2 = searchable_combo(220)
        self.enchant.addItem("None", "")
        self.enchant2.addItem("None", "")
        for e in rods.main_enchants():
            self.enchant.addItem(e.name, e.name)
        for e in rods.enchants("secondary"):
            self.enchant2.addItem(e.name, e.name)
        self.bait = searchable_combo(220)
        self.bait.addItem("None", "")
        for name in chance.bait_names():
            self.bait.addItem(name, name)
        self.weather = QComboBox()
        for w in chance.WEATHERS:
            self.weather.addItem(w, w)
        self.time = QComboBox()
        for t in chance.TIMES:
            self.time.addItem(t, t)
        self.season = QComboBox()
        for s in chance.SEASONS:
            self.season.addItem(s, s)
        self.season.setToolTip("Starts at the season in the game right now (seasons change every 9.6 hours).")
        self.server = QDoubleSpinBox()
        self.server.setRange(1, 100)
        self.server.setDecimals(1)
        self.server.setPrefix("×")
        self.server.setToolTip("The server luck boost, e.g. ×2 when someone used a server luck item. ×1 = none.")
        self.extra = QSpinBox()
        self.extra.setRange(0, 100000)
        self.extra.setSuffix("%")
        self.extra.setSingleStep(10)
        self.extra.setToolTip("Extra luck from potions, totems, status effects and so on, added to your rod's luck.")
        self.admin = searchable_combo(220)
        self.admin.addItem("None", "")
        for name in chance.admin_events():
            self.admin.addItem(name, name)
        self.admin.setToolTip("An admin event takes a fixed share of all catches for its own fish.")

        pairs = [("Location", self.pool), ("Abundance spot", self.abundance), ("Rod", self.rod),
                 ("Rod passive", self.passive), ("Enchant", self.enchant), ("Secondary enchant", self.enchant2),
                 ("Bait", self.bait), ("Weather", self.weather), ("Time", self.time), ("Season", self.season),
                 ("Server luck", self.server), ("Extra luck", self.extra), ("Admin event", self.admin)]
        self.field_labels: dict[QWidget, QWidget] = {}
        for i, (text, w) in enumerate(pairs):
            r, c = divmod(i, 2)
            lab = label(text, "Muted")
            self.field_labels[w] = lab
            w.setAccessibleName(text)
            grid.addWidget(lab, r, c * 2)
            grid.addWidget(w, r, c * 2 + 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        setup.body.addLayout(grid)

        setup.body.addWidget(label("Events and extras", "StatLabel"))
        boxes = QHBoxLayout()
        self.events: dict[str, QCheckBox] = {}
        for name in chance.limited_events():
            box = QCheckBox(name)
            box.setToolTip("Tick while this limited-time event is running. Lucky Event doubles luck; others add "
                           "or remove fish in some spots.")
            self.events[name] = box
            boxes.addWidget(box)
        boxes.addStretch(1)
        setup.body.addLayout(boxes)
        extras = QHBoxLayout()
        self.lucky_pool = QCheckBox("Lucky Pool (+55 luck)")
        self.fishing_luck = QCheckBox("Fishing Luck mini-event")
        self.fireflies = QCheckBox("Night of the Fireflies")
        self.hunt_done = QCheckBox("Hunt target already caught")
        self.mastery = QCheckBox("Rod mastery done")
        self.fishing_luck.setToolTip("The Fishing Luck mini-event adds ×0.5 to the luck multiplier.")
        self.fireflies.setToolTip("Night of the Fireflies doubles night fish.")
        self.hunt_done.setToolTip("Once a hunt's target is caught, its share goes to the other fish.")
        for box in (self.lucky_pool, self.fishing_luck, self.fireflies, self.hunt_done, self.mastery):
            extras.addWidget(box)
        extras.addStretch(1)
        setup.body.addLayout(extras)
        self.summary = plain("", "Tip", wrap=True)
        setup.body.addWidget(self.summary)
        lay.addWidget(setup)

        results = Card("Chance per catch")
        top = QHBoxLayout()
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Find a fish…")
        self.filter.setClearButtonEnabled(True)
        self.filter.setMaximumWidth(260)
        self.filter.setAccessibleName("Find a fish")
        top.addWidget(self.filter)
        top.addStretch(1)
        top.addWidget(label("Click a fish to see how many catches it takes.", "Faint"))
        results.body.addLayout(top)
        self.table = QTableWidget(0, len(CHANCE_COLUMNS))
        self.table.setHorizontalHeaderLabels(CHANCE_COLUMNS)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.ResizeToContents)
        head.setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setMinimumHeight(360)
        results.body.addWidget(self.table)
        lay.addWidget(results)

        target = Card("Your target fish")
        trow = QHBoxLayout()
        self.target_name = plain("Click a fish in the list above.", "BigValue")
        trow.addWidget(self.target_name, 1)
        trow.addWidget(label("Catches", "Muted"))
        self.casts = QSpinBox()
        self.casts.setRange(1, 1_000_000)
        self.casts.setValue(100)
        self.casts.setAccessibleName("Number of catches")
        self.casts.setToolTip("How many catches you plan to make.")
        trow.addWidget(self.casts)
        target.body.addLayout(trow)
        self.target_info = plain("", "Muted", wrap=True)
        target.body.addWidget(self.target_info)
        lay.addWidget(target)
        credit = label(f'Catch data: <a href="{WIKI}Fishing">official Fisch Wiki</a> '
                       f'({chance.data().get("_retrieved", "")}). Rebuild with tools/import_wiki_data.py chances '
                       f'when the game changes.', "Faint")
        credit.setOpenExternalLinks(True)
        lay.addWidget(credit)
        lay.addStretch(1)

        self._defaults()
        for combo in (self.pool, self.rod, self.enchant, self.enchant2, self.bait, self.admin):
            combo.activated.connect(lambda _i, c=combo: self._picked(c))
            combo.lineEdit().editingFinished.connect(lambda c=combo: self._typed(c))
        for combo in (self.abundance, self.passive, self.weather, self.time, self.season):
            combo.currentIndexChanged.connect(lambda _i: self.recalc())
        self.server.valueChanged.connect(lambda _v: self.recalc())
        self.extra.valueChanged.connect(lambda _v: self.recalc())
        for box in [*self.events.values(), self.lucky_pool, self.fishing_luck, self.fireflies, self.hunt_done,
                    self.mastery]:
            box.toggled.connect(lambda _on: self.recalc())
        self.filter.textChanged.connect(lambda _t: self.fill_table())
        self.table.itemSelectionChanged.connect(self.update_target)
        self.casts.valueChanged.connect(lambda _v: self.update_target())
        self._loading = False
        self._pool_changed()
        self._rod_changed()
        self.recalc()

    # --- inputs -----------------------------------------------------------------------------------------
    def _defaults(self) -> None:
        """Starts from the rod and enchants picked in the app's settings and the season in the game now."""
        select_data(self.pool, "Ocean") or self.pool.setCurrentIndex(0)
        select_data(self.rod, self.ctx.get("rod.name")) or select_data(self.rod, "Flimsy Rod")
        select_data(self.enchant, self.ctx.get("rod.enchant") or "")
        select_data(self.enchant2, self.ctx.get("rod.secondary_enchant") or "")
        select_data(self.season, chance.current_season())

    def _picked(self, combo: QComboBox) -> None:
        if combo is self.pool:
            self._pool_changed()
        elif combo is self.rod:
            self._rod_changed()
        self.recalc()

    def _typed(self, combo: QComboBox) -> None:
        """Typed text that isn't an exact item: take the first item that contains it, else undo."""
        text = combo.currentText().strip().casefold()
        if combo.findText(combo.currentText(), Qt.MatchFixedString) < 0:
            for i in range(combo.count()):
                if text and text in combo.itemText(i).casefold():
                    combo.setCurrentIndex(i)
                    break
        if combo.currentIndex() >= 0:
            combo.setEditText(combo.itemText(combo.currentIndex()))
        self._picked(combo)

    def _pool_changed(self) -> None:
        p = chance.pool(self.pool.currentData() or "") or {}
        spots = p.get("abundance", {})
        self.abundance.blockSignals(True)
        self.abundance.clear()
        if not p.get("force_abundance"):
            self.abundance.addItem("None", "")
        for fish, ch in spots.items():
            self.abundance.addItem(f"{fish}" + (f"  (+{ch:g})" if ch else "  (×1.7)"), fish)
        self.abundance.blockSignals(False)
        self.abundance.setEnabled(self.abundance.count() > 1)
        self.lucky_pool.setVisible(bool(p.get("lucky_pools")))
        if not p.get("lucky_pools"):
            self.lucky_pool.setChecked(False)
        self.hunt_done.setVisible(bool(p.get("hunt_fish")))
        if not p.get("hunt_fish"):
            self.hunt_done.setChecked(False)

    def _rod_changed(self) -> None:
        states = chance.passive_states(self.rod.currentData() or "")
        self.passive.blockSignals(True)
        self.passive.clear()
        self.passive.addItem("Inactive", "")
        for s in states:
            self.passive.addItem(s, s)
        self.passive.blockSignals(False)
        self.passive.setVisible(bool(states))
        self.field_labels[self.passive].setVisible(bool(states))

    def conditions(self) -> chance.Conditions:
        return chance.Conditions(
            pool=self.pool.currentData() or "", rod=self.rod.currentData() or "",
            enchant=self.enchant.currentData() or "", secondary_enchant=self.enchant2.currentData() or "",
            bait=self.bait.currentData() or "", weather=self.weather.currentData(), time=self.time.currentData(),
            season=self.season.currentData(), server_luck=self.server.value(), extra_luck=self.extra.value(),
            abundance=self.abundance.currentData() or "", admin_event=self.admin.currentData() or "",
            limited_events=[n for n, b in self.events.items() if b.isChecked()],
            passive_state=self.passive.currentData() or "", lucky_pool=self.lucky_pool.isChecked(),
            fishing_luck_event=self.fishing_luck.isChecked(), fireflies=self.fireflies.isChecked(),
            hunt_depleted=self.hunt_done.isChecked(), mastery=self.mastery.isChecked())

    # --- results ----------------------------------------------------------------------------------------
    def recalc(self) -> None:
        if self._loading:
            return
        cond = self.conditions()
        calc = chance.Calculator(cond)
        self.rows = calc.run()
        luck, mult, strength = calc.base_luck(), calc.multiplier(), calc.max_weight()
        kg = "any weight" if math.isinf(strength) else f"fish up to {strength:,.6g} kg"
        self.summary.setText(f"Luck {luck:,.0f}% × {mult:g} (server and weather)  ·  your rod lands {kg}  ·  "
                             f"{sum(1 for r in self.rows if r.chance > 0)} things can bite here.")
        self.fill_table()

    def fill_table(self) -> None:
        keep = self.selected_name()
        needle = self.filter.text().strip().casefold()
        rows = [r for r in self.rows if r.chance > 0 and (not needle or needle in r.name.casefold())]
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            note = "  (capped)" if r.capped else ""
            cells = [r.name, r.rarity, fmt_percent(r.chance) + note, fmt_one_in(r.chance)]
            for j, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if j:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter if j > 1 else Qt.AlignLeft | Qt.AlignVCenter)
                if j == 2 and r.capped:
                    item.setToolTip("This fish hit the wiki's weight cap, so more luck won't raise it further.")
                item.setData(Qt.UserRole, r.name)
                self.table.setItem(i, j, item)
            if r.name == keep:
                self.table.selectRow(i)
        self.table.blockSignals(False)
        self.update_target()

    def selected_name(self) -> str:
        items = self.table.selectedItems()
        return items[0].data(Qt.UserRole) if items else getattr(self, "_target", "")

    def update_target(self) -> None:
        name = self.selected_name()
        self._target = name
        row = next((r for r in self.rows if r.name == name), None)
        if not row:
            self.target_name.setText("Click a fish in the list above.")
            self.target_info.setText("")
            return
        n = self.casts.value()
        self.target_name.setText(f"{row.name}: {fmt_percent(row.chance)} per catch")
        if row.chance <= 0:
            self.target_info.setText("It can't bite here with this setup.")
            return
        self.target_info.setText(
            f"Chance to get at least one in {n:,} catches: {fmt_percent(chance.within(row.chance, n))}.\n"
            f"Catches for a 50% chance: {fmt_catches(chance.catches_for(row.chance, 0.5))}  ·  "
            f"90%: {fmt_catches(chance.catches_for(row.chance, 0.9))}  ·  "
            f"99%: {fmt_catches(chance.catches_for(row.chance, 0.99))}.\n"
            f"On average one every {fmt_one_in(row.chance)} catches.")


class CalculatorsPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Calculators", "Work out what a fish is worth and how likely a fish is to bite, "
                         "using the official Fisch Wiki's numbers.", parent=parent)
        switch = QHBoxLayout()
        switch.setSpacing(8)
        self.tabs = QButtonGroup(self)
        self.stack = QStackedWidget()
        self.stack.setObjectName("Transparent")
        for i, (text, panel) in enumerate([("Fish value", ValuePanel(ctx)), ("Catch chance", ChancePanel(ctx))]):
            b = QPushButton(text)
            b.setObjectName("Segment")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.tabs.addButton(b, i)
            switch.addWidget(b)
            self.stack.addWidget(panel)
        switch.addStretch(1)
        self.tabs.button(0).setChecked(True)
        self.tabs.idClicked.connect(self.stack.setCurrentIndex)
        self.content.addLayout(switch)
        self.content.addWidget(self.stack)
        self.value_panel = self.stack.widget(0)
        self.chance_panel = self.stack.widget(1)

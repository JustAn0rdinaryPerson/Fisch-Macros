"""Calculators page: fish value, catch chance, Personal Aquarium earnings and XP to level.

Both use the official Fisch Wiki's numbers. The value tab follows the wiki's Fish Value Calculator
(core/worth.py); the chance tab uses the wiki's current fish data with the rules of the wiki's Fish Chance
Calculator (core/chance.py), and shows each fish's picture (core/fishpics.py) and what it prefers.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QCompleter, QDoubleSpinBox, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QStackedWidget, QTableWidget,
    QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from fisch_macro.core import aquarium, chance, fishpics, levels, rods, worth
from fisch_macro.ui.pages.base import Page
from fisch_macro.ui.widgets import Card, label, safe_wiki_link

WIKI = "https://fischipedia.org/wiki/"
GLITCHED = ("Glitched", 0.0)    # the wiki calculator's extra attribute: a Glitched fish sells for nothing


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
        attrs = QGridLayout()      # three per row, so the card fits a small window
        attrs.setHorizontalSpacing(14)
        self.attrs: dict[str, tuple[QCheckBox, float]] = {}
        for n, (name, mult) in enumerate(worth.mutations("attribute") + [GLITCHED]):
            box = QCheckBox(f"{name} ×{mult:g}")
            box.setToolTip(f"Tick if the fish is {name}. It multiplies the value by {mult:g}.")
            box.toggled.connect(self.update_value)
            self.attrs[name] = (box, mult)
            attrs.addWidget(box, n // 3, n % 3)
        attrs.setColumnStretch(3, 1)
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


FISH_COLUMNS = ["Fish", "Rarity", "Chance", "About 1 in", "Weather", "Time", "Season", "Bait"]
STAYS_INSIDE = "It would rather stay inside..."


def prefs(info: dict | None) -> list[str]:
    """A fish's liked weather, time, season and bait, as shown in the table ('Any' when it has none)."""
    info = info or {}
    weather = [("None (stays inside)" if w == STAYS_INSIDE else w) for w in info.get("weather", [])]
    return [", ".join(weather) or "Any", info.get("time") or "Any", ", ".join(info.get("seasons", [])) or "Any",
            ", ".join(info.get("bait", [])) or "Any"]


PICTURE_SIZE = 150


def preference_lines(name: str, info: dict | None) -> list[str]:
    """What a fish likes, in words, for the target card."""
    info = info or {}
    weather, time_, season, bait = prefs(info)
    lines = [f"Bait: {bait}", f"Weather: {weather}", f"Time of day: {time_}", f"Season: {season}"]
    if info.get("pool_chance"):
        lines.append(f"Set chance: about 1 in {1 / info['pool_chance']:,.0f} catches where it bites.")
    spots = chance.spots_of(name)
    if spots:
        shown = ", ".join(" › ".join(chance.location_path(s)) for s in spots[:6])
        more = f" and {len(spots) - 6} more" if len(spots) > 6 else ""
        lines.append(f"Bites at: {shown}{more}.")
    return lines


class _PictureRelay(QObject):
    """Brings a picture from the download thread back to the window's thread."""
    arrived = Signal(str, object, str)


class ChancePanel(QWidget):
    """Catch chances: your gear and conditions, then a location list (location > spot) with each spot's fish."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("Transparent")
        self.rows: list[chance.FishChance] = []
        self._loading = True
        self._target = ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        setup = Card("Your gear and the conditions")
        setup.body.addWidget(label(
            "Set your rod, bait, weather, time of day and season, then pick a spot below. The chances use the "
            "official Fisch Wiki's catch data and the rules of the wiki's chance calculator. Fish you can't land "
            "(too heavy for your rod) get 0%.", "Muted", wrap=True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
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
        self.bait.setToolTip("Your bait. Fish that like it (Bait column) are more likely and can go past the cap.")
        self.weather = QComboBox()
        for w in chance.WEATHERS:
            self.weather.addItem(w, w)
        self.weather.setToolTip("The weather now. Fish that like it (Weather column) are ×1.35 more likely.")
        self.time = QComboBox()
        for t in chance.TIMES:
            self.time.addItem(t, t)
        self.time.setToolTip("Day or night. Fish that only come out at the other time are 4 times less likely.")
        self.season = QComboBox()
        for s in chance.SEASONS:
            self.season.addItem(s, s)
        self.season.setToolTip("Starts at the season in the game right now (seasons change every 9.6 hours). "
                               "Fish that like it are ×1.2, fish that like another season ×0.9.")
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
        for name in chance.everyday_admin_events():
            self.admin.addItem(name, name)
        self.admin.setToolTip("An admin event takes a fixed share of all catches for its own fish.")

        pairs = [("Rod", self.rod), ("Rod passive", self.passive), ("Enchant", self.enchant),
                 ("Secondary enchant", self.enchant2), ("Bait", self.bait), ("Weather", self.weather),
                 ("Time", self.time), ("Season", self.season), ("Server luck", self.server),
                 ("Extra luck", self.extra), ("Admin event", self.admin)]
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

        setup.body.addWidget(label("Extras", "StatLabel"))
        extras = QHBoxLayout()
        # Limited-time events show only while the wiki says they are running; holiday and past ones stay hidden.
        self.events: dict[str, QCheckBox] = {}
        for name in chance.event_switches():
            box = QCheckBox(name)
            box.setToolTip("Tick while this limited-time event is running.")
            self.events[name] = box
            extras.addWidget(box)
        self.lucky_pool = QCheckBox("Lucky Pool (+55 luck)")
        self.fishing_luck = QCheckBox("Fishing Luck mini-event")
        self.fireflies = QCheckBox("Night of the Fireflies")
        self.hunt_done = QCheckBox("Hunt target already caught")
        self.lucky_pool.setToolTip("A Lucky Pool at this spot adds 55 luck.")
        self.fishing_luck.setToolTip("The Fishing Luck mini-event adds ×0.5 to the luck multiplier.")
        self.fireflies.setToolTip("Night of the Fireflies doubles night fish.")
        self.hunt_done.setToolTip("Once a hunt's target is caught, its share goes to the other fish.")
        for box in (self.lucky_pool, self.fishing_luck, self.fireflies, self.hunt_done):
            extras.addWidget(box)
        extras.addStretch(1)
        setup.body.addLayout(extras)
        self.summary = plain("", "Tip", wrap=True)
        setup.body.addWidget(self.summary)
        lay.addWidget(setup)

        where = Card("Fish by location")
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search a fish or a location…")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(280)
        self.search.setAccessibleName("Search a fish or a location")
        self.search.setToolTip("Type a fish to see every spot it can bite in, or a location to find it.")
        top.addWidget(self.search)
        self.found = plain("", "Muted")
        top.addWidget(self.found, 1)
        where.body.addLayout(top)
        split = QHBoxLayout()
        split.setSpacing(12)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumWidth(270)
        self.tree.setMaximumWidth(330)
        self.tree.setMinimumHeight(440)
        self.tree.setAccessibleName("Locations")
        self._build_tree()
        split.addWidget(self.tree)
        right = QVBoxLayout()
        right.setSpacing(8)
        head = QHBoxLayout()
        self.place = plain("", "BigValue")
        head.addWidget(self.place, 1)
        self.abundance_label = label("Abundance spot", "Muted")
        head.addWidget(self.abundance_label)
        self.abundance = QComboBox()
        self.abundance.setAccessibleName("Abundance spot")
        self.abundance.setToolTip("Fishing in an abundance spot makes its fish much more common.")
        head.addWidget(self.abundance)
        right.addLayout(head)
        self.table = QTableWidget(0, len(FISH_COLUMNS))
        self.table.setHorizontalHeaderLabels(FISH_COLUMNS)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setMinimumHeight(400)
        right.addWidget(self.table, 1)
        right.addWidget(label("Weather, Time, Season and Bait show what each fish likes. Click a fish to see how "
                              "many catches it takes.", "Faint", wrap=True))
        split.addLayout(right, 1)
        where.body.addLayout(split)
        lay.addWidget(where)

        target = Card("Your target fish")
        trow = QHBoxLayout()
        self.target_name = plain("Click a fish in the list above.", "BigValue")
        self.target_name.setWordWrap(True)
        trow.addWidget(self.target_name, 1)
        trow.addWidget(label("Catches", "Muted"))
        self.casts = QSpinBox()
        self.casts.setRange(1, 1_000_000)
        self.casts.setValue(100)
        self.casts.setAccessibleName("Number of catches")
        self.casts.setToolTip("How many catches you plan to make.")
        trow.addWidget(self.casts)
        target.body.addLayout(trow)
        body = QHBoxLayout()
        body.setSpacing(14)
        self.picture = QLabel()
        self.picture.setFixedSize(PICTURE_SIZE, PICTURE_SIZE)
        self.picture.setAlignment(Qt.AlignCenter)
        self.picture.setAccessibleName("Fish picture")
        self.picture.setObjectName("Muted")
        self.picture.setWordWrap(True)
        self.picture.hide()
        body.addWidget(self.picture, 0, Qt.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(6)
        self.target_info = plain("", "Muted", wrap=True)
        texts.addWidget(self.target_info)
        texts.addWidget(label("What it prefers", "Tip"))
        self.target_prefs = plain("", "", wrap=True)
        texts.addWidget(self.target_prefs)
        self.target_link = label("", "Faint")
        self.target_link.setOpenExternalLinks(True)
        texts.addWidget(self.target_link)
        body.addLayout(texts, 1)
        target.body.addLayout(body)
        target.body.addWidget(label(
            "Pictures come from the official Fisch Wiki's image server (static.wikitide.net) over a checked secure "
            "connection, the first time you look at a fish, and are kept on this PC after that.", "Faint", wrap=True))
        lay.addWidget(target)
        self._pictures = _PictureRelay(self)
        self._pictures.arrived.connect(self._picture_arrived)
        self._picture_for = ""
        credit = label(f'Catch data: <a href="{WIKI}Fishing">official Fisch Wiki</a> '
                       f'({chance.data().get("_retrieved", "")}). Rebuild with tools/import_wiki_data.py chances '
                       f'when the game changes.', "Faint")
        credit.setOpenExternalLinks(True)
        lay.addWidget(credit)
        lay.addStretch(1)

        self._defaults()
        for combo in (self.rod, self.enchant, self.enchant2, self.bait, self.admin):
            combo.activated.connect(lambda _i, c=combo: self._picked(c))
            combo.lineEdit().editingFinished.connect(lambda c=combo: self._typed(c))
        for combo in (self.abundance, self.passive, self.weather, self.time, self.season):
            combo.currentIndexChanged.connect(lambda _i: self.recalc())
        self.server.valueChanged.connect(lambda _v: self.recalc())
        self.extra.valueChanged.connect(lambda _v: self.recalc())
        for box in [*self.events.values(), self.lucky_pool, self.fishing_luck, self.fireflies, self.hunt_done]:
            box.toggled.connect(lambda _on: self.recalc())
        self.tree.currentItemChanged.connect(lambda item, _old: self._tree_picked(item))
        self.search.textChanged.connect(lambda _t: self.apply_search())
        self.table.itemSelectionChanged.connect(self.update_target)
        self.casts.valueChanged.connect(lambda _v: self.update_target())
        self._loading = False
        self._rod_changed()
        self.select_pool("Ocean")

    # --- locations --------------------------------------------------------------------------------------
    def _build_tree(self) -> None:
        """Locations, then the spots inside them (and spots inside those), each holding its fish table."""
        self.pool_items: dict[str, QTreeWidgetItem] = {}
        nodes: dict[tuple[str, ...], QTreeWidgetItem] = {}
        for p in sorted(chance.everyday_pools(), key=lambda p: [s.casefold() for s in chance.location_path(p["name"])]):
            path = chance.location_path(p["name"])
            for depth in range(1, len(path) + 1):
                key = tuple(path[:depth])
                if key not in nodes:
                    parent = nodes.get(key[:-1])
                    item = QTreeWidgetItem([key[-1]])
                    if parent is None:
                        self.tree.addTopLevelItem(item)
                    else:
                        parent.addChild(item)
                    nodes[key] = item
            item = nodes[tuple(path)]
            item.setData(0, Qt.UserRole, p["name"])
            item.setToolTip(0, f"{len(set(p['fish']))} kinds of fish and items")
            self.pool_items[p["name"]] = item

    def select_pool(self, name: str) -> None:
        item = self.pool_items.get(name)
        if item is None and self.pool_items:
            item = next(iter(self.pool_items.values()))
        if item is not None:
            parent = item.parent()
            while parent is not None:
                parent.setExpanded(True)
                parent = parent.parent()
            self.tree.setCurrentItem(item)

    def current_pool(self) -> str:
        item = self.tree.currentItem()
        return (item.data(0, Qt.UserRole) or "") if item else ""

    def _tree_picked(self, item) -> None:
        if item is None:
            return
        if not item.data(0, Qt.UserRole):
            # A location that is only a group: open it and show its first spot.
            item.setExpanded(True)
            for i in range(item.childCount()):
                child = item.child(i)
                if not child.isHidden():
                    self.tree.setCurrentItem(child)
                    return
            return
        self._pool_changed()
        self.recalc()

    def apply_search(self) -> None:
        """Hides spots that don't match: by location name, or by having a fish whose name matches."""
        needle = self.search.text().strip().casefold()
        fish_hits = {n for n in chance.data()["fish"] if needle and needle in n.casefold()}
        shown = 0
        for name, item in self.pool_items.items():
            p = chance.pool(name) or {}
            ok = (not needle or needle in name.casefold() or bool(fish_hits & set(p.get("fish", []))))
            item.setHidden(not ok)
            shown += ok
        self._fix_groups()
        if needle and fish_hits:
            names = sorted(fish_hits, key=lambda n: (not n.casefold().startswith(needle), len(n)))
            first = names[0] if len(names) == 1 or names[0].casefold() == needle else f"{len(names)} fish"
            self.found.setText(f"{first}: found in {shown} spots" if shown else f"{first}: not in any spot")
        elif needle:
            self.found.setText(f"{shown} spots match" if shown else "Nothing matches")
        else:
            self.found.setText("")
        if needle and shown and (not self.current_pool() or self.tree.currentItem().isHidden()):
            self.select_pool(next(n for n, it in self.pool_items.items() if not it.isHidden()))
        if needle:
            self.tree.expandAll()
        self.fill_table()

    def _fix_groups(self) -> None:
        """Shows a location if it or any spot inside it is shown."""
        def walk(item) -> bool:
            any_child = False
            for i in range(item.childCount()):
                any_child = walk(item.child(i)) or any_child
            own = bool(item.data(0, Qt.UserRole)) and not self._hidden_pool(item)
            item.setHidden(not (own or any_child))
            return own or any_child
        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i))

    def _hidden_pool(self, item) -> bool:
        needle = self.search.text().strip().casefold()
        if not needle:
            return False
        name = item.data(0, Qt.UserRole)
        p = chance.pool(name) or {}
        return not (needle in name.casefold() or any(needle in f.casefold() for f in p.get("fish", [])))

    # --- inputs -----------------------------------------------------------------------------------------
    def _defaults(self) -> None:
        """Starts from the rod and enchants picked in the app's settings and the season in the game now."""
        select_data(self.rod, self.ctx.get("rod.name")) or select_data(self.rod, "Flimsy Rod")
        select_data(self.enchant, self.ctx.get("rod.enchant") or "")
        select_data(self.enchant2, self.ctx.get("rod.secondary_enchant") or "")
        select_data(self.season, chance.current_season())

    def _picked(self, combo: QComboBox) -> None:
        if combo is self.rod:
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
        p = chance.pool(self.current_pool()) or {}
        self.place.setText(" › ".join(chance.location_path(p.get("name", ""))))
        spots = p.get("abundance", {})
        self.abundance.blockSignals(True)
        self.abundance.clear()
        if not p.get("force_abundance"):
            self.abundance.addItem("None", "")
        for fish, ch in spots.items():
            self.abundance.addItem(f"{fish}" + (f"  (+{ch:g})" if ch else "  (×1.7)"), fish)
        self.abundance.blockSignals(False)
        has = bool(spots)
        self.abundance.setVisible(has)
        self.abundance_label.setVisible(has)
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

    def _second_enchant(self) -> str:
        """The secondary enchant, or "" while the main one (Northstar, a Sovereign enchant...) fills both slots."""
        main = rods.find_enchant(self.enchant.currentData() or "")
        free = main is None or not main.fills_both
        self.enchant2.setEnabled(free)
        self.enchant2.setToolTip("" if free else f"{main.name} takes both enchant slots.")
        return (self.enchant2.currentData() or "") if free else ""

    def conditions(self) -> chance.Conditions:
        return chance.Conditions(
            pool=self.current_pool(), rod=self.rod.currentData() or "",
            enchant=self.enchant.currentData() or "", secondary_enchant=self._second_enchant(),
            bait=self.bait.currentData() or "", weather=self.weather.currentData(), time=self.time.currentData(),
            season=self.season.currentData(), server_luck=self.server.value(), extra_luck=self.extra.value(),
            abundance=self.abundance.currentData() or "", admin_event=self.admin.currentData() or "",
            limited_events=[n for n, b in self.events.items() if b.isChecked()],
            passive_state=self.passive.currentData() or "", lucky_pool=self.lucky_pool.isChecked(),
            fishing_luck_event=self.fishing_luck.isChecked(), fireflies=self.fireflies.isChecked(),
            hunt_depleted=self.hunt_done.isChecked(), holiday_fish=False)

    # --- results ----------------------------------------------------------------------------------------
    def recalc(self) -> None:
        if self._loading or not self.current_pool():
            return
        calc = chance.Calculator(self.conditions())
        self.rows = calc.run()
        luck, mult, strength = calc.base_luck(), calc.multiplier(), calc.max_weight()
        kg = "any weight" if math.isinf(strength) else f"fish up to {strength:,.6g} kg"
        self.summary.setText(f"Luck {luck:,.0f}% × {mult:g} (server and weather)  ·  your rod lands {kg}  ·  "
                             f"{sum(1 for r in self.rows if r.chance > 0)} things can bite at this spot.")
        self.fill_table()

    def fill_table(self) -> None:
        keep = self.selected_name()
        needle = self.search.text().strip().casefold()
        rows = [r for r in self.rows if r.chance > 0]
        if needle and needle not in self.current_pool().casefold():
            rows = [r for r in rows if needle in r.name.casefold()]
        fish = chance.data()["fish"]
        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            cells = [r.name, r.rarity, fmt_percent(r.chance) + ("  (capped)" if r.capped else ""),
                     fmt_one_in(r.chance), *prefs(fish.get(r.name))]
            for j, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if j in (2, 3):
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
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
        return items[0].data(Qt.UserRole) if items else self._target

    def update_target(self) -> None:
        name = self.selected_name()
        self._target = name
        row = next((r for r in self.rows if r.name == name), None)
        if not row:
            self.target_name.setText("Click a fish in the list above.")
            self.target_info.setText("")
            self.target_prefs.setText("")
            self.target_link.setText("")
            self.show_picture("")
            return
        info = chance.fish_info(row.name)
        self.target_prefs.setText("\n".join(preference_lines(row.name, info)))
        self.target_link.setText(safe_wiki_link(wiki_url(row.name), f"{row.name} on the Fisch Wiki"))
        self.show_picture((info or {}).get("image", ""))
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


    # --- picture ----------------------------------------------------------------------------------------
    def show_picture(self, image: str) -> None:
        """Shows the fish's picture: from this PC if it was seen before, else downloaded in the background."""
        self._picture_for = image
        if not image:
            self.picture.hide()
            return
        self.picture.show()
        self.picture.setPixmap(QPixmap())
        self.picture.setText("Loading picture…")
        fishpics.fetch_async(image, self._pictures.arrived.emit)

    def _picture_arrived(self, image: str, data, error: str) -> None:
        if image != self._picture_for:
            return                      # the user already moved on to another fish
        pix = QPixmap()
        if data and pix.loadFromData(bytes(data)):
            self.picture.setText("")
            self.picture.setPixmap(pix.scaled(PICTURE_SIZE, PICTURE_SIZE, Qt.KeepAspectRatio,
                                              Qt.SmoothTransformation))
            self.picture.setToolTip("")
        else:
            self.picture.setPixmap(QPixmap())
            self.picture.setText("No picture")
            self.picture.setToolTip(error or "The picture could not be shown.")


class AquariumPanel(QWidget):
    """Personal Aquarium: what one fish earns per hour, the items it gives, and the best fish to put in."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.setObjectName("Transparent")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        pick = Card("Your aquarium fish")
        pick.body.addWidget(label(
            "Pick the fish in your Personal Aquarium. Earnings follow the official wiki's Personal Aquarium "
            "Calculator: heavier fish earn more (less and less above the base weight), mutations, Shiny and "
            "Sparkling raise it, each duplicate of the same fish earns 25% less, and fish food adds a bonus. "
            "Offline, the aquarium earns a quarter.", "Muted", wrap=True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        self.fish = searchable_combo(280)
        self.fish.setAccessibleName("Aquarium fish")
        for f in worth.all_fish():
            self.fish.addItem(f.name, f.name)
        self.kg = QDoubleSpinBox()
        self.kg.setRange(0.01, 1e9)
        self.kg.setDecimals(2)
        self.kg.setSuffix(" kg")
        self.kg.setMinimumWidth(160)
        self.kg.setAccessibleName("Aquarium fish weight")
        reset = QPushButton("Base weight")
        reset.setToolTip("Sets the weight back to this fish's base weight from the wiki.")
        self.mutation = searchable_combo(240)
        self.mutation.setAccessibleName("Aquarium fish mutation")
        self.mutation.addItem("None", "")
        for name, mult in worth.mutations("mutation"):
            if name not in aquarium.SKIPPED_MUTATIONS:
                self.mutation.addItem(f"{name}  ·  ×{mult:g}", name)
        self.dupes = QSpinBox()
        self.dupes.setRange(0, 50)
        self.dupes.setAccessibleName("Duplicates")
        self.dupes.setToolTip("How many more of the same fish are in your aquarium. Each one cuts this fish's "
                              "earnings by 25%.")
        self.hours = QSpinBox()
        self.hours.setRange(1, 12)
        self.hours.setSuffix(" h")
        self.hours.setAccessibleName("Hours")
        self.hours.setToolTip("How long it sits in the aquarium (the wiki calculator goes up to 12 hours).")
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
        grid.addWidget(label("Duplicates", "Muted"), 3, 0)
        row2 = QHBoxLayout()
        row2.addWidget(self.dupes)
        row2.addSpacing(16)
        row2.addWidget(label("Hours", "Muted"))
        row2.addWidget(self.hours)
        row2.addStretch(1)
        grid.addLayout(row2, 3, 1)
        grid.addWidget(label("Attributes", "Muted"), 4, 0)
        attrs = QHBoxLayout()
        self.attrs: dict[str, QCheckBox] = {}
        for name, tip in (("Shiny", "×1.5 (softened when combined with a mutation or Sparkling)"),
                          ("Sparkling", "×1.5 (softened when combined with a mutation or Shiny)"),
                          ("Alpha", "×2"), ("Glitched", "earns nothing")):
            box = QCheckBox(name)
            box.setToolTip(f"{name}: {tip}.")
            self.attrs[name] = box
            attrs.addWidget(box)
        attrs.addStretch(1)
        grid.addLayout(attrs, 4, 1)
        grid.addWidget(label("Fish food", "Muted"), 5, 0)
        foods = QHBoxLayout()
        self.foods: dict[str, QCheckBox] = {}
        for name, (money, xp) in aquarium.FOODS.items():
            box = QCheckBox(f"{name} (C$ ×{money:g})")
            box.setToolTip(f"{name}: C$ ×{money:g}, XP ×{xp:g}. The wiki calculator only counts the C$ part.")
            self.foods[name] = box
            foods.addWidget(box)
        foods.addStretch(1)
        grid.addLayout(foods, 5, 1)
        grid.setColumnStretch(1, 1)
        pick.body.addLayout(grid)
        lay.addWidget(pick)

        earn = Card("Earnings")
        self.online = plain("", "StatValue")
        self.detail = plain("", "Muted", wrap=True)
        earn.body.addWidget(self.online)
        earn.body.addWidget(self.detail)
        lay.addWidget(earn)

        items = Card("Items it gives")
        items.body.addWidget(label("The aquarium drops 12 items an hour. Rarer fish give more of each item.",
                                   "Muted", wrap=True))
        self.items = self._table(["Item", "Chance", "Average amount"])
        self.items.setMinimumHeight(300)
        items.body.addWidget(self.items)
        lay.addWidget(items)

        best = Card("Best fish for the aquarium")
        best.body.addWidget(label("Every fish ranked at the same mutation and weight (as a multiple of each "
                                  "fish's base weight), with no duplicates or food.", "Muted", wrap=True))
        controls = QHBoxLayout()
        self.best_mut = searchable_combo(200)
        self.best_mut.setAccessibleName("Mutation for ranking")
        for i in range(self.mutation.count()):
            self.best_mut.addItem(self.mutation.itemText(i), self.mutation.itemData(i))
        self.best_weight = QDoubleSpinBox()
        self.best_weight.setRange(0.1, 1000)
        self.best_weight.setDecimals(1)
        self.best_weight.setSingleStep(0.1)
        self.best_weight.setValue(1.0)
        self.best_weight.setPrefix("×")
        self.best_weight.setAccessibleName("Weight multiplier")
        self.best_count = QComboBox()
        for n in (10, 25, 50, 100):
            self.best_count.addItem(f"{n} fish", n)
        self.best_sort = QComboBox()
        self.best_sort.addItem("C$ per hour", "money")
        self.best_sort.addItem("XP per hour", "xp")
        for text, w in (("Mutation", self.best_mut), ("Weight", self.best_weight), ("Show", self.best_count),
                        ("Sort by", self.best_sort)):
            controls.addWidget(label(text, "Muted"))
            controls.addWidget(w)
            controls.addSpacing(8)
        controls.addStretch(1)
        best.body.addLayout(controls)
        skip = QHBoxLayout()
        skip.addWidget(label("Leave out", "Muted"))
        self.skip: dict[str, QCheckBox] = {}
        for rarity in sorted({f.rarity for f in worth.all_fish()}, key=str.casefold):
            box = QCheckBox(rarity)
            box.setToolTip(f"Leave {rarity} fish out of the ranking.")
            self.skip[rarity] = box
            box.toggled.connect(lambda _on: self.update_best())
            skip.addWidget(box)
        skip.addStretch(1)
        skip_holder = QWidget()
        skip_holder.setObjectName("Transparent")
        skip_holder.setLayout(skip)
        scroll = QScrollArea()
        scroll.setObjectName("PageScroll")
        scroll.setWidget(skip_holder)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setFixedHeight(48)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        best.body.addWidget(scroll)
        self.best = self._table(["#", "Fish", "Rarity", "Weight", "C$ per hour", "XP per hour"])
        self.best.setMinimumHeight(340)
        best.body.addWidget(self.best)
        lay.addWidget(best)
        credit = label(f'Rules and items: <a href="{WIKI}Tools:Personal_Aquarium_Calculator">official Fisch Wiki '
                       f'Personal Aquarium Calculator</a>.', "Faint")
        credit.setOpenExternalLinks(True)
        lay.addWidget(credit)
        lay.addStretch(1)

        self.fish.activated.connect(lambda _i: self.fish_changed())
        self.fish.lineEdit().editingFinished.connect(self._typed)
        self.mutation.activated.connect(lambda _i: self.update_value())
        reset.clicked.connect(self.fish_changed)
        self.kg.valueChanged.connect(lambda _v: self.update_value())
        self.dupes.valueChanged.connect(lambda _v: self.update_value())
        self.hours.valueChanged.connect(lambda _v: self.update_value())
        for box in [*self.attrs.values(), *self.foods.values()]:
            box.toggled.connect(lambda _on: self.update_value())
        self.best_mut.activated.connect(lambda _i: self.update_best())
        self.best_weight.valueChanged.connect(lambda _v: self.update_best())
        self.best_count.currentIndexChanged.connect(lambda _i: self.update_best())
        self.best_sort.currentIndexChanged.connect(lambda _i: self.update_best())
        self.fish_changed()
        self.update_best()

    @staticmethod
    def _table(columns: list[str]) -> QTableWidget:
        t = QTableWidget(0, len(columns))
        t.setHorizontalHeaderLabels(columns)
        t.verticalHeader().hide()
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setShowGrid(False)
        t.setAlternatingRowColors(True)
        head = t.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.ResizeToContents)
        head.setSectionResizeMode(1 if len(columns) > 3 else 0, QHeaderView.Stretch)
        return t

    @staticmethod
    def _fill(table: QTableWidget, rows: list[list[str]], right_from: int) -> None:
        table.setRowCount(len(rows))
        for i, cells in enumerate(rows):
            for j, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if j >= right_from:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                table.setItem(i, j, item)

    def _typed(self) -> None:
        hit = worth.search(self.fish.currentText(), 1)
        if hit:
            select_data(self.fish, hit[0].name)
        self.fish_changed()

    def current_fish(self) -> worth.Fish | None:
        return worth.find_fish(self.fish.currentData() or "")

    def fish_changed(self) -> None:
        f = self.current_fish()
        if f:
            self.kg.blockSignals(True)
            self.kg.setValue(f.base_kg)
            self.kg.blockSignals(False)
        self.update_value()

    def update_value(self) -> None:
        f = self.current_fish()
        if not f:
            self.online.setText("Pick a fish")
            self.detail.setText("")
            return
        a = {n: b.isChecked() for n, b in self.attrs.items()}
        foods = [n for n, b in self.foods.items() if b.isChecked()]
        per_hour = aquarium.earnings(f, self.kg.value(), self.mutation.currentData() or "", self.dupes.value(),
                                     foods, a["Shiny"], a["Sparkling"], a["Glitched"], a["Alpha"])
        xp = aquarium.xp_per_hour(f)
        h = self.hours.value()
        off = aquarium.OFFLINE_SHARE
        self.online.setText(f"{worth.money(per_hour * h)} and {xp * h:,.0f} XP in {h} h")
        self.detail.setText(
            f"Online: {worth.money(per_hour)} and {xp:,.1f} XP per hour.\n"
            f"Offline: {worth.money(per_hour * off)} and {xp * off:,.1f} XP per hour "
            f"({worth.money(per_hour * off * h)} and {xp * off * h:,.0f} XP in {h} h).\n"
            f"{f.name} is {f.rarity}: {aquarium.AMOUNT_BY_RARITY.get(f.rarity.casefold(), 0)} of each item it drops.")
        rows = sorted(aquarium.rewards(f.rarity), key=lambda r: -r.chance)
        self._fill(self.items, [[r.item, fmt_percent(r.chance), f"{r.per_hour * h:,.2f}"] for r in rows], 1)

    def update_best(self) -> None:
        skip = {r.casefold() for r, b in self.skip.items() if b.isChecked()}
        rows = aquarium.best_fish(self.best_mut.currentData() or "", self.best_weight.value(),
                                  self.best_sort.currentData(), skip, self.best_count.currentData())
        self._fill(self.best, [[str(i + 1), f.name, f.rarity, f"{kg:,.2f} kg", worth.money(money), f"{xp:,.1f}"]
                               for i, (f, kg, money, xp) in enumerate(rows)], 3)


class LevelPanel(QWidget):
    """XP needed to go from one level to another (the wiki's Required XP calculator)."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.setObjectName("Transparent")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        card = Card("XP to level up")
        card.body.addWidget(label(
            "How much XP it takes to get from one level to another, by the official wiki's Required XP "
            "calculator: each level takes 190 × your level, doubled from level 1000 and doubled again from "
            "level 1500 (up to level 2000).", "Muted", wrap=True))
        row = QHBoxLayout()
        self.start = QSpinBox()
        self.start.setRange(1, levels.MAX_LEVEL)
        self.start.setValue(1)
        self.start.setAccessibleName("From level")
        self.end = QSpinBox()
        self.end.setRange(1, levels.MAX_LEVEL)
        self.end.setValue(2)
        self.end.setAccessibleName("To level")
        row.addWidget(label("From level", "Muted"))
        row.addWidget(self.start)
        row.addSpacing(12)
        row.addWidget(label("to level", "Muted"))
        row.addWidget(self.end)
        row.addStretch(1)
        card.body.addLayout(row)
        self.result = plain("", "StatValue")
        card.body.addWidget(self.result)
        self.detail = plain("", "Muted", wrap=True)
        card.body.addWidget(self.detail)
        lay.addWidget(card)
        credit = label(f'Formula: <a href="{WIKI}Tools:Required_XP">official Fisch Wiki Required XP</a>.', "Faint")
        credit.setOpenExternalLinks(True)
        lay.addWidget(credit)
        lay.addStretch(1)
        self.start.valueChanged.connect(lambda _v: self.update_value())
        self.end.valueChanged.connect(lambda _v: self.update_value())
        self.update_value()

    def update_value(self) -> None:
        a, b = self.start.value(), self.end.value()
        if b <= a:
            self.result.setText("0 XP")
            self.detail.setText("Pick a higher level to reach.")
            return
        total = levels.xp_between(a, b)
        self.result.setText(f"{total:,} XP")
        self.detail.setText(f"Level {a} to {a + 1} alone takes {levels.xp_for_level(a):,} XP; "
                            f"the last step, {b - 1} to {b}, takes {levels.xp_for_level(b - 1):,} XP.")


class CalculatorsPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Calculators", "What a fish is worth, how likely a fish is to bite, what it earns in "
                         "your aquarium, and the XP to your next level, using the official Fisch Wiki's numbers.",
                         parent=parent)
        switch = QHBoxLayout()
        switch.setSpacing(8)
        self.tabs = QButtonGroup(self)
        self.stack = QStackedWidget()
        self.stack.setObjectName("Transparent")
        for i, (text, panel) in enumerate([("Fish value", ValuePanel(ctx)), ("Catch chance", ChancePanel(ctx)),
                                              ("Aquarium", AquariumPanel(ctx)), ("XP to level", LevelPanel(ctx))]):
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
        self.aquarium_panel = self.stack.widget(2)
        self.level_panel = self.stack.widget(3)
        # Each tab only takes the height it needs.
        self.stack.currentChanged.connect(self._fit)
        self._fit(0)

    def _fit(self, index: int) -> None:
        for i in range(self.stack.count()):
            w = self.stack.widget(i)
            w.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred if i == index else QSizePolicy.Ignored)
        self.stack.adjustSize()

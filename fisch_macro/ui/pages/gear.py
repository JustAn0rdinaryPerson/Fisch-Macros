"""Gear guide section: the Enchant finder and the Accessories list.

Enchant finder: pick a rod and what it is for, and see the enchant setups that suit it best, worked out from
the stats in rods.json and enchants.json (core/gear.py). Accessories: every accessory in Fisch and what it
does, from accessories.json.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QLineEdit, QPushButton, QSlider, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from fisch_macro.core import gear, passives, rods
from fisch_macro.ui.pages.base import Page
from fisch_macro.ui.pages.calculators import plain, searchable_combo, select_data, wiki_url
from fisch_macro.ui.widgets import Card, GlowProgress, label, safe_wiki_link

SLIDER_STEPS = 20      # each fine-tune slider goes 0..2.0 in steps of 0.1
SHOWN = 8              # setups listed


def _stat(value: float, pct: bool = True) -> str:
    return rods._fmt(value) + ("%" if pct else "")


def catch_words(o: gear.Outcome) -> str:
    """'×1.87 fish weight, 100% mutated (×6.2 sell value)...' for one setup, the rod's passive included."""
    words = [f"×{o.weight:.3g} fish weight", f"{o.mutated:.0f}% mutated"]
    if abs(o.mut_value - 1) >= 0.05:
        words[-1] += f" (×{o.mut_value:.3g} sell value)"
    if o.fish > 1:
        words.append(f"{o.fish:.3g} fish per catch")
    if o.xp > 1:
        words.append(f"×{o.xp:.3g} XP")
    return ", ".join(words)


class SetupRow(QFrame):
    """One ranked setup: its name, a score bar, why it is good, its downsides and its stats."""

    def __init__(self, pal, on_use, parent=None):
        super().__init__(parent)
        self.setObjectName("SettingRow")
        self.on_use = on_use
        self.setup: gear.Setup | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 8)
        lay.setSpacing(4)
        top = QHBoxLayout()
        self.title = plain("", "CardTitle", wrap=True)
        top.addWidget(self.title, 1)
        self.use = QPushButton("Use on my rod")
        self.use.setObjectName("Outline")
        self.use.setCursor(Qt.PointingHandCursor)
        self.use.setToolTip("Sets this rod and these enchants in Fishing setup > Rod for the profile you have "
                            "open, so the macro tunes itself to them.")
        self.use.clicked.connect(lambda: self.setup is not None and self.on_use(self.setup))
        top.addWidget(self.use, 0, Qt.AlignTop)
        lay.addLayout(top)
        self.bar = GlowProgress(pal)
        lay.addWidget(self.bar)
        self.why = plain("", "Muted", wrap=True)
        self.bad = plain("", "Muted", wrap=True)
        self.stats = plain("", "Faint", wrap=True)
        self.where = plain("", "Faint", wrap=True)
        for w in (self.why, self.bad, self.stats, self.where):
            lay.addWidget(w)

    def show_setup(self, rank: int, s: gear.Setup, best: float) -> None:
        self.setup = s
        tags = []
        if s.keeperbound:
            tags.append("Sovereign")
        elif s.combined.enchants and s.combined.enchants[0].fills_both:
            tags.append("fills both enchant slots")
        if s.limited:
            tags.append("limited event")
        self.title.setText(f"#{rank}  {s.title}" + (f"   ({', '.join(tags)})" if tags else ""))
        self.bar.set_fraction(s.score / best if best > 0 else 0)
        good, bad = gear.reasons(s)
        self.why.setText("Good for this: " + (", ".join(good) if good else "nothing much"))
        self.bad.setText("Downsides: " + ", ".join(bad))
        self.bad.setVisible(bool(bad))
        c = s.combined
        self.stats.setText(
            f"Rod with these enchants: lure speed {_stat(c.lure_speed)}, luck {_stat(c.luck)}, "
            f"control {c.control:+g} (reel bar {round(c.bar * 100)}% of the track), resilience "
            f"{_stat(c.resilience)}, progress speed {_stat(c.progress_speed)}.\n"
            f"Average catch with the rod's passive too: {catch_words(s.outcome)}.")
        where = []
        for name in s.names:
            got = gear.how_to_get(name)
            if got:
                where.append(f"{name}: {got}")
        self.where.setText("Where to get them: " + "; ".join(where) if where else "")
        self.where.setVisible(bool(where))
        self.use.setVisible(bool(s.names))


class EnchantFinderPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Enchant finder", "Pick a rod and what you want it for. The finder tries every enchant "
                         "you can put on it (a main and a secondary enchant, one that fills both slots, or a Sovereign "
                         "enchant with its affixes) "
                         "and ranks them by the rod's and enchants' real stat numbers.", parent=parent)
        self._busy = False

        pick = Card("Your rod")
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        self.rod = searchable_combo(280)
        self.rod.setAccessibleName("Rod")
        for r in sorted(rods.rods(), key=lambda r: r.name.casefold()):
            self.rod.addItem(r.name, r.name)
        mine = QPushButton("My rod")
        mine.setToolTip("Picks the rod (and infusion) set in Fishing setup > Rod.")
        mine.clicked.connect(self.use_my_rod)
        self.infusion = QSpinBox()
        self.infusion.setRange(rods.INFUSION_MIN, rods.INFUSION_MAX)
        self.infusion.setSuffix(" %")
        self.infusion.setAccessibleName("Mella infusion")
        self.infusion.setToolTip("Mella's infusion on this rod, if it has one. It changes the rod's own stats only.")
        row = QHBoxLayout()
        row.addWidget(self.rod, 1)
        row.addWidget(mine)
        grid.addWidget(label("Rod", "Muted"), 0, 0)
        grid.addLayout(row, 0, 1)
        inf = QHBoxLayout()
        inf.addWidget(self.infusion)
        inf.addStretch(1)
        grid.addWidget(label("Mella infusion", "Muted"), 1, 0)
        grid.addLayout(inf, 1, 1)
        self.passive = QComboBox()
        self.passive.setAccessibleName("Rod passive")
        self.passive.setToolTip("When the rod's passive is on. On average counts each part for the share of the time it "
                                "is on; the others rank enchants for that moment or mode.")
        self.passive_label = label("Rod passive", "Muted")
        pas = QHBoxLayout()
        pas.addWidget(self.passive)
        pas.addStretch(1)
        grid.addWidget(self.passive_label, 2, 0)
        grid.addLayout(pas, 2, 1)
        self._passive_for = ""
        grid.setColumnStretch(1, 1)
        pick.body.addLayout(grid)
        self.rod_info = label("", "Faint", wrap=True)
        self.rod_info.setOpenExternalLinks(True)
        pick.body.addWidget(self.rod_info)
        self.passive_info = plain("", "Muted", wrap=True)
        pick.body.addWidget(self.passive_info)
        self.content.addWidget(pick)

        goals = Card("What is the rod for?")
        self.goal_group = QButtonGroup(self)
        self.goal_group.setExclusive(True)
        gl = QGridLayout()
        gl.setHorizontalSpacing(8)
        gl.setVerticalSpacing(8)
        choices = [(g.key, g.name) for g in gear.GOALS] + [(gear.CUSTOM, "My own mix")]
        self.goal_keys = [k for k, _n in choices]
        for i, (key, name) in enumerate(choices):
            b = QPushButton(name)
            b.setObjectName("Segment")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.goal_group.addButton(b, i)
            gl.addWidget(b, i // 2, i % 2)
        goals.body.addLayout(gl)
        self.goal_blurb = label("", "Muted", wrap=True)
        goals.body.addWidget(self.goal_blurb)
        opts = QHBoxLayout()
        self.limited = QCheckBox("Include limited-time event enchants")
        self.limited.setToolTip("Event relics (Fischmas, FischFright...) can only be had while their event is on.")
        self.sovereign = QCheckBox("Include Sovereign setups")
        self.sovereign.setChecked(True)
        self.sovereign.setToolTip("Sovereign enchants take both enchant slots (the rod becomes Keeperbound) and let "
                                  "you add up to three affixes. They are late-game.")
        opts.addWidget(self.limited)
        opts.addWidget(self.sovereign)
        opts.addStretch(1)
        goals.body.addLayout(opts)
        self.tune_button = QPushButton("Fine-tune what matters ▾")
        self.tune_button.setObjectName("Link")
        self.tune_button.setCursor(Qt.PointingHandCursor)
        self.tune_button.clicked.connect(self.toggle_tune)
        goals.body.addWidget(self.tune_button, 0, Qt.AlignLeft)
        self.tune = QWidget()
        self.tune.setObjectName("Transparent")
        tl = QGridLayout(self.tune)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setHorizontalSpacing(12)
        self.sliders: dict[str, QSlider] = {}
        for i, key in enumerate(gear.FEATURES):
            name = label(gear.FEATURE_NAMES[key], "Muted")
            name.setToolTip(gear.FEATURE_TIPS[key])
            s = QSlider(Qt.Horizontal)
            s.setRange(0, SLIDER_STEPS)
            s.setAccessibleName(gear.FEATURE_NAMES[key])
            s.setToolTip(gear.FEATURE_TIPS[key])
            s.valueChanged.connect(self._slid)
            self.sliders[key] = s
            tl.addWidget(name, i // 2, (i % 2) * 2)
            tl.addWidget(s, i // 2, (i % 2) * 2 + 1)
        tl.setColumnStretch(1, 1)
        tl.setColumnStretch(3, 1)
        self.tune.hide()
        goals.body.addWidget(self.tune)
        self.content.addWidget(goals)

        res = Card("Best enchants for it")
        self.current = plain("", "Muted", wrap=True)
        res.body.addWidget(self.current)
        self.rows: list[SetupRow] = []
        for _ in range(SHOWN):
            r = SetupRow(self.pal, self.use_setup)
            self.rows.append(r)
            res.body.addWidget(r)
        self.saved = plain("", "StatSub", wrap=True)
        res.body.addWidget(self.saved)
        self.content.addWidget(res)

        acc = Card("Accessories that help")
        self.acc_text = plain("", "Muted", wrap=True)
        acc.body.addWidget(self.acc_text)
        self.content.addWidget(acc)

        src = rods.sources()
        self.content.addWidget(label(
            "How the ranking works: each setup's gains over the bare rod (faster catches, luck, fish weight, mutation "
            "value, control and so on) are scored by how much your goal cares about each. Lure speed stops counting "
            "at the game's 99% cap. Chance-based effects count at about their average. The rod's own passive "
            "counts too, for the bare rod and every setup, so an enchant only gets credit for what it adds (a fish has "
            "one mutation, for example). How often a passive is on is an estimate. Stats from the official Fisch Wiki "
            f"(rods {src['rods_retrieved']}, enchants {src['enchants_retrieved']}); the ranking itself is worked out "
            "here, not copied from anyone's recommendations.", "Faint", wrap=True))
        self.content.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self.recalc)
        self.rod.activated.connect(lambda _i: self.schedule())
        self.rod.lineEdit().editingFinished.connect(self._typed)
        self.infusion.valueChanged.connect(lambda _v: self.schedule())
        self.passive.activated.connect(lambda _i: self.schedule())
        self.limited.toggled.connect(lambda _v: self.schedule())
        self.sovereign.toggled.connect(lambda _v: self.schedule())
        self.goal_group.idClicked.connect(self._goal_picked)
        self.use_my_rod()
        self.goal_group.button(0).setChecked(True)
        self._goal_picked(0)
        self._timer.stop()
        self.recalc()       # the page is made as it is opened, so fill it in now instead of a moment later

    # -------------------------------------------------------------- inputs
    def _typed(self) -> None:
        text = self.rod.currentText().strip().casefold()
        for i in range(self.rod.count()):
            if text and text in self.rod.itemText(i).casefold():
                self.rod.setCurrentIndex(i)
                break
        self.schedule()

    def use_my_rod(self) -> None:
        select_data(self.rod, self.ctx.get("rod.name") or "Flimsy Rod")
        self.infusion.blockSignals(True)
        self.infusion.setValue(int(self.ctx.get("rod.infusion") or 0))
        self.infusion.blockSignals(False)
        self.schedule()

    def goal_key(self) -> str:
        return self.goal_keys[max(0, self.goal_group.checkedId())]

    def _goal_picked(self, index: int) -> None:
        key = self.goal_keys[index]
        if key == gear.CUSTOM:
            self.goal_blurb.setText("Set how much each thing matters with the sliders below.")
            self.tune.show()
            self.tune_button.setText("Fine-tune what matters ▴")
        else:
            g = gear.goal(key)
            self.goal_blurb.setText(g.blurb)
            self._busy = True
            for k, s in self.sliders.items():
                s.setValue(round(g.weights.get(k, 0.0) * 10))
            self._busy = False
        self.schedule()

    def _slid(self, _v) -> None:
        if self._busy:
            return
        custom = self.goal_keys.index(gear.CUSTOM)
        if self.goal_group.checkedId() != custom:
            self.goal_group.button(custom).setChecked(True)
            self.goal_blurb.setText("Your own mix: set how much each thing matters with the sliders.")
        self.schedule()

    def toggle_tune(self) -> None:
        self.tune.setVisible(not self.tune.isVisible())
        self.tune_button.setText("Fine-tune what matters " + ("▴" if self.tune.isVisible() else "▾"))

    def weights(self) -> dict[str, float]:
        return {k: s.value() / 10 for k, s in self.sliders.items()}

    def schedule(self) -> None:
        self._timer.start()

    def _show_passive(self, rod: rods.Rod) -> None:
        """The rod's passive in words, and its states to pick from (only refilled when the rod changes)."""
        if self._passive_for == rod.name:
            return
        self._passive_for = rod.name
        self.passive.clear()
        choices = passives.choices(rod.name)
        for text, state in choices:
            self.passive.addItem(text, state)
        self.passive.setVisible(bool(choices))
        self.passive_label.setVisible(bool(choices))
        self.passive_info.setText("Its passive\n" + "\n".join(passives.describe(rod.name, rod.progress_speed)))

    def passive_state(self) -> str:
        return self.passive.currentData() or ""

    # -------------------------------------------------------------- results
    def recalc(self) -> None:
        name = self.rod.currentData() or "Flimsy Rod"
        rod = rods.find_rod(name)
        self._show_passive(rod)
        w = self.weights()
        info = (f"{rod.name}: lure speed {_stat(rod.lure_speed)}, luck {_stat(rod.luck)}, control "
                f"{rod.control:+g}, resilience {_stat(rod.resilience)}, progress speed {_stat(rod.progress_speed)}. ")
        self.rod_info.setText(info.replace("&", "&amp;").replace("<", "&lt;")
                              + safe_wiki_link(wiki_url(rod.name), "Wiki page"))
        if not any(w.values()):
            for r in self.rows:
                r.hide()
            self.current.setText("Move at least one slider above zero to rank enchants.")
            self.acc_text.setText("")
            return
        found = gear.rank(name, w, self.infusion.value(), self.limited.isChecked(), self.sovereign.isChecked(),
                          top=SHOWN, state=self.passive_state())
        best = found[0].score if found else 0
        for i, r in enumerate(self.rows):
            if i < len(found):
                r.show_setup(i + 1, found[i], best)
                r.show()
            else:
                r.hide()
        self.current.setText(self._current_line(name, w, best))
        self.saved.setText("")
        picks = gear.best_accessories(w, available_only=True)
        if picks:
            lines = []
            for a, _s, g in picks:
                good = [gear.describe_gain(k, v) for k, v in g.items() if k in gear.FEATURES and v]
                lines.append(f"{a.name} ({a.type}): {', '.join(good) or '; '.join(a.effect)}. Get it: {a.obtain}.")
            self.acc_text.setText("\n".join(lines) + "\nSee Gear guide > Accessories for all of them.")
        else:
            self.acc_text.setText("No accessory helps much with this. See Gear guide > Accessories for all of them.")

    def _current_line(self, name: str, w: dict, best: float) -> str:
        if (self.ctx.get("rod.name") or "") != name:
            return "Best first. The bar shows how close each setup gets to the top one."
        names = rods.enchant_names({k: self.ctx.get(f"rod.{k}") for k in
                                    ("name", "enchant", "secondary_enchant", "affix_twisted", "affix_quest",
                                     "affix_limited")})
        if not names:
            return "Your rod has no enchants set in Fishing setup > Rod. Best first:"
        mine = gear.evaluate(name, names, w, self.infusion.value(), self.passive_state())
        share = round(100 * mine.score / best) if best > 0 else 0
        if share <= 0:
            capped = " (its lure speed is already past the 99% cap)" if rods.find_rod(name).lure_speed >= rods.MAX_LURE else ""
            return f"Your rod now ({mine.title}) gains nothing for this goal{capped}. Best first:"
        return f"Your rod now ({mine.title}) scores {share}% of the best setup for this. Best first:"

    def use_setup(self, s: gear.Setup) -> None:
        name = self.rod.currentData() or "Flimsy Rod"
        sov = bool(s.names) and s.keeperbound
        values = {"rod.name": name, "rod.enchant": s.names[0] if s.names else "",
                  "rod.secondary_enchant": "" if sov else (s.names[1] if len(s.names) > 1 else ""),
                  "rod.infusion": self.infusion.value()}
        for p in rods.PILLARS:
            values[f"rod.affix_{p}"] = ""
        if sov:
            for n in s.names[1:]:
                e = rods.find_enchant(n)
                if e is not None and e.pillar:
                    values[f"rod.affix_{e.pillar}"] = n
        for path, value in values.items():
            if self.ctx.get(path) != value:
                self.ctx.set(path, value)
        self.saved.setText(f"Set {name} with {s.title} in Fishing setup > Rod.")
        self.current.setText(self._current_line(name, self.weights(), self.rows[0].setup.score
                                                if self.rows[0].setup else 0))


class AccessoriesPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Accessories", "Every accessory in Fisch and what it does. Accessories work while "
                         "equipped (from the Accessory tab of the Equipment Bag), without being held.", parent=parent)
        card = Card()
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search name, effect or where to get it")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Search accessories")
        self.kind = QComboBox()
        self.kind.setAccessibleName("Type")
        self.kind.addItem("All types", "")
        for t in gear.accessory_types():
            self.kind.addItem(t, t)
        row.addWidget(self.search, 1)
        row.addWidget(self.kind)
        card.body.addLayout(row)
        opts = QHBoxLayout()
        self.available = QCheckBox("Only ones you can get now")
        self.available.setToolTip("Hides event items whose event is over.")
        self.fishing = QCheckBox("Only ones that help fishing")
        self.fishing.setToolTip("Luck, progress speed, mutations, freezes, slashes, bait and the like.")
        opts.addWidget(self.available)
        opts.addWidget(self.fishing)
        opts.addStretch(1)
        self.count = label("", "Faint")
        opts.addWidget(self.count)
        card.body.addLayout(opts)

        cols = ["Name", "Type", "What it does", "How to get it", "Rarity"]
        self.table = QTableWidget(0, len(cols))
        self.table.setHorizontalHeaderLabels(cols)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(True)
        self.table.setSortingEnabled(True)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.Interactive)
        head.setSectionResizeMode(2, QHeaderView.Stretch)
        head.setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 190)
        self.table.setColumnWidth(1, 110)
        self.table.setColumnWidth(4, 90)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)   # the page scrolls instead
        self.table.sortByColumn(0, Qt.AscendingOrder)
        self._refit = QTimer(self)
        self._refit.setSingleShot(True)
        self._refit.setInterval(30)
        self._refit.timeout.connect(self.fit_rows)
        head.sectionResized.connect(lambda *_a: self._refit.start())
        card.body.addWidget(self.table)
        self.detail = label("", "Muted", wrap=True)
        self.detail.setOpenExternalLinks(True)
        card.body.addWidget(self.detail)
        self.content.addWidget(card)
        source, when = gear.accessories_source()
        self.content.addWidget(label(f"From the {source.split(', ')[0]} ({when}). Event accessories can only be "
                                     "had while their event is on.", "Faint", wrap=True))
        self.content.addStretch(1)

        self.search.textChanged.connect(lambda _t: self.fill())
        self.kind.currentIndexChanged.connect(lambda _i: self.fill())
        self.available.toggled.connect(lambda _v: self.fill())
        self.fishing.toggled.connect(lambda _v: self.fill())
        self.table.itemSelectionChanged.connect(self.show_detail)
        self.fill()

    def matching(self) -> list[gear.Accessory]:
        words = self.search.text().casefold().split()
        kind = self.kind.currentData() or ""
        out = []
        for a in gear.accessories():
            if kind and a.type != kind:
                continue
            if self.available.isChecked() and not a.available:
                continue
            if self.fishing.isChecked() and not a.helps_fishing:
                continue
            hay = " ".join((a.name, a.type, a.obtain, a.event, a.rarity) + a.effect).casefold()
            if all(w in hay for w in words):
                out.append(a)
        return out

    def fill(self) -> None:
        items = self.matching()
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(items))
        for i, a in enumerate(items):
            when = a.obtain if a.available or not a.event else f"{a.obtain} (event over)"
            rarity = a.rarity if a.available else f"{a.rarity} (gone)"
            for j, text in enumerate((a.name, a.type, a.effect_text, when, rarity)):
                cell = QTableWidgetItem(text)
                cell.setData(Qt.UserRole, a.name)
                self.table.setItem(i, j, cell)
        self.table.setSortingEnabled(True)
        self.fit_rows()
        total = len(gear.accessories())
        self.count.setText(f"{len(items)} of {total}")
        self.show_detail()

    def fit_rows(self) -> None:
        """Each row as tall as its text, and the table as tall as all its rows (no scrolling inside)."""
        self.table.resizeRowsToContents()
        height = self.table.horizontalHeader().height() + 2 * self.table.frameWidth()
        height += sum(self.table.rowHeight(i) for i in range(self.table.rowCount()))
        self.table.setFixedHeight(max(height, 120))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._refit.start()

    def show_detail(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            self.detail.setText("Pick an accessory to see its wiki page.")
            return
        name = self.table.item(rows[0].row(), 0).data(Qt.UserRole)
        a = next((x for x in gear.accessories() if x.name == name), None)
        if a is None:
            return
        self.detail.setText(safe_wiki_link(wiki_url(a.name), f"{a.name} on the Fisch Wiki"))

"""Progress section: Bestiary, Rods (the Rod Journal) and Mastery.

Each tab shows how far the player is toward 100% and what is still left, lets them tick things off by
hand, and (Bestiary and Rods) can fill itself in by reading the game's Bestiary (core/bookscan.py).
What is ticked is kept only on this PC (core/progress.py).
"""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFrame, QHBoxLayout, QHeaderView, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from fisch_macro.core import chance, fishpics, passives, rods
from fisch_macro.core import guide as G
from fisch_macro.core import progress as P
from fisch_macro.ui.pages.base import Page, SettingsBlock
from fisch_macro.ui.pages.calculators import _PictureRelay, plain
from fisch_macro.ui.widgets import Card, GlowProgress, connect_alive, label

PICTURE = 96
SHOW = [("left", "Still to get"), ("all", "Everything"), ("done", "Already have")]
TREE_HEIGHT = 470

BESTIARY_STEPS = (
    "How the scan works: stand somewhere safe in Fisch, press Scan, then click back into Roblox within 10 "
    "seconds. The macro opens your Bestiary (H, or the key set below), picks Fish, [Base Fish] and the All page, "
    "and scrolls through it reading every name: a fish you've caught shows its name, one you haven't shows "
    "\"???\". It only opens the book, clicks tabs and scrolls. Stop here or the emergency stop (F8) end it at once.")
RODS_STEPS = (
    "How the scan works: press Scan, then click back into Roblox within 10 seconds. The macro opens the "
    "Bestiary, clicks its Rods tab (the Rod Journal), [Base Rods] and All, and scrolls through reading every rod "
    "name: rods you own show their name, the rest show \"???\". Stop or F8 end it at once.")


def _when(iso: str) -> str:
    try:
        t = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    return t.strftime("%b %d, %H:%M").replace(" 0", " ")


class Summary(QWidget):
    """A line of text over a glowing bar: "412 of 993 fish caught (41%)"."""

    def __init__(self, pal, parent=None):
        super().__init__(parent)
        self.setObjectName("Transparent")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.text = label("", "CardTitle", wrap=True)
        self.bar = GlowProgress(pal)
        self.sub = label("", "Faint", wrap=True)
        lay.addWidget(self.text)
        lay.addWidget(self.bar)
        lay.addWidget(self.sub)

    def show_count(self, have: int, total: int, what: str, sub: str = "") -> None:
        pct = P.percent(have, total)
        self.text.setText(f"{have:,} of {total:,} {what} ({pct:.0f}%)")
        self.bar.set_fraction(have / total if total else 1.0)
        self.sub.setText(sub)
        self.sub.setVisible(bool(sub))


class ScanBox(QWidget):
    """The Scan / Stop button, how it's going, and when the last scan ran."""

    def __init__(self, ctx, kind: str, steps: str, parent=None):
        super().__init__(parent)
        self.setObjectName("Transparent")
        self.ctx, self.kind = ctx, kind
        self.runner = ctx.bookscan
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(6)
        row = QHBoxLayout()
        self.button = QPushButton("Scan my game")
        self.button.setObjectName("Primary")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.setToolTip("Opens the Bestiary in Fisch and ticks off what you already have.")
        self.reset = QPushButton("Clear ticks")
        self.reset.setObjectName("Outline")
        self.reset.setCursor(Qt.PointingHandCursor)
        self.reset.setToolTip("Un-ticks everything on this tab (only here in the app, never in the game).")
        row.addWidget(self.button)
        row.addWidget(self.reset)
        row.addStretch(1)
        self.last = label("", "Faint")
        row.addWidget(self.last)
        lay.addLayout(row)
        self.status = label("", "Muted", wrap=True)
        self.status.hide()
        lay.addWidget(self.status)
        self.steps = label(steps, "Faint", wrap=True)
        lay.addWidget(self.steps)

        self.button.clicked.connect(self.toggle)
        self.reset.clicked.connect(self.clear)
        connect_alive(self.runner.running_changed, self.button, self._running)
        connect_alive(self.runner.progress, self.status, self._progress)
        connect_alive(self.runner.finished, self.status, self._finished)
        self._running(self.runner.running)
        self.refresh()

    def refresh(self) -> None:
        when = self.ctx.progress_book.scanned.get(self.kind)
        self.last.setText(f"Last scan {_when(when)}" if when else "Not scanned yet")

    def _mine(self) -> bool:
        return self.runner.kind == self.kind

    def toggle(self) -> None:
        if self.runner.running:
            self.runner.stop()
            self._say("Stopping…")
            return
        problem = self.runner.start(self.kind)
        self._say(problem or "Click into Roblox now. Reading your Bestiary…")

    def clear(self) -> None:
        names = {"bestiary": "every caught fish", "rods": "every owned rod", "mastery": "every mastery quest"}
        ok = QMessageBox.question(self, "Clear ticks", f"Un-tick {names[self.kind]} here in the app? "
                                  "Nothing changes in the game.") == QMessageBox.Yes
        if ok:
            self.ctx.progress_book.reset(self.kind)

    def _say(self, text: str) -> None:
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def _running(self, on: bool) -> None:
        mine = on and self._mine()
        self.button.setText("Stop" if mine else "Scan my game")
        self.button.setEnabled(mine or not on)
        self.reset.setEnabled(not on)

    def _progress(self, info: dict) -> None:
        if self._mine():
            self._say(f"Reading the All page: {info['found']} found so far.")

    def _finished(self, reason: str, results) -> None:
        if not self._mine():
            return
        n = len(results.get("seen", {})) if isinstance(results, dict) else 0
        self._say(f"Scan stopped: {reason}." + (f" Read {n} entries." if n else ""))
        self.refresh()


def _filter_row(search_hint: str, extra_box: str, extra_tip: str):
    row = QHBoxLayout()
    search = QLineEdit()
    search.setPlaceholderText(search_hint)
    search.setClearButtonEnabled(True)
    search.setAccessibleName("Search")
    show = QComboBox()
    show.setAccessibleName("Show")
    for key, text in SHOW:
        show.addItem(text, key)
    extra = QCheckBox(extra_box)
    extra.setToolTip(extra_tip)
    row.addWidget(search, 1)
    row.addWidget(show)
    row.addWidget(extra)
    return row, search, show, extra


def _tree(cols: list[str]) -> QTreeWidget:
    tree = QTreeWidget()
    tree.setColumnCount(len(cols))
    tree.setHeaderLabels(cols)
    tree.setRootIsDecorated(True)
    tree.setUniformRowHeights(True)
    tree.setSelectionMode(QAbstractItemView.NoSelection)
    tree.setMinimumHeight(TREE_HEIGHT)
    head = tree.header()
    head.setStretchLastSection(False)
    head.setSectionResizeMode(0, QHeaderView.Stretch)
    for i in range(1, len(cols)):
        head.setSectionResizeMode(i, QHeaderView.ResizeToContents)
    return tree


class _CheckTree(Page):
    """Shared by the Bestiary and Rods tabs: summary + scan, filters, and a tree of pages with ticks."""

    kind = ""
    what = ""

    def __init__(self, ctx, title: str, intro: str, steps: str, cols: list[str], search_hint: str,
                 extra_box: str, extra_tip: str, parent=None):
        super().__init__(ctx, title, intro, parent=parent)
        self.book: P.ProgressBook = ctx.progress_book
        card = Card()
        self.summary = Summary(self.pal)
        card.body.addWidget(self.summary)
        self.scan = ScanBox(ctx, self.kind, steps)
        card.body.addWidget(self.scan)
        self.content.addWidget(card)

        start = Card("Where to start")
        self.start_text = label("", "Muted", wrap=True)
        start.body.addWidget(self.start_text)
        self.content.addWidget(start)

        lst = Card()
        self.list_card = lst
        row, self.search, self.show, self.extra = _filter_row(search_hint, extra_box, extra_tip)
        lst.body.addLayout(row)
        self.tree = _tree(cols)
        lst.body.addWidget(self.tree)
        # Click an entry to see its picture and how to get it (picture from the wiki's picture server,
        # see core/fishpics.py).
        preview = QHBoxLayout()
        self.picture = label("", "Faint")
        self.picture.setFixedSize(PICTURE, PICTURE)
        self.picture.setAlignment(Qt.AlignCenter)
        self.picture.hide()
        self.picture_text = label(f"Click a {self.what} to see its picture and how to get it.", "Muted", wrap=True)
        self.picture_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        preview.addWidget(self.picture, 0, Qt.AlignTop)
        preview.addWidget(self.picture_text, 1)
        lst.body.addLayout(preview)
        self._picture_for = ""
        self._pictures = _PictureRelay(self)
        self._pictures.arrived.connect(self._picture_arrived)
        self.tree.currentItemChanged.connect(self._current)
        self.count = label("", "Faint", wrap=True)
        lst.body.addWidget(self.count)
        self.content.addWidget(lst)
        src, when = P.source()
        self.content.addWidget(label(f"Lists from the official Fisch Wiki (fischipedia.org), read {when}. "
                                     "Your ticks are kept only on this PC.", "Faint", wrap=True))
        self.content.addStretch(1)

        self._filling = False
        self._refill = QTimer(self)
        self._refill.setSingleShot(True)
        self._refill.setInterval(120)
        self._refill.timeout.connect(self.fill)
        self.search.textChanged.connect(lambda _t: self._refill.start())
        self.show.currentIndexChanged.connect(lambda _i: self.fill())
        self.extra.toggled.connect(lambda _v: self.fill())
        self.tree.itemChanged.connect(self._ticked)
        self.book.listeners.append(self._book_changed)
        self.destroyed.connect(lambda *_a: self._unlisten())
        self.fill()

    def details(self, name: str, page: str) -> tuple[str, list[str]]:
        return "", [name]

    def start_lines(self) -> str:
        return ""

    def _current(self, item, _old=None) -> None:
        if item is None or item.parent() is None:
            return
        name = item.data(0, Qt.UserRole)
        image, lines = self.details(name, item.parent().data(0, Qt.UserRole) or "")
        self.picture_text.setText("\n".join(lines))
        self._picture_for = image
        if not image:
            self.picture.hide()
            return
        self.picture.show()
        self.picture.setPixmap(QPixmap())
        self.picture.setText("Loading…")
        fishpics.fetch_async(image, self._pictures.arrived.emit)

    def _picture_arrived(self, image: str, data, error: str) -> None:
        if image != self._picture_for:
            return
        pix = QPixmap()
        if data and pix.loadFromData(bytes(data)):
            self.picture.setText("")
            self.picture.setPixmap(pix.scaled(PICTURE, PICTURE, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.picture.setPixmap(QPixmap())
            self.picture.setText("No picture")
            self.picture.setToolTip(error or "")

    def _unlisten(self) -> None:
        try:
            self.book.listeners.remove(self._book_changed)
        except ValueError:
            pass

    def _book_changed(self) -> None:
        if not self._filling:
            self._refill.start()

    # subclasses
    def pages(self):
        raise NotImplementedError

    def entries(self, page):
        raise NotImplementedError

    def done(self, name: str) -> bool:
        raise NotImplementedError

    def set_done(self, name: str, on: bool) -> None:
        raise NotImplementedError

    def entry_cells(self, page, entry) -> list[str]:
        raise NotImplementedError

    def entry_counts(self, page, entry) -> bool:
        return True

    def page_cells(self, page, have: int, total: int) -> list[str]:
        return [f"{page.name}   {have}/{total}"]

    def update_summary(self) -> None:
        raise NotImplementedError

    # filling
    def fill(self) -> None:
        self._filling = True
        words = self.search.text().casefold().split()
        mode = self.show.currentData() or "left"
        open_pages = {self.tree.topLevelItem(i).data(0, Qt.UserRole)
                      for i in range(self.tree.topLevelItemCount()) if self.tree.topLevelItem(i).isExpanded()}
        self.tree.setUpdatesEnabled(False)
        self.tree.clear()
        shown = 0
        for page in self.pages():
            if page.limited and not self.extra.isChecked():
                continue
            entries = list(self.entries(page))
            counted = [e for e in entries if self.entry_counts(page, e)]
            have = sum(self.done(e.name) for e in counted)
            rows = []
            for e in entries:
                is_done = self.done(e.name)
                if mode == "left" and (is_done or not self.entry_counts(page, e)):
                    continue
                if mode == "done" and not is_done:
                    continue
                hay = f"{e.name} {page.name} {' '.join(self.entry_cells(page, e))}".casefold()
                if words and not all(w in hay for w in words):
                    continue
                rows.append(e)
            if not rows:
                continue
            top = QTreeWidgetItem(self.page_cells(page, have, len(counted)))
            top.setData(0, Qt.UserRole, page.name)
            top.setFlags(Qt.ItemIsEnabled)
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            if counted and have == len(counted):
                top.setText(0, top.text(0) + "   ✓ complete")
            for e in rows:
                item = QTreeWidgetItem(self.entry_cells(page, e))
                item.setData(0, Qt.UserRole, e.name)
                item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                item.setCheckState(0, Qt.Checked if self.done(e.name) else Qt.Unchecked)
                if not self.entry_counts(page, e):
                    item.setToolTip(0, "Doesn't count toward 100%.")
                top.addChild(item)
                shown += 1
            self.tree.addTopLevelItem(top)
            top.setExpanded(bool(words) or page.name in open_pages or mode != "all" and len(rows) <= 12)
        self.tree.setUpdatesEnabled(True)
        self.count.setText(f"{shown:,} shown." + ("" if shown else " Nothing matches."))
        self.update_summary()
        self.start_text.setText(self.start_lines())
        self.scan.refresh()
        self._filling = False

    def _ticked(self, item: QTreeWidgetItem, column: int) -> None:
        if self._filling or column != 0 or item.parent() is None:
            return
        name = item.data(0, Qt.UserRole)
        on = item.checkState(0) == Qt.Checked
        if self.done(name) != on:
            self._filling = True
            self.set_done(name, on)
            self._filling = False
            self.update_summary()
            self.start_text.setText(self.start_lines())
            parent = item.parent()
            page = next((p for p in self.pages() if p.name == parent.data(0, Qt.UserRole)), None)
            if page is not None:
                counted = [e for e in self.entries(page) if self.entry_counts(page, e)]
                have = sum(self.done(e.name) for e in counted)
                cells = self.page_cells(page, have, len(counted))
                for i, text in enumerate(cells):
                    parent.setText(i, text + ("   ✓ complete" if i == 0 and counted and have == len(counted) else ""))


class BestiaryProgressPage(_CheckTree):
    kind = "bestiary"
    what = "fish"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Bestiary", "Every fish that counts toward a 100% Bestiary, page by page, and which "
                         "ones you still need.", BESTIARY_STEPS, ["Fish", "Rarity", "Note"],
                         "Search a fish or a place", "Event pages",
                         "Also lists the Limited Fish pages from past events. They never count toward 100%.",
                         parent=parent)
        keys = SettingsBlock(ctx, ["progress"])
        self.content.insertWidget(self.content.count() - 1, keys)

    def details(self, name: str, page: str) -> tuple[str, list[str]]:
        info = chance.fish_info(name) or {}
        status = "Caught" if self.book.caught(name) else "Not caught yet"
        return info.get("image", ""), [f"{name}  ({status})"] + G.fish_steps(name, page)

    def start_lines(self) -> str:
        starts = G.bestiary_start(self.book)
        if not starts:
            return "Every fish that counts is ticked. Well done!"
        out = ["The places with the most easy fish you're missing (common ones that bite without special "
               "bait or weather). Click a fish in the list for where and how to catch it."]
        for st in starts:
            easy = ", ".join(st.easy[:4]) + ("…" if len(st.easy) > 4 else "")
            line = f"• {st.page}: {len(st.missing)} missing, {len(st.easy)} easy"
            line += f" ({easy})" if easy else ""
            if st.reward:
                line += f". 100% gives {st.reward}"
            out.append(line + ".")
        return "\n".join(out)

    def pages(self):
        return P.bestiary()

    def entries(self, page):
        return page.fish

    def entry_counts(self, page, entry) -> bool:
        return entry.counts

    def done(self, name: str) -> bool:
        return self.book.caught(name)

    def set_done(self, name: str, on: bool) -> None:
        self.book.set_fish(name, on)

    def entry_cells(self, page, entry) -> list[str]:
        if not entry.counts:
            note = "doesn't count"
        elif self.book.caught(entry.name):
            note = ""
        else:
            note = G.fish_hint(entry.name)
        return [entry.name, entry.rarity, note]

    def page_cells(self, page, have, total):
        reward = f"100%: {page.reward}" if page.reward else ""
        game = self.book.page_percent.get(page.name)
        note = f"game says {game:g}%" if game is not None else ""
        return [f"{page.name}   {have}/{total}", note, reward]

    def update_summary(self) -> None:
        have, total = self.book.bestiary_total()
        pages = [p for p in P.bestiary() if not p.limited]
        full = sum(1 for p in pages if self.book.page_count(p)[0] == self.book.page_count(p)[1])
        self.summary.show_count(have, total, "fish caught",
                                f"{full} of {len(pages)} pages complete. Secret, Apex, Divine Secret and Limited "
                                "fish don't count. 100% Bestiary and 100% Rod Journal together give the "
                                "Masterline Rod.")


class RodsProgressPage(_CheckTree):
    kind = "rods"
    what = "rod"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Rods", "Every rod in the Rod Journal, by where it comes from, and which ones you "
                         "still need for 100%.", RODS_STEPS, ["Rod", "How to get", "Unlock XP", "Mastery"],
                         "Search a rod or a place", "Limited rods",
                         "Also lists limited (event) rods. They don't count toward the Rod Journal's 100%.",
                         parent=parent)

    def pages(self):
        return P.journal()

    def entries(self, page):
        return page.rods

    def entry_counts(self, page, entry) -> bool:
        return not page.limited

    def done(self, name: str) -> bool:
        return self.book.owned(name)

    def set_done(self, name: str, on: bool) -> None:
        self.book.set_rod(name, on)

    def entry_cells(self, page, entry) -> list[str]:
        how = "" if self.book.owned(entry.name) or page.limited else G.rod_hint(entry.name)
        return [entry.name, how, f"{entry.xp:,}" if entry.xp else "", "has mastery" if entry.mastery else ""]

    def page_cells(self, page, have, total):
        if page.limited:
            have = sum(self.book.owned(r.name) for r in page.rods)
            return [f"{page.name}   {have}/{len(page.rods)} (don't count)", "", "", ""]
        return [f"{page.name}   {have}/{total}", "", "", ""]

    def details(self, name: str, page: str) -> tuple[str, list[str]]:
        g = G.rod_guide(name)
        status = "Owned" if self.book.owned(name) else "Not owned yet"
        return g.get("image", f"{name}.png"), ([f"{name}  ({status})"] + G.rod_steps(name, page)
                                                 + ["Passive"] + self.passive_lines(name))

    @staticmethod
    def passive_lines(name: str) -> list[str]:
        rod = rods.find_rod(name)
        return passives.describe(name, rod.progress_speed if rod.name == name else 0)

    def start_lines(self) -> str:
        starts = G.rods_start(self.book)
        if not starts:
            return "Every rod that counts is ticked. Well done!"
        out = ["The easiest rods you're missing: plain buys without a level first, then by level and price. "
               "Click a rod in the list for where to get it."]
        for name, hint in starts:
            tip = G.rod_guide(name).get("hint", "")
            out.append(f"• {name}: {hint}." + (f" {tip}" if tip else ""))
        return "\n".join(out)

    def update_summary(self) -> None:
        have, total = self.book.journal_total()
        xp = sum(r.xp for _page, r in self.book.missing_rods())
        self.summary.show_count(have, total, "rods owned",
                                f"Rods still to get are worth {xp:,} XP when unlocked. 100% gives the Aurora Glow "
                                "lantern. Limited rods don't count.")


class MasteryProgressPage(Page):
    """Pick a rod on the left; tick its mastery quests on the right."""

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Mastery", "Every rod's Rod Mastery quests. Tick the ones you've finished. Quests show "
                         "in the game once you own the rod (inventory, click the rod).", parent=parent)
        self.book: P.ProgressBook = ctx.progress_book
        top = Card()
        self.summary = Summary(self.pal)
        top.body.addWidget(self.summary)
        self.content.addWidget(top)

        body = QHBoxLayout()
        body.setSpacing(14)
        left = Card()
        left.setMinimumWidth(250)
        left.setMaximumWidth(330)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search a rod or quest")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Search rods")
        left.body.addWidget(self.search)
        self.only_owned = QCheckBox("Only rods I own")
        self.only_owned.setToolTip("Uses the rods ticked on the Rods tab.")
        self.hide_done = QCheckBox("Hide finished rods")
        left.body.addWidget(self.only_owned)
        left.body.addWidget(self.hide_done)
        self.rods = QListWidget()
        self.rods.setMinimumHeight(TREE_HEIGHT - 60)
        self.rods.setAccessibleName("Rods with mastery")
        left.body.addWidget(self.rods, 1)
        body.addWidget(left)

        self.detail = Card()
        self.rod_title = plain("", "CardTitle", wrap=True)
        self.rod_info = plain("", "Faint", wrap=True)
        self.detail.body.addWidget(self.rod_title)
        self.detail.body.addWidget(self.rod_info)
        self.quests_box = QVBoxLayout()
        self.quests_box.setSpacing(4)
        self.detail.body.addLayout(self.quests_box)
        self.grand = plain("", "Muted", wrap=True)
        self.detail.body.addWidget(self.grand)
        self.detail.body.addStretch(1)
        body.addWidget(self.detail, 1)
        self.content.addLayout(body)
        src, when = P.source()
        self.content.addWidget(label(f"Quests as the official Fisch Wiki words them (read {when}). The game can't "
                                     "be read for these yet, so tick them by hand.", "Faint", wrap=True))
        self.content.addStretch(1)

        self._filling = False
        self.search.textChanged.connect(lambda _t: self.fill_list())
        self.only_owned.toggled.connect(lambda _v: self.fill_list())
        self.hide_done.toggled.connect(lambda _v: self.fill_list())
        self.rods.currentItemChanged.connect(lambda cur, _prev: self.show_rod(cur.data(Qt.UserRole) if cur else ""))
        self.book.listeners.append(self._book_changed)
        self.destroyed.connect(lambda *_a: self._unlisten())
        self.fill_list()

    def _unlisten(self) -> None:
        try:
            self.book.listeners.remove(self._book_changed)
        except ValueError:
            pass

    def _book_changed(self) -> None:
        if not self._filling:
            self.fill_list()

    def fill_list(self) -> None:
        words = self.search.text().casefold().split()
        current = self.rods.currentItem().data(Qt.UserRole) if self.rods.currentItem() else ""
        self.rods.blockSignals(True)
        self.rods.clear()
        pick = None
        for m in P.masteries():
            have, total = self.book.mastery_count(m)
            if self.only_owned.isChecked() and not self.book.owned(m.rod):
                continue
            if self.hide_done.isChecked() and have == total:
                continue
            hay = " ".join([m.rod, m.grand] + [f"{q.name} {q.task} {q.reward}" for q in m.quests]).casefold()
            if words and not all(w in hay for w in words):
                continue
            item = QListWidgetItem(f"{m.rod}   {have}/{total}" + ("  ✓" if have == total else ""))
            item.setData(Qt.UserRole, m.rod)
            self.rods.addItem(item)
            if pick is None or m.rod == current:
                pick = item
        self.rods.blockSignals(False)
        if pick is not None:
            self.rods.setCurrentItem(pick)
            self.show_rod(pick.data(Qt.UserRole))
        else:
            self.show_rod("")
        self.update_summary()

    def update_summary(self) -> None:
        have, total = self.book.mastery_total()
        full = sum(1 for m in P.masteries() if self.book.mastery_count(m)[0] == len(m.quests))
        share = self.book.masterline_share()
        self.summary.show_count(have, total, "mastery quests done",
                                f"{full} of {len(P.masteries())} rods fully mastered. Masterline Rod: "
                                f"{share * 100:.0f}% of every other rod's quests done (it needs a third, two thirds "
                                "and all of them).")

    def _clear_quests(self) -> None:
        while self.quests_box.count():
            item = self.quests_box.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def show_rod(self, rod: str) -> None:
        self._clear_quests()
        m = P.mastery(rod) if rod else None
        if m is None:
            self.rod_title.setText("Nothing matches" if self.rods.count() == 0 else "Pick a rod")
            self.rod_info.setText("")
            self.grand.setText("")
            return
        have, total = self.book.mastery_count(m)
        owned = "You own it." if self.book.owned(m.rod) else "Not ticked as owned on the Rods tab."
        self.rod_title.setText(f"{m.rod}   {have}/{total}")
        self.rod_info.setText(f"Needs mastery level {m.level}. {owned}" if m.level else owned)
        for i, q in enumerate(m.quests):
            self.quests_box.addWidget(self._quest_row(m, i, q))
        self.grand.setText(f"Grand reward for all quests: {m.grand}")

    def _quest_row(self, m: P.Mastery, index: int, q: P.Quest) -> QWidget:
        row = QFrame()
        row.setObjectName("SettingRow")
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 6, 0, 6)
        lay.setSpacing(10)
        box = QCheckBox()
        box.setAccessibleName(f"{q.name} done")
        auto = m.rod == P.MASTERLINE and index < len(P.MASTERLINE_SHARES)
        box.setChecked(self.book.quest_done(m.rod, q.name, index))
        if auto:
            box.setEnabled(False)
            box.setToolTip("Worked out from your other rods' quests.")
        lay.addWidget(box, 0, Qt.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(plain(q.name, "", wrap=True))
        texts.addWidget(plain(q.task, "Muted", wrap=True))
        texts.addWidget(plain(f"Reward: {q.reward}", "Faint", wrap=True))
        lay.addLayout(texts, 1)

        def toggled(on: bool, rod=m.rod, name=q.name) -> None:
            self._filling = True
            self.book.set_quest(rod, name, on)
            self._filling = False
            cur = self.rods.currentItem()
            if cur is not None and cur.data(Qt.UserRole) == rod:
                have, total = self.book.mastery_count(P.mastery(rod))
                cur.setText(f"{rod}   {have}/{total}" + ("  ✓" if have == total else ""))
                self.rod_title.setText(f"{rod}   {have}/{total}")
            self.update_summary()

        if not auto:
            box.toggled.connect(toggled)
        return row

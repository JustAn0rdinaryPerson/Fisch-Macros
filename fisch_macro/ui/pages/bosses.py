"""Fishing setup > Boss fights: every boss fish that attacks during the reel, what to look out for,
and what the macro has learned about each one (core/bosses.py, data/bosses.json)."""
from __future__ import annotations

import html

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QMessageBox, QPushButton

from fisch_macro.core import bosses, interactions
from fisch_macro.ui.pages.base import Page, SettingsBlock
from fisch_macro.ui.widgets import Card, label

REFRESH_MS = 5000      # the learned lines are re-read this often while the tab is open


def _para(title: str, text: str) -> str:
    return f"<b>{html.escape(title)}</b> {html.escape(text)}"


def rod_interactions_text(rod: str) -> str:
    """What the picked rod itself does on the reel, one line per kind."""
    items = interactions.for_rod(rod)
    if not items:
        return html.escape(f"{rod or 'This rod'} does nothing to the reel that the macro knows of.")
    return "<br>".join([html.escape(rod)] + [_para(i.kind[:1].upper() + i.kind[1:] + ":", i.does) for i in items])


class BossCard(Card):
    """One boss: where it is, what it does to the reel, what to watch for, what the macro does."""

    def __init__(self, boss: bosses.Boss, parent=None):
        super().__init__(boss.name, parent)
        self.boss = boss
        if boss.where:
            self.body.addWidget(label(boss.where, "Faint", wrap=True))
        self.body.addWidget(label(_para("What it does:", boss.does), "", wrap=True))
        self.body.addWidget(label(_para("Look out for:", boss.look_out), "", wrap=True))
        self.body.addWidget(label(_para("What the macro does:", boss.macro), "Muted", wrap=True))
        self.learned = label("", "Muted", wrap=True)
        self.body.addWidget(self.learned)
        self.text = " ".join((boss.name, boss.where, boss.does, boss.look_out, " ".join(boss.fish))).casefold()

    def show_learned(self, entry: dict | None) -> None:
        self.learned.setText(_para("Learned so far:", bosses.describe_entry(entry) if entry else "Not met yet."))


class BossesPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Boss fights", "Some fish fight back while you reel them in. Here is every boss "
                         "that attacks during the reel (from the official Fisch wiki), what to look out for, and "
                         "what the macro has learned about each one.", max_width=980, parent=parent)
        self.block = SettingsBlock(ctx, ["bosses"])
        self.content.addWidget(self.block)
        self.add_view_toggle()

        learned = Card("Learned boss fights")
        learned.body.addWidget(label(
            "Every fish that attacked while the macro reeled it in, including ones not listed below. A fight "
            "whose fish got away counts under Unknown boss.", "Faint", wrap=True))
        self.summary = label("", "", wrap=True)
        learned.body.addWidget(self.summary)
        row = QHBoxLayout()
        row.addStretch(1)
        self.reset_button = QPushButton("Forget all boss fights")
        self.reset_button.setToolTip("Clears what the macro learned about every boss, warnings included.")
        self.reset_button.clicked.connect(self._reset)
        row.addWidget(self.reset_button)
        learned.body.addLayout(row)
        self.content.addWidget(learned)

        own = Card("Rod interactions")
        own.body.addWidget(label("What the picked rod itself does on the reel. The macro logs these as rod "
                                 "interactions and never counts them as a boss's attack.", "Faint", wrap=True))
        self.rod_text = label("", "", wrap=True)
        own.body.addWidget(self.rod_text)
        self.content.addWidget(own)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search bosses, for example: Megalodon, laser, Kraken")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        self.content.addWidget(self.search)

        self.cards: list[BossCard] = []
        self.headings: list[tuple[object, list[BossCard]]] = []
        by_group: dict[str, list[bosses.Boss]] = {}
        for b in bosses.catalog():
            by_group.setdefault(b.group, []).append(b)
        for key, title in bosses.groups():
            items = by_group.get(key, [])
            if not items:
                continue
            head = label(title, "H2")
            self.content.addWidget(head)
            cards = [BossCard(b) for b in items]
            for c in cards:
                self.content.addWidget(c)
            self.cards.extend(cards)
            self.headings.append((head, cards))
        self.none = label("No boss matches that.", "Faint")
        self.none.hide()
        self.content.addWidget(self.none)
        self.content.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self.refresh)
        self.refresh()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh()
        self._timer.start()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._timer.stop()

    def refresh(self) -> None:
        book = bosses.book()
        names = book.names()
        self.rod_text.setText(rod_interactions_text(self.ctx.get("rod.name") or ""))
        for c in self.cards:
            c.show_learned(self._entry_for(book, c.boss))
        if not names:
            self.summary.setText("No boss fights yet. Once a fish attacks during a reel, it shows up here.")
            self.reset_button.setEnabled(False)
            return
        self.reset_button.setEnabled(True)
        lines = []
        for name in sorted(names, key=lambda n: (n == bosses.UNKNOWN, n.casefold())):
            e = book.entry(name) or {}
            lines.append(_para(name + ":", bosses.describe_entry(e)))
        self.summary.setText("<br>".join(lines))

    @staticmethod
    def _entry_for(book: bosses.BossBook, boss: bosses.Boss) -> dict | None:
        return book.entry(boss.name)

    def filter(self, text: str) -> None:
        words = text.casefold().split()
        shown = 0
        for head, cards in self.headings:
            any_shown = False
            for c in cards:
                on = all(w in c.text for w in words)
                c.setVisible(on)
                any_shown |= on
                shown += on
            head.setVisible(any_shown)
        self.none.setVisible(shown == 0)

    def _reset(self) -> None:
        if QMessageBox.question(self, "Forget all boss fights",
                                "Forget everything the macro learned about boss fights, including the attack "
                                "warnings it dodges? This can't be undone.") != QMessageBox.Yes:
            return
        bosses.book().reset()
        self.refresh()

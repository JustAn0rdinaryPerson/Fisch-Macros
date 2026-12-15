"""Modules, About, General and Hotkeys pages."""
from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QPushButton

from fisch_macro import REPO_URL, __version__
from fisch_macro.core import rods
from fisch_macro.modules import PLANNED
from fisch_macro.ui.pages.base import Page, SettingsPage
from fisch_macro.ui.widgets import Card, label


class ModulesPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Modules", "Extra automation that plugs into the fishing loop. "
                         "These are planned for later versions.", max_width=960, parent=parent)
        grid = QGridLayout()
        grid.setSpacing(12)
        for i, m in enumerate(PLANNED):
            card = Card(m.name)
            badge = label(m.status, "DemoBadge")
            head = QHBoxLayout()
            head.addWidget(card.title)
            head.addStretch(1)
            head.addWidget(badge)
            card.body.insertLayout(0, head)
            card.body.addWidget(label(m.summary, "Muted", wrap=True))
            card.body.addStretch(1)
            grid.addWidget(card, i // 2, i % 2)
        self.content.addLayout(grid)
        self.content.addStretch(1)


class AboutPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "About", max_width=760, parent=parent)
        src = rods.sources()
        card = Card(f"Fischy Macro {__version__}")
        card.body.addWidget(label(
            "An open source fishing macro for the Roblox game Fisch, with a stats dashboard. "
            "It only looks at the screen and presses inputs: it never reads or changes game memory, "
            "never needs admin rights, and never asks for your Roblox login.", "Muted", wrap=True))
        card.body.addWidget(label(
            "License: MIT. No telemetry and no accounts. The only connection it makes is the update check: "
            "it asks GitHub (over HTTPS) for this app's newest release and only installs one signed by the "
            "project. Turn it off in General.", "Muted", wrap=True))
        row = QHBoxLayout()
        repo = QPushButton("Open the GitHub repo")
        repo.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(REPO_URL)))
        updates = QPushButton("Check for updates")
        updates.setObjectName("Outline")
        manager = getattr(ctx, "updater", None)
        if manager is not None:
            updates.clicked.connect(lambda: manager.check(manual=True))
        else:
            updates.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(REPO_URL + "/releases")))
        row.addWidget(repo)
        row.addWidget(updates)
        row.addStretch(1)
        card.body.addLayout(row)
        self.content.addWidget(card)

        risk = Card("Ban risk")
        risk.body.addWidget(label(
            "Roblox's Terms of Use do not allow automation. Any account that runs a macro risks a ban. "
            "Use it at your own risk, ideally on an account you would not mind losing.", "Muted", wrap=True))
        self.content.addWidget(risk)

        credits = Card("Credits")
        text = label(
            f'Rod stats and enchant effects from the official Fisch Wiki: '
            f'<a href="https://fischipedia.org/wiki/Fishing_Rods">Fishing Rods</a> and '
            f'<a href="https://fischipedia.org/wiki/Enchanting">Enchanting</a> (CC BY-SA), '
            f'retrieved {src["rods_retrieved"]}.<br>'
            'Fonts: Fredoka, Inter, Audiowide, Orbitron, Chakra Petch, Russo One and Quicksand, all under the SIL Open '
            'Font License.<br>'
            'Not affiliated with Roblox or the makers of Fisch. All sea art in this app is original.', "Muted", wrap=True)
        text.setOpenExternalLinks(True)
        credits.body.addWidget(text)
        self.content.addWidget(credits)
        self.content.addStretch(1)


def general_page(ctx) -> SettingsPage:
    from fisch_macro.ui.theme_gallery import ThemeGallery
    return SettingsPage(ctx, "General", "How the app looks, and where its window sits.",
                        ["general", "appearance", "window"], top=ThemeGallery(ctx))


def safety_page(ctx) -> SettingsPage:
    page = SettingsPage(ctx, "Safety", "Every setting has a short description. Press the i button for tips.",
                        ["safety", "goals"])
    from fisch_macro.ui.discord_card import DiscordCard
    page.discord = DiscordCard(ctx)
    page.content.insertWidget(page.content.count() - 1, page.discord)
    return page


def hotkeys_page(ctx) -> SettingsPage:
    page = SettingsPage(ctx, "Hotkeys", "Click a key, then press the new one. Esc cancels, Backspace clears.",
                        ["hotkeys"])
    if not ctx.hotkeys.available:
        page.content.insertWidget(2, label("Global hotkeys need Windows. Here they only work while this window "
                                           "is focused.", "Faint", wrap=True))
    return page

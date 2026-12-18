"""About, Look, App & window, Safety and Hotkeys pages."""
from __future__ import annotations

import os
import subprocess
import sys

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QApplication, QGridLayout, QHBoxLayout, QMessageBox, QPushButton

from fisch_macro import REPO_URL, __version__, paths
from fisch_macro.core import rods
from fisch_macro.core.shots import human_size
from fisch_macro.modules import PLANNED
from fisch_macro.ui.pages.base import Page, SettingsPage
from fisch_macro.ui.widgets import Card, label


def modules_grid() -> QGridLayout:
    """Cards for the planned modules (extra automation that will plug into the fishing loop)."""
    grid = QGridLayout()
    grid.setSpacing(16)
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
    return grid


class AboutPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "About", max_width=860, parent=parent)
        src = rods.sources()
        card = Card(f"Fischy Macro {__version__}")
        card.body.addWidget(label(
            "An open source fishing macro for the Roblox game Fisch, with a stats dashboard. "
            "It only looks at the screen and presses inputs: it never reads or changes game memory, "
            "never needs admin rights, and never asks for your Roblox login.", "Muted", wrap=True))
        card.body.addWidget(label(
            "License: MIT. No telemetry and no accounts. The only connection it makes is the update check: "
            "it asks GitHub (over HTTPS) for this app's newest release and only installs one signed by the "
            "project. Turn it off in Settings > App & window.", "Muted", wrap=True))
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

        self.files = FileLocations()
        self.content.addWidget(self.files)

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
        self.content.addWidget(label("Coming later", "H2"))
        self.content.addWidget(label("Extra automation planned to plug into the fishing loop.", "Faint", wrap=True))
        self.content.addLayout(modules_grid())
        self.content.addStretch(1)


class FileLocations(Card):
    """Where every file and folder the app saves to is, with its size and a button to open it."""

    def __init__(self, parent=None):
        super().__init__("Where your files are", parent)
        self.body.addWidget(label(
            "Everything Fischy Macro saves, and where. Nothing is stored anywhere else, and nothing here "
            "is sent online. Updates replace the program's files in place rather than adding new copies.",
            "Muted", wrap=True))
        self.total = label("", "Faint", wrap=True)
        self.body.addWidget(self.total)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(0, 1)
        self.sizes: list[tuple] = []
        for i, (name, path, what) in enumerate(paths.locations()):
            row = i * 3
            grid.addWidget(label(name, "CardTitle"), row, 0)
            size = label("", "Faint")
            size.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            grid.addWidget(size, row, 1)
            buttons = QHBoxLayout()
            buttons.setSpacing(6)
            copy = QPushButton("Copy path")
            copy.setObjectName("Link")
            copy.setToolTip(str(path))
            copy.clicked.connect(lambda _c=False, p=path: QGuiApplication.clipboard().setText(str(p)))
            show = QPushButton("Open")
            show.setToolTip("Opens this folder." if not path.suffix else "Opens the folder this file is in.")
            show.clicked.connect(lambda _c=False, p=path: open_location(p))
            buttons.addWidget(copy)
            buttons.addWidget(show)
            grid.addLayout(buttons, row, 2)
            where = label(str(path), "LogView", wrap=True)
            where.setTextFormat(Qt.PlainText)
            where.setTextInteractionFlags(Qt.TextSelectableByMouse)
            grid.addWidget(where, row + 1, 0, 1, 3)
            grid.addWidget(label(what, "Faint", wrap=True), row + 2, 0, 1, 3)
            self.sizes.append((size, path, i == 0))
        self.body.addLayout(grid)
        refresh = QPushButton("Refresh sizes")
        refresh.setObjectName("Outline")
        refresh.clicked.connect(self.refresh)
        bottom = QHBoxLayout()
        bottom.addWidget(refresh)
        bottom.addStretch(1)
        self.body.addLayout(bottom)

        self.body.addWidget(label("Uninstall", "CardTitle"))
        self.body.addWidget(label(
            "Removes the program. At the end it asks whether to delete your data folder too: choose No to "
            "keep your settings, profiles and history for if you reinstall later. You can also uninstall from "
            "Windows Settings > Apps.", "Muted", wrap=True))
        uninstall = QPushButton("Uninstall Fischy Macro...")
        uninstall.setObjectName("Danger")
        uninstall.setEnabled(paths.uninstaller() is not None)
        if not uninstall.isEnabled():
            uninstall.setToolTip("Only in the installed app. When running from source, just delete the folder.")
        uninstall.clicked.connect(self.uninstall)
        row = QHBoxLayout()
        row.addWidget(uninstall)
        row.addStretch(1)
        self.body.addLayout(row)

    def uninstall(self) -> None:
        exe = paths.uninstaller()
        if exe is None:
            return
        answer = QMessageBox.question(
            self, "Uninstall Fischy Macro",
            "Close Fischy Macro and start the uninstaller?\n\n"
            "It will ask at the end whether to keep your settings and history.")
        if answer != QMessageBox.Yes:
            return
        # Fixed path inside the install folder; the app closes so its files can be removed.
        subprocess.Popen([str(exe)], close_fds=True, cwd=str(exe.parent),
                         creationflags=0x00000008 | 0x00000200,   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
                         env={k: v for k, v in os.environ.items() if not k.upper().startswith(("_MEI", "_PYI"))})
        QApplication.closeAllWindows()
        QApplication.quit()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh()

    def refresh(self) -> None:
        data = paths.data_dir()
        for size, path, is_app in self.sizes:
            if is_app and not getattr(sys, "frozen", False):
                size.setText("running from source")
                continue
            n = paths.size_of(path)
            size.setText("not made yet" if n is None else human_size(n))
        app = paths.size_of(paths.app_dir()) if getattr(sys, "frozen", False) else None
        used = paths.size_of(data) or 0
        text = f"Your data uses {human_size(used)}."
        if app is not None:
            text = f"The program uses {human_size(app)} and your data {human_size(used)}."
        self.total.setText(text)


def open_location(path) -> None:
    """Opens a folder, or the folder a file is in, in File Explorer."""
    folder = path if path.is_dir() or not path.suffix else path.parent
    if not folder.exists():
        folder = folder.parent
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))


def look_page(ctx) -> SettingsPage:
    from fisch_macro.ui.theme_gallery import ThemeGallery
    return SettingsPage(ctx, "Look", "Pick a theme, then fine-tune the glass, accent color and background.",
                        ["appearance"], top=ThemeGallery(ctx))


def general_page(ctx) -> SettingsPage:
    page = SettingsPage(ctx, "App & window", "How the app runs, and where its window sits.", ["general", "window"])
    page.block.off = {"general.theme"}          # picked from the gallery on the Look tab
    page.block.apply_view()
    return page


def safety_page(ctx) -> SettingsPage:
    page = SettingsPage(ctx, "Safety & goals", "When the macro stops by itself, and the goals it works toward.",
                        ["safety", "goals"])
    page.content.insertWidget(page.content.count() - 1, label(
        "The stop and goal alerts are posted to Discord: set that up on the Discord & events tab.", "Faint",
        wrap=True))
    return page


def hotkeys_page(ctx) -> SettingsPage:
    page = SettingsPage(ctx, "Hotkeys", "Click a key, then press the new one. Esc cancels, Backspace clears.",
                        ["hotkeys"])
    if not ctx.hotkeys.available:
        page.content.insertWidget(2, label("Global hotkeys need Windows. Here they only work while this window "
                                           "is focused.", "Faint", wrap=True))
    return page

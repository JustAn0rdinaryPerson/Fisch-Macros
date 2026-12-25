"""Terminus page: runs the 25-boss Terminus challenge, where the macro only reels (core/terminus.py)."""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QPushButton

from fisch_macro import paths
from fisch_macro.core import terminus
from fisch_macro.ui.pages.base import SettingsPage
from fisch_macro.ui.widgets import Card, connect_alive, label

STEPS = ("The Terminus challenge is 25 boss fish reeled one after the other, with no casting in between.\n"
         "1. Pick your rod, and have it calibrated or fished with before.\n"
         "2. Press Start Terminus run and click back into Roblox.\n"
         "3. Use the Terminus item yourself. The macro takes over when the first reel shows.\n"
         "It only reels: no casting, shaking, relics or camera moves, and no clicks between bosses. It stops by "
         "itself when the challenge is complete or lost. Emergency stop (F8) or Stop here end it at once.")
HARD = ("The macro knows which boss is on by the counter at the top, and gets ready for what that one does:\n"
        "Bosses that shrink the bar: keeps the fish near the middle before the hit, and takes the smaller size at once.\n"
        "Frostwyrm: steers a frozen bar by how slowly it really moves.\n"
        "Colossal Ethereal Dragon: doesn't take its progress pulse for a catch.\n"
        "Legionnaire Lamprey and Olympian Devil: moves the bar off the red swords before they strike.\n"
        "Wyvern and the other Olympus bosses: learns their warnings run by run, and moves out of the way.\n"
        "Veiled Charybdis: stays off the whirlpools and backs off the fish while the pink meter is high.\n"
        "Photic Terrosunder: reads the reel through the sand, and the bar when it is bitten in half.\n"
        "Styx Angler and Olympian Devil: follows the bar when it glows pink or green.\n"
        "Skolopendra: follows the bar's outline on the black screen and keeps it on the side that isn't red.\n"
        "These were built from videos of the fights, so a full clear isn't promised.")


def describe(news: dict) -> str:
    """The status line for news from the engine."""
    if news.get("over"):
        return f"{news.get('text', 'The run is over')}."
    if not news.get("reels") and not news.get("boss"):
        return "Waiting for the first boss. Click into Roblox and use the Terminus item now."
    if not news.get("boss"):
        return "Reeling. The boss counter hasn't been read yet."
    line = f"Boss {news['boss']} of {terminus.COUNT}: {news['name']}{'' if news.get('sure') else ' (counted, not read)'}"
    return f"{line}. Watching for: {news['expect']}." if news.get("expect") else line


def record_text(book: terminus.Book) -> str:
    if not book.last:
        return "No runs yet."
    best = f"Best run: {book.best} of {terminus.COUNT} bosses beaten."
    if book.clears:
        best += f" Cleared {book.clears} time{'s' if book.clears != 1 else ''}."
    if book.last.get("result") == "done":
        return best + " Last run: complete."
    name = terminus.boss_name(book.last.get("boss"))
    return best + (f" Last run: lost at boss {book.last['boss']}, {name}." if name else " Last run: lost.")


def terminus_page(ctx) -> SettingsPage:
    card = Card("Terminus run")
    card.body.addWidget(label(STEPS, "Muted", wrap=True))
    row = QHBoxLayout()
    button = QPushButton()
    button.setObjectName("Primary")
    row.addWidget(button)
    row.addStretch(1)
    card.body.addLayout(row)
    status = label("", "", wrap=True)
    card.body.addWidget(status)
    record = label(record_text(terminus.Book(paths.terminus_file())), "Muted", wrap=True)
    card.body.addWidget(record)
    card.body.addWidget(label(HARD, "Muted", wrap=True))
    c = ctx.controller

    def show_button(*_):
        mine = c.running and c.terminus
        button.setText("Stop" if mine else "Start Terminus run")
        button.setEnabled(mine or not c.running)

    def toggle():
        if c.running:
            c.stop("stopped by you")
            return
        if c.engine.demo:
            status.setText("This needs Real fishing. Switch Fishing mode in Settings > App & window.")
            return
        c.start(terminus=True)
        if not c.running:
            status.setText("It couldn't start. The message that came up says why.")

    def ended(_stats, reason: str):
        if c.terminus:
            status.setText(f"Stopped: {reason}.")
            record.setText(record_text(terminus.Book(paths.terminus_file())))

    button.clicked.connect(toggle)
    connect_alive(c.running_changed, button, show_button)
    connect_alive(c.terminus_news, status, lambda news: status.setText(describe(news)))
    connect_alive(c.session_ended, status, ended)
    show_button()
    return SettingsPage(ctx, "Terminus", "Reels the 25 bosses of the Terminus challenge in a row.", [], top=card)

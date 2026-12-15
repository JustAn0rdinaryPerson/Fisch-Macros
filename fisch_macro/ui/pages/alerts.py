"""Alerts page: event alert settings, the Discord webhook, a test button and the most recent alerts."""
from __future__ import annotations

import time

from PySide6.QtWidgets import QHBoxLayout, QListWidget, QPushButton

from fisch_macro.ui.pages.base import SettingsPage
from fisch_macro.ui.widgets import Card, connect_alive, label


def _line(item) -> str:
    when, found = item
    return f"{time.strftime('%H:%M:%S', time.localtime(when))}   {found.name}   ·   {found.text}"


def alerts_page(ctx) -> SettingsPage:
    alerts = ctx.alerts
    top = Card("How it works")
    top.body.addWidget(label(
        "Fisch shows a banner at the top middle of the screen when an event starts in your server, like a "
        "Megalodon Hunt or a Strange Whirlpool. Turn on Watch for server events and pick the events you want; "
        "the app reads that banner and sends a message to your own Discord channel. Alerts go only to Discord, "
        "so save your webhook in the Discord alert card below first. Fishing always comes first: the banner is "
        "never read while the macro casts or reels.", "Muted", wrap=True))
    row = QHBoxLayout()
    status = label("", "Muted")
    test = QPushButton("Send a test alert")
    test.setObjectName("Outline")
    test.clicked.connect(alerts.test)
    row.addWidget(status, 1)
    row.addWidget(test)
    top.body.addLayout(row)
    sent = label("", "Faint", wrap=True)
    top.body.addWidget(sent)

    page = SettingsPage(ctx, "Alerts", "Get a Discord message when events start in your server.", ["alerts"],
                        top=top)

    from fisch_macro.ui.discord_card import DiscordCard
    page.discord = DiscordCard(ctx)
    page.content.insertWidget(page.content.count() - 1, page.discord)

    recent = Card("Recent events")
    recent.body.addWidget(label("Alerts since the app opened, newest first.", "Faint", wrap=True))
    listing = QListWidget()
    listing.setMinimumHeight(160)
    for item in alerts.recent:
        listing.addItem(_line(item))
    recent.body.addWidget(listing)
    page.content.insertWidget(page.content.count() - 1, recent)   # above the closing stretch

    def show_status(text: str) -> None:
        status.setText(f"Status: {text}" if text else "")

    show_status(alerts.status)
    connect_alive(alerts.status_changed, page, show_status)
    connect_alive(alerts.alerted, page, lambda item: listing.insertItem(0, _line(item)))
    connect_alive(alerts.discord_result, page,
                  lambda ok, msg: sent.setText("Sent to Discord." if ok else msg))
    page.recent_list = listing
    page.status_label = status
    page.sent_label = sent
    return page

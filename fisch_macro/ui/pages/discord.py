"""Discord page: connect your own bot, set up your server's channels, and pick what gets posted."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLineEdit, QPushButton

from fisch_macro.discord import layout
from fisch_macro.discord.api import DiscordError, invite_url
from fisch_macro.ui.pages.base import SettingsPage
from fisch_macro.ui.widgets import Card, connect_alive, label

PORTAL = "https://discord.com/developers/applications"


class _Relay(QObject):
    done = Signal(str, object, str)      # job, result, error text


def discord_page(ctx) -> SettingsPage:
    hub = ctx.discord.hub
    relay = _Relay()

    card = Card("Your Discord bot")
    card.body.addWidget(label(
        "Your own bot sets up a Fischy Macro section in your server with a channel for everything the macro "
        "tracks: event alerts, catches, rare catches, the run's total fish worth, hourly reports, session "
        "summaries, status, logs and updates. Ask it questions in #ask-the-bot with /stats, /worth, /fish, "
        "/price or /ask. It runs inside this app while it's open, so nothing needs hosting.", "Muted", wrap=True))
    card.body.addWidget(label(
        "1. Open the Developer Portal, press New Application, name it (e.g. Fischy Bot), open Bot and press "
        "Reset Token, then copy the token.\n"
        "2. Paste the token below and press Save. It stays on this PC only, encrypted with your Windows account, "
        "and is never put in settings.toml, a profile or the log.\n"
        "3. Press Invite to my server and pick your server.\n"
        "4. Press Set up my server.", "Faint", wrap=True))

    row1 = QHBoxLayout()
    portal = QPushButton("Open the Developer Portal")
    portal.setObjectName("Outline")
    portal.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(PORTAL)))
    row1.addWidget(portal)
    row1.addStretch(1)
    card.body.addLayout(row1)

    token = QLineEdit()
    token.setEchoMode(QLineEdit.Password)
    token.setPlaceholderText("Paste your bot token")
    token.setMaxLength(200)
    row2 = QHBoxLayout()
    row2.addWidget(token, 1)
    save = QPushButton("Save")
    save.setObjectName("Primary")
    row2.addWidget(save)
    card.body.addLayout(row2)

    row3 = QHBoxLayout()
    invite = QPushButton("Invite to my server")
    invite.setObjectName("Outline")
    servers = QComboBox()
    servers.setMinimumWidth(200)
    refresh = QPushButton("Find my servers")
    refresh.setObjectName("Outline")
    setup = QPushButton("Set up my server")
    setup.setObjectName("Primary")
    for w in (invite, servers, refresh, setup):
        row3.addWidget(w)
    row3.addStretch(1)
    card.body.addLayout(row3)

    status = label("", "Muted", wrap=True)
    card.body.addWidget(status)
    result = label("", "Faint", wrap=True)
    card.body.addWidget(result)
    row4 = QHBoxLayout()
    row4.addStretch(1)
    remove = QPushButton("Remove bot from this app")
    remove.setObjectName("Danger")
    row4.addWidget(remove)
    card.body.addLayout(row4)

    page = SettingsPage(ctx, "Discord", "Your own Discord bot: a channel for everything the macro tracks, and "
                                        "answers to your questions.", ["discord"], top=card)

    def run(job: str, fn) -> None:
        def work():
            try:
                relay.done.emit(job, fn(), "")
            except DiscordError as exc:
                relay.done.emit(job, None, str(exc))
            except Exception:  # noqa: BLE001
                relay.done.emit(job, None, "Something went wrong talking to Discord.")
        for b in (save, invite, refresh, setup):
            b.setEnabled(False)
        status.setText("Working…")
        threading.Thread(target=work, name=f"discord-{job}", daemon=True).start()

    def refresh_state() -> None:
        cfg = hub.config
        has_token = bool(cfg.token())
        save.setEnabled(True)
        invite.setEnabled(has_token and bool(invite_url(str(cfg.get("app_id", "")))))
        refresh.setEnabled(has_token)
        setup.setEnabled(has_token and servers.count() > 0)
        remove.setEnabled(has_token)
        if cfg.ready:
            names = ", ".join(f"#{c.name}" for c in layout.CHANNELS if cfg.channel(c.key))
            result.setText(f"Set up in {cfg.get('guild_name') or 'your server'}: {names}.")
        elif not has_token:
            result.setText("")
        status.setText(f"Status: {hub.status_text}")

    def done(job: str, value, error: str) -> None:
        if error:
            refresh_state()
            status.setText(error)
            return
        if job == "save":
            token.clear()
            if value:
                QDesktopServices.openUrl(QUrl(value))
                result.setText("Token saved. Your browser opened the invite page: pick your server and press "
                               "Authorize, then press Find my servers.")
        elif job == "guilds":
            servers.clear()
            for g in value or []:
                servers.addItem(g["name"] or g["id"], g["id"])
            if not value:
                result.setText("The bot isn't in any server yet. Press Invite to my server first.")
        elif job == "setup":
            made = ", ".join(value.get("made") or []) or "nothing new, everything was already there"
            result.setText(f"Done. Made: {made}.")
        refresh_state()

    relay.done.connect(done)
    save.clicked.connect(lambda: run("save", lambda: hub.save_token(token.text())))
    invite.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(invite_url(str(hub.config.get("app_id", ""))))))
    refresh.clicked.connect(lambda: run("guilds", hub.guilds))
    setup.clicked.connect(lambda: servers.currentData() and run("setup", lambda: hub.set_up(servers.currentData())))

    def forget() -> None:
        hub.forget()
        servers.clear()
        refresh_state()
    remove.clicked.connect(forget)
    connect_alive(ctx.discord.status_changed, page, lambda _t, _ok: refresh_state())
    if hub.config.get("guild_id"):
        servers.addItem(hub.config.get("guild_name") or hub.config.get("guild_id"), hub.config.get("guild_id"))
    refresh_state()
    page._relay = relay              # kept alive with the page
    page.token_edit, page.status_label, page.result_label = token, status, result
    page.setup_button, page.servers = setup, servers
    return page

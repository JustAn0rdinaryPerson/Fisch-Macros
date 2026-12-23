"""Discord & alerts page: post to your server with webhooks (easy) or your own bot (full), event alerts, and what
gets posted."""
from __future__ import annotations

import threading
import time

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLineEdit, QListWidget, QPushButton, QVBoxLayout, QWidget

from fisch_macro import notify
from fisch_macro.discord import layout
from fisch_macro.discord.hub import EVERYTHING
from fisch_macro.discord.api import DiscordError, invite_url
from fisch_macro.ui.pages.base import SettingsPage
from fisch_macro.ui.widgets import Card, connect_alive, label

PORTAL = "https://discord.com/developers/applications"


class _Relay(QObject):
    done = Signal(str, object, str)      # job, result, error text


def discord_page(ctx) -> SettingsPage:
    hub = ctx.discord.hub
    relay = _Relay()

    # ---------------------------------------------------------------- the easy way: webhooks
    easy = Card("Easy way: webhooks (no bot needed)")
    easy.body.addWidget(label(
        "Good if you don't want to make a bot. A webhook is a link that lets the app post into one channel. "
        "Make one channel for everything, or one channel per kind of post (catches, fish worth, hourly report "
        "and so on). You get every post the bot would make, but you can't ask questions: that needs the bot "
        "below.", "Muted", wrap=True))
    easy.body.addWidget(label(
        "1. In Discord, open the channel's settings (the gear next to its name) > Integrations > Webhooks > "
        "New Webhook, then Copy Webhook URL. You need the Manage Webhooks permission there; a server you made "
        "yourself always has it.\n"
        "2. Pick below what goes in that channel, paste the link and press Save.\n"
        "3. Repeat for other channels if you want posts split up. Anything without its own webhook goes to the "
        "\"Everything\" one.",
        "Faint", wrap=True))
    kinds = QComboBox()
    kinds.addItem("Everything (one channel for all posts)", EVERYTHING)
    for ch in layout.CHANNELS:
        if ch.key != "ask":
            kinds.addItem(f"#{ch.name}: {ch.topic}", ch.key)
    kinds.setMinimumWidth(260)
    easy.body.addWidget(kinds)
    hook_edit = QLineEdit()
    hook_edit.setEchoMode(QLineEdit.Password)
    hook_edit.setPlaceholderText("https://discord.com/api/webhooks/…")
    hook_edit.setMaxLength(300)
    rowh = QHBoxLayout()
    rowh.addWidget(hook_edit, 1)
    hook_save = QPushButton("Save")
    hook_save.setObjectName("Primary")
    hook_test = QPushButton("Send a test")
    hook_test.setObjectName("Outline")
    hook_clear = QPushButton("Remove")
    hook_clear.setObjectName("Danger")
    for b in (hook_save, hook_test, hook_clear):
        rowh.addWidget(b)
    easy.body.addLayout(rowh)
    hook_status = label("", "Faint", wrap=True)
    easy.body.addWidget(hook_status)
    hook_list = label("", "Muted", wrap=True)
    easy.body.addWidget(hook_list)

    # ---------------------------------------------------------------- the full way: your own bot
    card = Card("Full way: your own bot")
    card.body.addWidget(label(
        "Your own bot makes a Parallax section in your server with a channel for everything the macro "
        "tracks, and answers questions in #ask-the-bot (/stats, /worth, /fish, /price, /ask). It runs inside "
        "this app, so it's only online while the app is open. It takes about 10 minutes the first time.",
        "Muted", wrap=True))
    card.body.addWidget(label(
        "What you need: a Discord account with a verified email; a server you own (or where you have Manage "
        "Server); and if that server requires 2FA for moderators (Server Settings > Safety Setup), 2FA turned "
        "on for your own account, or Discord won't let the bot make channels.", "Muted", wrap=True))
    card.body.addWidget(label(
        "1. Open the Developer Portal and sign in. Press New Application, name it (e.g. Parallax Bot), tick the "
        "box to agree to Discord's terms and press Create.\n"
        "2. Open Bot on the left and press Reset Token, then Copy. Discord may ask for your password or 2FA "
        "code, and it only shows the token once: if you lose it, reset it again. Never share it. You don't "
        "need any Privileged Gateway Intents.\n"
        "3. Recommended, so only you can add the bot: open Installation, set Install Link to None and Save "
        "Changes, then go back to Bot, turn off Public Bot and Save Changes.\n"
        "4. Paste the token below and press Save. It stays on this PC only, encrypted with your Windows "
        "account, and is never put in settings.toml, a profile or the log. Your browser opens the invite page.\n"
        "5. On the invite page pick your server and press Authorize (it asks for View Channels, Send "
        "Messages and Manage Channels only).\n"
        "6. Press Find my servers, pick your server and press Set up my server.", "Faint", wrap=True))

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

    # ---------------------------------------------------------------- event alerts
    alerts = ctx.alerts
    ev = Card("Recent event alerts")
    ev.body.addWidget(label("Server events spotted since the app opened, newest first. Turn on Watch for server "
                            "events below and pick the events you want.", "Faint", wrap=True))
    rowa = QHBoxLayout()
    alert_status = label("", "Muted")
    alert_test = QPushButton("Send a test alert")
    alert_test.setObjectName("Outline")
    alert_test.clicked.connect(alerts.test)
    rowa.addWidget(alert_status, 1)
    rowa.addWidget(alert_test)
    ev.body.addLayout(rowa)
    sent = label("", "Faint", wrap=True)
    ev.body.addWidget(sent)
    listing = QListWidget()
    listing.setMinimumHeight(120)
    for item in alerts.recent:
        listing.addItem(_alert_line(item))
    ev.body.addWidget(listing)

    page = SettingsPage(ctx, "Discord & alerts", "Post event alerts and everything the macro tracks to your "
                                                 "Discord server: the easy way with webhooks, or the full way "
                                                 "with your own bot that also answers questions.",
                        ["alerts", "discord"], top=_stack(easy, card, ev))
    connect_alive(alerts.status_changed, page,
                  lambda text: alert_status.setText(f"Event watcher: {text}" if text else ""))
    alert_status.setText(f"Event watcher: {alerts.status}" if alerts.status else "")
    connect_alive(alerts.alerted, page, lambda item: listing.insertItem(0, _alert_line(item)))
    def show_sent(ok: bool, msg: str) -> None:
        sent.setText("Sent to Discord." if ok else msg)

    connect_alive(alerts.discord_result, page, show_sent)
    if alerts.last_result is not None:
        show_sent(*alerts.last_result)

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
        if job == "hooktest":
            hook_status.setText(error or "Test sent: check that Discord channel.")
            refresh_hooks()
            return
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

    def refresh_hooks() -> None:
        saved = hub.hooks.all()
        key = kinds.currentData()
        url = saved.get(key, "")
        hook_test.setEnabled(bool(url))
        hook_clear.setEnabled(bool(url))
        names = {ch.key: f"#{ch.name}" for ch in layout.CHANNELS}
        names[EVERYTHING] = "Everything"
        if saved:
            hook_list.setText("Webhooks saved: " + ", ".join(
                f"{names.get(k, k)} ({notify.masked(u)})" for k, u in saved.items()) + ".")
        else:
            hook_list.setText("No webhooks saved here yet.")

    def save_hook() -> None:
        try:
            hub.hooks.set(kinds.currentData(), hook_edit.text())
        except notify.NotifyError as exc:
            hook_status.setText(str(exc))
            return
        except OSError:
            hook_status.setText("Couldn't save it on this PC.")
            return
        hook_edit.clear()
        hook_status.setText("Saved. Press Send a test to check it.")
        refresh_hooks()

    def test_hook() -> None:
        url = hub.hooks.get(kinds.currentData())
        if not url:
            return
        hook_status.setText("Sending…")
        hook_test.setEnabled(False)
        run_hook = lambda: hub.hook_sender.send(url, "Test from Parallax: posts for this channel will show up here.")
        threading.Thread(target=lambda: _try(run_hook, relay), name="discord-hook-test", daemon=True).start()

    def clear_hook() -> None:
        try:
            hub.hooks.set(kinds.currentData(), "")
        except OSError:
            hook_status.setText("Couldn't change it on this PC.")
            return
        hook_status.setText("Removed.")
        refresh_hooks()

    kinds.currentIndexChanged.connect(lambda _i: (hook_status.setText(""), refresh_hooks()))
    hook_save.clicked.connect(save_hook)
    hook_test.clicked.connect(test_hook)
    hook_clear.clicked.connect(clear_hook)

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
    refresh_hooks()
    page._relay = relay              # kept alive with the page
    page.token_edit, page.status_label, page.result_label = token, status, result
    page.setup_button, page.servers = setup, servers
    page.hook_kinds, page.hook_edit, page.hook_save, page.hook_status = kinds, hook_edit, hook_save, hook_status
    page.hook_list = hook_list
    page.recent_list, page.sent_label, page.alert_status_label = listing, sent, alert_status
    return page


def _alert_line(item) -> str:
    when, found = item
    return f"{time.strftime('%H:%M:%S', time.localtime(when))}   {found.name}   ·   {found.text}"


def _try(fn, relay: _Relay) -> None:
    try:
        fn()
        relay.done.emit("hooktest", None, "")
    except notify.NotifyError as exc:
        relay.done.emit("hooktest", None, str(exc))
    except Exception:  # noqa: BLE001
        relay.done.emit("hooktest", None, "Something went wrong talking to Discord.")


def _stack(*cards) -> QWidget:
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(12)
    for c in cards:
        lay.addWidget(c)
    return box

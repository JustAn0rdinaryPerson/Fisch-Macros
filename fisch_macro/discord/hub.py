"""Sends what the macro does to Discord, to the right channel, and runs your bot if you made one.

Two ways to set it up (see docs/discord-bot.md):
- Webhooks (easy, no bot): one webhook per kind of post, or one for everything. Posting only.
- Your own bot: makes the channels for you and also answers questions (/stats, /worth...).

Messages wait in a small queue and go out one by one on a background thread, so fishing never waits
on the internet. This object stands in for the plain webhook sender everywhere.
"""
from __future__ import annotations

import logging
import queue
import threading
import time

from fisch_macro import notify
from fisch_macro.discord import answers, layout
from fisch_macro.discord.api import Config, DiscordError, Rest
from fisch_macro.discord.gateway import Gateway

log = logging.getLogger("fisch_macro")

WEBHOOK_CHANNELS = ("alerts", "status")   # what the plain webhook sent before there was a bot
CHANNEL_GAP_S = 1.2                        # Discord allows 5 messages per 5 s in one channel
QUEUE_MAX = 300
EVERYTHING = notify.EVERYTHING   # the main webhook, used for every kind of post without its own
CONTROL_GAP_S = 3.0                        # remote control: at most one command this often
SCREENSHOT_GAP_S = 10.0                    # ... and one picture this often


class DiscordHub:
    def __init__(self, config: Config | None = None, webhook=None, source: answers.Source | None = None,
                 rest_factory=Rest, gateway_factory=Gateway, hooks=None, hook_sender=None):
        self.config = config or Config()
        self.webhook = webhook or notify.Notifier()
        self.hooks = hooks or notify.Webhooks()
        self.hook_sender = hook_sender or notify
        self.source = source or answers.Source()
        self.rest_factory = rest_factory
        self.gateway_factory = gateway_factory
        self.enabled: dict[str, bool] = {}
        self.owner_only = True
        self.remote = False                 # "Let Discord control the macro" (off unless you turn it on)
        self.control = None                 # callable(command) -> reply text; set by the app
        self.snapshot = None                # callable() -> PNG bytes of the Roblox window, or None
        self._last_control = 0.0
        self._last_picture = 0.0
        self.status_text, self.status_ok = "Not set up yet.", False
        self.on_status = []                 # callables (text, ok), called from any thread
        self._q: queue.Queue = queue.Queue(maxsize=QUEUE_MAX)
        self._boards: dict[str, str] = {}   # channel key -> newest text waiting to be shown
        self._board_lock = threading.Lock()
        self._last_sent: dict[str, float] = {}
        self._gateway = None
        self._dropped = 0
        self._worker = threading.Thread(target=self._work, name="discord-send", daemon=True)
        self._worker.start()

    # ------------------------------------------------------------ the webhook sender's interface
    def loader(self):
        """Truthy when messages can go somewhere (bot set up, or a webhook saved)."""
        return self.config.ready or self.webhook.loader() or self.hook("alerts")

    def post(self, text: str, on_result=None, wait: bool = False, channel: str = "alerts") -> bool:
        """Sends to the bot's channel for `channel`, or that channel's webhook, or else to the main webhook
        for alerts and status."""
        if self.can_post(channel):
            try:
                self._q.put_nowait(("send", channel, text, on_result))
                return True
            except queue.Full:
                self._dropped += 1
                return False
        if channel in WEBHOOK_CHANNELS and not self.config.ready:
            return self.webhook.post(text, on_result, wait=wait)
        return False

    def bot_on(self, channel: str) -> bool:
        return bool(self.config.ready and self.enabled.get(channel, True) and self.config.channel(channel))

    def hook(self, channel: str) -> str:
        """The webhook saved for this kind of post, or the one saved for everything (only used when the bot
        doesn't cover it). Questions need the bot, so #ask-the-bot never has one."""
        if channel == "ask":
            return ""
        return self.hooks.get(channel) or self.hooks.get(EVERYTHING)

    def can_post(self, channel: str) -> bool:
        if self.bot_on(channel):
            return True
        return bool(self.enabled.get(channel, True) and self.hook(channel))

    def board(self, channel: str, text: str) -> None:
        """Keeps one message in the channel up to date (the #fish-worth total). Only the newest text is sent."""
        if not self.can_post(channel):
            return
        with self._board_lock:
            first = channel not in self._boards
            self._boards[channel] = text
        if first:
            try:
                self._q.put_nowait(("board", channel, None, None))
            except queue.Full:
                pass

    def new_board(self, channel: str) -> None:
        """The next board update starts a fresh message (a new run)."""
        for key in ("boards", "hook_boards"):
            msgs = dict(self.config.get(key) or {})
            if msgs.pop(channel, None) is not None:
                self.config.set(**{key: msgs})

    # ------------------------------------------------------------ sending
    def _work(self) -> None:
        while True:
            kind, channel, text, on_result = self._q.get()
            if kind == "stop":
                self._q.task_done()
                return
            gap = CHANNEL_GAP_S - (time.monotonic() - self._last_sent.get(channel, 0.0))
            if gap > 0:
                time.sleep(gap)
            ok, msg = True, "Sent."
            try:
                if kind == "board":
                    with self._board_lock:
                        text = self._boards.pop(channel, None)
                if text is None:
                    pass
                elif self.bot_on(channel):
                    rest = self.rest_factory(self.config.token())
                    cid = self.config.channel(channel)
                    if kind == "send":
                        rest.send(cid, text)
                    else:
                        self._show_board(rest, channel, cid, text)
                elif self.hook(channel):
                    self._send_hook(kind, channel, self.hook(channel), text)
            except notify.NotifyError as exc:
                ok, msg = False, str(exc)
                log.warning("Couldn't post to the %s webhook on Discord: %s", _name(channel), exc)
            except DiscordError as exc:
                ok, msg = False, str(exc)
                log.warning("Discord bot couldn't post in #%s: %s", _name(channel), exc)
                if exc.status == 401:
                    self._set_status(str(exc), False)
            except Exception as exc:  # noqa: BLE001 - never let one message stop the sender
                ok, msg = False, "Something went wrong sending to Discord."
                log.warning("Discord bot send failed: %s", type(exc).__name__)
            self._last_sent[channel] = time.monotonic()
            if self._dropped:
                log.warning("Discord bot skipped %d messages: too many at once", self._dropped)
                self._dropped = 0
            if on_result:
                try:
                    on_result(ok, msg)
                except RuntimeError:        # its window was closed meanwhile
                    pass
            self._q.task_done()

    def _send_hook(self, kind: str, channel: str, url: str, text: str) -> None:
        if kind == "send":
            self.hook_sender.send(url, text)
            return
        msgs = dict(self.config.get("hook_boards") or {})
        mid = msgs.get(channel)
        if mid:
            try:
                self.hook_sender.edit(url, mid, text)
                return
            except notify.NotifyError:
                pass            # deleted, or the webhook changed: post a new one
        msgs[channel] = self.hook_sender.send_kept(url, text)
        self.config.set(hook_boards=msgs)

    def _show_board(self, rest, channel: str, cid: str, text: str) -> None:
        msgs = dict(self.config.get("boards") or {})
        mid = msgs.get(channel)
        if mid:
            try:
                rest.edit(cid, mid, text)
                return
            except DiscordError as exc:
                if exc.status != 404:
                    raise
        msgs[channel] = rest.send(cid, text)
        self.config.set(boards=msgs)

    # ------------------------------------------------------------ the live connection
    def start(self) -> None:
        """Connects the bot (to receive commands) when it is set up."""
        self.stop_gateway()
        if not self.config.ready:
            self._set_status("Not set up yet." if not self.config.token() else
                             "Token saved. Invite the bot, then press Set up my server.", False)
            return
        self._set_status("Connecting…", False)
        self._gateway = self.gateway_factory(self.config.token(), self.handle_interaction, self._set_status)
        self._gateway.start()
        self.sync_commands()

    def stop_gateway(self) -> None:
        if self._gateway is not None:
            self._gateway.stop()
            self._gateway = None

    def shutdown(self) -> None:
        self.stop_gateway()
        try:
            self._q.put_nowait(("stop", "", None, None))
        except queue.Full:
            pass

    def _set_status(self, text: str, ok: bool) -> None:
        self.status_text, self.status_ok = text, ok
        for cb in list(self.on_status):
            try:
                cb(text, ok)
            except RuntimeError:
                pass

    # ------------------------------------------------------------ setup
    def save_token(self, token: str) -> str:
        """Saves the token and checks it with Discord. Returns the invite link."""
        self.stop_gateway()
        self.config.set_token(token)
        rest = self.rest_factory(self.config.token())
        me = rest.call("GET", "/users/@me") or {}
        app_id = str(me.get("id") or self.config.get("app_id") or "")
        self.config.set(app_id=app_id, bot_name=str(me.get("username", ""))[:40])
        from fisch_macro.discord.api import invite_url
        return invite_url(app_id)

    def guilds(self) -> list[dict]:
        return layout.bot_guilds(self.rest_factory(self.config.token()))

    def set_up(self, guild_id: str) -> dict:
        """Makes the channels and commands in the chosen server, then connects."""
        rest = self.rest_factory(self.config.token())
        result = layout.set_up(rest, guild_id, str(self.config.get("app_id", "")), remote=self.remote)
        self.config.set(guild_id=result["guild_id"], guild_name=result["guild_name"],
                        owner_id=result["owner_id"], channels=result["channels"], boards={},
                        commands_remote=self.remote)
        rest.send(result["channels"]["ask"], "Hi! I'm your Fischy Macro bot. Ask me things here with /stats, "
                                            "/worth, /fish, /price or /ask. Type /help to see everything.")
        self.start()
        return result

    def sync_commands(self) -> None:
        """Adds or removes the remote control commands in your server to match the setting. Runs on
        its own thread (it talks to Discord); does nothing when they already match."""
        if not self.config.ready or bool(self.config.get("commands_remote", False)) == self.remote:
            return
        remote = self.remote

        def run():
            try:
                layout.sync_commands(self.rest_factory(self.config.token()), str(self.config.get("app_id", "")),
                                     str(self.config.get("guild_id", "")), remote)
                self.config.set(commands_remote=remote)
                log.info("Discord: remote control commands %s", "added" if remote else "removed")
            except DiscordError as exc:
                log.warning("Discord: couldn't update the bot's commands: %s", exc)
        threading.Thread(target=run, name="discord-commands", daemon=True).start()

    def forget(self) -> None:
        self.stop_gateway()
        self.config.forget()
        self._set_status("Not set up yet.", False)

    # ------------------------------------------------------------ commands
    def handle_interaction(self, i: dict) -> None:
        if i.get("type") != 2:
            return
        rest = self.rest_factory(self.config.token())
        user = str(((i.get("member") or {}).get("user") or i.get("user") or {}).get("id", ""))
        name = str((i.get("data") or {}).get("name", ""))
        if name in layout.CONTROL:
            self._handle_control(rest, i, name, user)
            return
        if str(i.get("guild_id", "")) != str(self.config.get("guild_id", "")):
            text = "I only answer in the server I was set up in."
        elif self.owner_only and user != str(self.config.get("owner_id", "")):
            text = "Only the server owner can ask me about the macro (Alerts > Discord & events > Who can ask)."
        else:
            data = i.get("data") or {}
            opts = {o.get("name"): o.get("value") for o in (data.get("options") or []) if isinstance(o, dict)}
            try:
                text = answers.answer(self.source, str(data.get("name", "")), opts)
            except Exception as exc:  # noqa: BLE001
                log.warning("Discord command /%s failed: %s", data.get("name"), exc)
                text = "Sorry, something went wrong working that out."
        rest.reply(str(i.get("id", "")), str(i.get("token", "")), text)

    def _handle_control(self, rest, i: dict, name: str, user: str) -> None:
        """/stop, /pause, /resume and /screenshot. Locked down: only when remote control is turned on,
        only in the server the bot was set up in and one of its own channels, only the server owner
        (whatever Who can ask says), at most one command every few seconds. Answers only the owner sees."""
        iid, token = str(i.get("id", "")), str(i.get("token", ""))
        owner = str(self.config.get("owner_id", ""))
        own_channels = set((self.config.get("channels") or {}).values())
        now = time.monotonic()
        picture = None
        if not self.remote or self.control is None:
            text = "Remote control is off. Turn on Let Discord control the macro in the app (Discord & alerts)."
        elif str(i.get("guild_id", "")) != str(self.config.get("guild_id", "")):
            text = "I only take commands in the server I was set up in."
        elif not owner or user != owner:
            log.warning("Discord: refused /%s from someone who isn't the server owner", name)
            text = "Only the server owner can control the macro."
        elif str(i.get("channel_id", "")) not in own_channels:
            text = "Use this in one of the Fischy Macro channels."
        elif now - self._last_control < CONTROL_GAP_S or \
                (name == "screenshot" and now - self._last_picture < SCREENSHOT_GAP_S):
            text = "One moment: too many commands at once. Try again in a few seconds."
        else:
            self._last_control = now
            log.info("Discord: /%s from the server owner", name)
            if name == "screenshot":
                self._last_picture = now
                try:
                    picture = self.snapshot() if self.snapshot else None
                except Exception as exc:  # noqa: BLE001 - a failed grab is just "no picture"
                    log.warning("Discord: couldn't take the picture: %s", type(exc).__name__)
                text = "The Roblox window right now:" if picture else "Roblox isn't open (or is minimized), so " \
                                                                       "there's nothing to take a picture of."
            else:
                try:
                    text = self.control(name)
                except Exception as exc:  # noqa: BLE001
                    log.warning("Discord: /%s failed: %s", name, exc)
                    text = "Sorry, that didn't work."
        rest.reply(iid, token, text, private=True, picture=picture)


def _name(key: str) -> str:
    return next((c.name for c in layout.CHANNELS if c.key == key), key)

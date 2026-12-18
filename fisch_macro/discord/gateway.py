"""The bot's live connection to Discord, which is how your slash commands reach the app.

It asks for no intents at all: the bot never sees your server's messages or members, only the
commands typed to it. Runs on its own thread, reconnects on its own, and stops for good if Discord
says the token is wrong.
"""
from __future__ import annotations

import json
import logging
import random
import ssl
import threading
import time
from urllib.parse import urlparse

from fisch_macro.discord.api import GATEWAY, USER_AGENT

log = logging.getLogger("fisch_macro")

FATAL = {4004: "Discord says the bot token is wrong or was reset. Paste the new token under Alerts > Discord & events.",
         4010: "Discord refused the connection (invalid shard).", 4011: "Discord refused the connection (sharding).",
         4012: "Discord refused the connection (API version).", 4013: "Discord refused the connection (intents).",
         4014: "Discord refused the connection (intents not allowed)."}


def _ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def _check_url(url: str) -> str:
    u = urlparse(url)
    if u.scheme != "wss" or u.hostname != "gateway.discord.gg" or u.port not in (None, 443):
        raise ValueError("Refused an unexpected Discord gateway address.")
    return url


class Gateway(threading.Thread):
    """Calls on_interaction(dict) for each slash command, on a short-lived worker thread, and
    on_status(text, ok) when the connection changes."""

    def __init__(self, token: str, on_interaction, on_status=lambda text, ok: None, connect=None):
        super().__init__(name="discord-gateway", daemon=True)
        self._token = token
        self.on_interaction = on_interaction
        self.on_status = on_status
        self._connect = connect
        self._halt = threading.Event()
        self._ws = None
        self.fatal = ""

    def stop(self) -> None:
        self._halt.set()
        ws = self._ws
        if ws is not None:
            try:
                ws.close()
            except Exception:  # noqa: BLE001 - already closed
                pass

    def run(self) -> None:
        backoff = 2.0
        while not self._halt.is_set():
            started = time.monotonic()
            try:
                self._session()
            except Exception as exc:  # noqa: BLE001 - any network trouble: wait and reconnect
                code = getattr(getattr(exc, "rcvd", None), "code", None)
                if code in FATAL:
                    self.fatal = FATAL[code]
                    self.on_status(self.fatal, False)
                    log.warning("Discord bot stopped: %s", self.fatal)
                    return
                if not self._halt.is_set():
                    log.debug("Discord bot connection dropped (%s)", type(exc).__name__)
                    self.on_status("Reconnecting to Discord…", False)
            finally:
                self._ws = None
            if time.monotonic() - started > 60:
                backoff = 2.0
            self._halt.wait(backoff + random.random())
            backoff = min(backoff * 2, 60.0)

    def _open(self):
        url = _check_url(GATEWAY)
        if self._connect:
            return self._connect(url)
        from websockets.sync.client import connect
        return connect(url, ssl=_ssl_context(), open_timeout=15, close_timeout=3, max_size=4 * 1024 * 1024,
                       user_agent_header=USER_AGENT)

    def _session(self) -> None:
        ws = self._ws = self._open()
        try:
            hello = json.loads(ws.recv(timeout=20))
            interval = float(hello["d"]["heartbeat_interval"]) / 1000.0
            seq = None
            acked = True
            next_beat = time.monotonic() + interval * random.random()
            ws.send(json.dumps({"op": 2, "d": {
                "token": self._token, "intents": 0,
                "properties": {"os": "windows", "browser": "FischyMacro", "device": "FischyMacro"}}}))
            while not self._halt.is_set():
                wait = next_beat - time.monotonic()
                if wait <= 0:
                    if not acked:
                        raise ConnectionError("no heartbeat ack")
                    ws.send(json.dumps({"op": 1, "d": seq}))
                    acked = False
                    next_beat = time.monotonic() + interval
                    continue
                try:
                    raw = ws.recv(timeout=min(wait, 5.0))
                except TimeoutError:
                    continue
                msg = json.loads(raw)
                op = msg.get("op")
                if msg.get("s") is not None:
                    seq = msg["s"]
                if op == 11:
                    acked = True
                elif op == 1:
                    ws.send(json.dumps({"op": 1, "d": seq}))
                elif op in (7, 9):          # reconnect / invalid session: start a fresh session
                    return
                elif op == 0:
                    kind = msg.get("t")
                    if kind == "READY":
                        name = (msg.get("d") or {}).get("user", {}).get("username", "your bot")
                        self.on_status(f"Online as {str(name)[:40]}.", True)
                        log.info("Discord bot is online")
                    elif kind == "INTERACTION_CREATE":
                        threading.Thread(target=self._on_command, args=(msg.get("d") or {},),
                                         name="discord-command", daemon=True).start()
        finally:
            try:
                ws.close()
            except Exception:  # noqa: BLE001
                pass

    def _on_command(self, interaction: dict) -> None:
        try:
            self.on_interaction(interaction)
        except Exception as exc:  # noqa: BLE001 - one bad command never stops the bot
            log.warning("Discord command failed: %s", exc)

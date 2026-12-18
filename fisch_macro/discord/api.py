"""Talking to Discord as your bot, and keeping the bot's token safe.

Security, in plain words:
- The only addresses ever contacted are Discord's own: https://discord.com/api/v10/... for messages
  and setup, and wss://gateway.discord.gg for the live connection that receives your commands.
  Every address is checked before it is used. HTTPS only, TLS 1.2 or newer, certificates and host
  names always checked, and redirects refused (the same rules as the updater and webhook alerts).
- The bot token is a password: anyone with it controls your bot. It is stored only on this PC in the
  app's data folder (discord_bot.json), encrypted with your Windows account (DPAPI). It is never put
  in settings.toml, a shared profile, the log, an error message or the repository.
- Messages never ping anyone (@mentions are switched off), and text read off the screen is escaped
  so it can't add links or formatting.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.request

from fisch_macro import REPO_URL, __version__, notify, paths

log = logging.getLogger("fisch_macro")

API = "https://discord.com/api/v10"
GATEWAY = "wss://gateway.discord.gg/?v=10&encoding=json"
TOKEN = re.compile(r"^[A-Za-z0-9_\-]{17,40}\.[A-Za-z0-9_\-]{4,12}\.[A-Za-z0-9_\-]{20,80}$")
SNOWFLAKE = re.compile(r"^\d{5,25}$")
_PATH = re.compile(r"^/[A-Za-z0-9/_\-@.?=&%]*$")
TIMEOUT = 12
MAX_LEN = 1990
# View channels, send messages, manage channels (to make the Fischy Macro channels). Nothing else.
PERMISSIONS = (1 << 10) | (1 << 11) | (1 << 4)
USER_AGENT = f"DiscordBot ({REPO_URL}, {__version__})"


class DiscordError(Exception):
    """Shown to the user as is. Never holds the token."""

    def __init__(self, text: str, status: int = 0):
        super().__init__(text)
        self.status = status


def valid_token(token: str) -> bool:
    return isinstance(token, str) and TOKEN.match(token.strip()) is not None


def app_id_from_token(token: str) -> str:
    """A bot token starts with the bot's id in base64, which is also its application id."""
    head = token.strip().split(".")[0]
    try:
        text = base64.urlsafe_b64decode(head + "=" * (-len(head) % 4)).decode("ascii")
    except (ValueError, UnicodeDecodeError):
        return ""
    return text if SNOWFLAKE.match(text) else ""


def invite_url(app_id: str) -> str:
    if not SNOWFLAKE.match(app_id or ""):
        return ""
    return (f"https://discord.com/oauth2/authorize?client_id={app_id}&scope=bot%20applications.commands"
            f"&permissions={PERMISSIONS}")


def plain(text, limit: int = 300) -> str:
    """Text from the screen or a user, shown exactly as typed in Discord: no formatting, links or pings."""
    text = " ".join(str(text).split())[:limit]
    for ch in "\\*_~`|>#[]()<:@":
        text = text.replace(ch, "\\" + ch)
    return text


# ------------------------------------------------------------------ stored setup
class Config:
    """What setup made (server, channels) plus the encrypted token, in discord_bot.json."""

    def __init__(self, path=None):
        self.path = path or (paths.data_dir() / "discord_bot.json")
        self.lock = threading.Lock()
        self.data: dict = {}
        self.load()

    def load(self) -> None:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.data = d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            self.data = {}

    def save(self) -> None:
        with self.lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=1), encoding="utf-8")
            tmp.replace(self.path)

    # the token
    def token(self) -> str:
        t = self.data.get("token")
        if not isinstance(t, dict):
            return ""
        try:
            token = notify.unprotect(t["data"], bool(t.get("dpapi"))).decode()
        except (KeyError, ValueError, TypeError, UnicodeDecodeError, notify.NotifyError):
            return ""
        return token if valid_token(token) else ""

    def set_token(self, token: str) -> None:
        token = token.strip()
        if not valid_token(token):
            raise DiscordError("That doesn't look like a bot token. In the Discord Developer Portal open your "
                               "app > Bot > Reset Token, then copy the long text it shows.")
        blob, dpapi = notify.protect(token.encode())
        self.data = {"v": 1, "token": {"dpapi": dpapi, "data": blob}, "app_id": app_id_from_token(token)}
        self.save()

    def forget(self) -> None:
        self.data = {}
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass

    # what setup made
    def get(self, key: str, default=None):
        return self.data.get(key, default)

    def set(self, **values) -> None:
        self.data.update(values)
        self.save()

    def channel(self, key: str) -> str:
        cid = (self.data.get("channels") or {}).get(key, "")
        return cid if isinstance(cid, str) and SNOWFLAKE.match(cid) else ""

    @property
    def ready(self) -> bool:
        return bool(self.token() and self.data.get("guild_id") and self.data.get("channels"))


# ------------------------------------------------------------------ REST
class Rest:
    """Calls Discord's API as the bot. Waits and retries when Discord says to slow down."""

    def __init__(self, token: str, opener=None, sleep=time.sleep):
        if not valid_token(token):
            raise DiscordError("No valid bot token is saved.")
        self._token = token.strip()
        self._opener = opener or notify._opener()
        self._sleep = sleep

    def call(self, method: str, path: str, body=None, auth: bool = True, raw: tuple[bytes, str] | None = None):
        """raw: (body bytes, content type) to send instead of JSON (a picture upload)."""
        if method not in ("GET", "POST", "PUT", "PATCH", "DELETE") or not _PATH.match(path) or ".." in path:
            raise DiscordError("Refused an unexpected Discord address.")
        url = API + path
        data = json.dumps(body).encode() if body is not None else None
        headers = {"User-Agent": USER_AGENT}
        if raw is not None:
            data, headers["Content-Type"] = raw
        elif data is not None:
            headers["Content-Type"] = "application/json"
        if auth:
            headers["Authorization"] = f"Bot {self._token}"
        for attempt in range(4):
            req = urllib.request.Request(url, data=data, method=method, headers=headers)
            try:
                with self._opener.open(req, timeout=TIMEOUT) as resp:
                    raw = resp.read(4_000_000)
                return json.loads(raw) if raw else None
            except urllib.error.HTTPError as exc:
                if exc.code == 429 and attempt < 3:
                    try:
                        wait = float(json.loads(exc.read(4096) or b"{}").get("retry_after", 1))
                    except (ValueError, AttributeError):
                        wait = 1.0
                    self._sleep(min(max(wait, 0.2), 15.0))
                    continue
                code = 0
                if exc.code == 403:
                    try:
                        code = int(json.loads(exc.read(4096) or b"{}").get("code", 0))
                    except (ValueError, AttributeError, TypeError):
                        code = 0
                raise _http_error(exc.code, code) from None
            except notify.NotifyError as exc:
                raise DiscordError(str(exc)) from None
            except (urllib.error.URLError, OSError, ValueError) as exc:
                reason = getattr(exc, "reason", exc)
                if "SSL" in type(reason).__name__ or "certificate" in str(reason).lower():
                    raise DiscordError("The secure connection to Discord could not be verified, so it was "
                                       "stopped.") from None
                raise DiscordError("Could not reach Discord. Check your internet connection.") from None
        raise DiscordError("Discord kept asking us to slow down; try again in a minute.", 429)

    # small helpers
    def send(self, channel_id: str, text: str) -> str:
        """Posts a message; returns its id."""
        msg = self.call("POST", f"/channels/{_id(channel_id)}/messages", message(text))
        return str((msg or {}).get("id", ""))

    def edit(self, channel_id: str, message_id: str, text: str) -> None:
        self.call("PATCH", f"/channels/{_id(channel_id)}/messages/{_id(message_id)}", message(text))

    def reply(self, interaction_id: str, interaction_token: str, text: str, private: bool = False,
              picture: bytes | None = None) -> None:
        """Answers a slash command (type 4: a message in the channel). private: only the person who
        asked sees it. picture: a PNG to attach (the /screenshot answer)."""
        if not re.match(r"^[A-Za-z0-9_\-.]{20,600}$", interaction_token or ""):
            raise DiscordError("Refused an unexpected interaction.")
        data = message(text)
        if private:
            data["flags"] = 64
        path = f"/interactions/{_id(interaction_id)}/{interaction_token}/callback"
        if picture is None:
            self.call("POST", path, {"type": 4, "data": data}, auth=False)
            return
        if len(picture) > MAX_PICTURE:
            raise DiscordError("The picture is too big to send.")
        data["attachments"] = [{"id": 0, "filename": "roblox.png"}]
        self.call("POST", path, auth=False, raw=multipart({"type": 4, "data": data}, picture, "roblox.png"))


MAX_PICTURE = 8_000_000


def multipart(payload: dict, png: bytes, filename: str) -> tuple[bytes, str]:
    """A Discord message with one PNG attached, as multipart/form-data."""
    boundary = "fischy" + base64.urlsafe_b64encode(os.urandom(12)).decode().rstrip("=")
    head = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\n"
            f"Content-Type: application/json\r\n\r\n{json.dumps(payload)}\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"files[0]\"; filename=\"{filename}\"\r\n"
            f"Content-Type: image/png\r\n\r\n").encode()
    return head + png + f"\r\n--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def message(text: str) -> dict:
    return {"content": str(text)[:MAX_LEN], "allowed_mentions": {"parse": []}}


def _id(value) -> str:
    value = str(value)
    if not SNOWFLAKE.match(value):
        raise DiscordError("Refused an unexpected Discord id.")
    return value


def _http_error(code: int, discord_code: int = 0) -> DiscordError:
    if code == 401:
        return DiscordError("Discord says the bot token is wrong or was reset. Paste the new token.", code)
    if code == 403 and discord_code == 60003:
        return DiscordError("Your server requires two-factor authentication (2FA) for moderators, so the bot can "
                            "only make channels if your own Discord account has 2FA on. Turn it on (User Settings "
                            "> My Account > Enable Authenticator App) and press Set up my server again, or turn "
                            "the requirement off (Server Settings > Safety Setup).", code)
    if code == 403:
        return DiscordError("The bot isn't allowed to do that in your server. Invite it again with the "
                            "Invite link so it gets the Manage Channels and Send Messages permissions.", code)
    if code == 404:
        return DiscordError("Discord couldn't find that server, channel or message any more.", code)
    return DiscordError(f"Discord answered with error {code}.", code)

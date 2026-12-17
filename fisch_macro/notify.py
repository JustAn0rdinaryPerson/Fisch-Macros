"""Discord alerts: posts a short message to a Discord webhook you set up yourself.

Security, in plain words:
- Only Discord webhook addresses are accepted (https://discord.com/api/webhooks/<id>/<token>),
  checked before anything is sent. Nothing else on the internet is ever contacted from here.
- HTTPS only, TLS 1.2 or newer, certificates and host names always checked (same as the updater).
  Redirects are refused, so a message can't be sent anywhere else.
- The webhook address is a secret (anyone with it can post to your channel). It is stored only on
  this PC, in the app's data folder (discord_webhook.json), never in settings.toml, so exporting or
  sharing a profile never includes it, and it is never in the code or the repository. Extra webhooks
  for single channels (Discord page) are kept the same way in discord_webhooks.json. On Windows
  it is encrypted with your Windows account (DPAPI), so another account on the PC can't read it.
- It is never written to the log; errors only say what went wrong, not the address.
- Messages hold only what the macro did (why it stopped, catches, time, fish) or which server event
  started (with the banner's text), and @mentions are switched off.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request

from fisch_macro import __version__, paths

log = logging.getLogger("fisch_macro")

WEBHOOK = re.compile(r"^https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/webhooks/(\d{5,25})/"
                     r"([A-Za-z0-9_\-]{20,120})$")
TIMEOUT = 10
MIN_GAP_S = 5.0          # never more than one message every few seconds
MAX_LEN = 1800
MAX_WAIT_S = 60.0       # how far ahead messages may queue up when they must not be dropped


class NotifyError(Exception):
    """Shown to the user as is."""


def valid(url: str) -> bool:
    return isinstance(url, str) and WEBHOOK.match(url.strip()) is not None


# ------------------------------------------------------------------ storing the address
def _file():
    return paths.data_dir() / "discord_webhook.json"


def _protect(data: bytes) -> tuple[str, bool]:
    """Encrypts with the Windows account (DPAPI) where available."""
    if sys.platform != "win32":
        return base64.b64encode(data).decode(), False
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    src = Blob(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise NotifyError("Windows couldn't encrypt the webhook address.")
    try:
        return base64.b64encode(ctypes.string_at(out.pbData, out.cbData)).decode(), True
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def _unprotect(text: str, dpapi: bool) -> bytes:
    raw = base64.b64decode(text)
    if not dpapi:
        return raw
    if sys.platform != "win32":
        raise NotifyError("This webhook address was encrypted on Windows.")
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    src = Blob(len(raw), ctypes.cast(ctypes.create_string_buffer(raw, len(raw)), ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise NotifyError("Windows couldn't decrypt the webhook address. Enter it again.")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


# Shared with the Discord bot (fisch_macro/discord/api.py), which keeps its token the same way.
protect = _protect
unprotect = _unprotect


def save_webhook(url: str) -> None:
    url = url.strip()
    if not valid(url):
        raise NotifyError("That isn't a Discord webhook address. In Discord: channel settings > Integrations > "
                          "Webhooks > Copy Webhook URL. It starts with https://discord.com/api/webhooks/.")
    blob, dpapi = _protect(url.encode())
    path = _file()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"v": 1, "dpapi": dpapi, "data": blob}), encoding="utf-8")
    tmp.replace(path)


def load_webhook() -> str:
    """The saved address, or "" if none (or it can't be read)."""
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        url = _unprotect(d["data"], bool(d.get("dpapi"))).decode()
    except (OSError, ValueError, KeyError, TypeError, NotifyError):
        return ""
    return url if valid(url) else ""


def forget_webhook() -> None:
    try:
        _file().unlink()
    except FileNotFoundError:
        pass


def masked(url: str) -> str:
    m = WEBHOOK.match(url or "")
    return f"discord.com/api/webhooks/{m.group(1)}/••••••" if m else ""


# ------------------------------------------------------------------ sending
def _ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise NotifyError("Discord answered with a redirect, so the message was not sent.")


def _opener() -> urllib.request.OpenerDirector:
    # Built by hand so only HTTPS can be used (no http:, file:, ftp: or data: handlers).
    opener = urllib.request.OpenerDirector()
    for h in (urllib.request.ProxyHandler(), urllib.request.HTTPSHandler(context=_ssl_context()), _NoRedirects(),
              urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor()):
        opener.add_handler(h)
    return opener


def payload(text: str) -> bytes:
    text = text.replace("@", "@​")[:MAX_LEN]          # no pings, even if a name has an @
    return json.dumps({"content": text, "username": "Fischy Macro",
                       "allowed_mentions": {"parse": []}}).encode()


def _call(method: str, url: str, text: str) -> bytes:
    """One request to a webhook address. Raises NotifyError with a plain reason."""
    base = url.split("?")[0].split("/messages/")[0]
    if not valid(base):
        raise NotifyError("No valid Discord webhook is set.")
    req = urllib.request.Request(url.strip(), data=payload(text), method=method, headers={
        "Content-Type": "application/json", "User-Agent": f"FischyMacro/{__version__}"})
    try:
        with _opener().open(req, timeout=TIMEOUT) as resp:
            return resp.read(65536)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 404):
            raise NotifyError("Discord says this webhook (or its message) doesn't exist any more. Make a new "
                              "webhook and enter it again.") from None
        if exc.code == 429:
            raise NotifyError("Discord asked us to slow down; the message was skipped.") from None
        raise NotifyError(f"Discord answered with error {exc.code}.") from None
    except NotifyError:
        raise
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, ssl.SSLError) or isinstance(exc, ssl.SSLError):
            raise NotifyError("The secure connection to Discord could not be verified, so it was stopped.") from None
        raise NotifyError("Could not reach Discord. Check your internet connection.") from None


def send(url: str, text: str) -> None:
    """Posts one message. Raises NotifyError with a plain reason."""
    _call("POST", url.strip(), text)


def send_kept(url: str, text: str) -> str:
    """Posts a message and returns its id, so it can be edited later (the #fish-worth total)."""
    raw = _call("POST", url.strip() + "?wait=true", text)
    try:
        mid = str(json.loads(raw).get("id", ""))
    except (ValueError, AttributeError):
        mid = ""
    return mid if re.fullmatch(r"\d{5,25}", mid) else ""


def edit(url: str, message_id: str, text: str) -> None:
    """Changes a message this webhook posted earlier."""
    if not re.fullmatch(r"\d{5,25}", str(message_id)):
        raise NotifyError("Refused an unexpected message id.")
    _call("PATCH", f"{url.strip()}/messages/{message_id}", text)


# ------------------------------------------------------------------ one webhook per channel
EVERYTHING = "all"       # the main webhook: every kind of post that has no webhook of its own


class Webhooks:
    """Webhooks for people without a bot: one for everything (EVERYTHING, which is the main webhook above)
    and extra ones per kind of post (catches, fish worth, ...). The extra ones are kept like the main one:
    on this PC only (discord_webhooks.json), encrypted with your Windows account."""

    def __init__(self, path=None):
        self.path = path or (paths.data_dir() / "discord_webhooks.json")
        self._cache: dict[str, str] | None = None

    def _read(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def all(self) -> dict[str, str]:
        if self._cache is None:
            out = {}
            for key, blob in self._read().items():
                try:
                    url = _unprotect(blob["data"], bool(blob.get("dpapi"))).decode()
                except (KeyError, ValueError, TypeError, NotifyError):
                    continue
                if valid(url) and key != EVERYTHING:
                    out[key] = url
            main = load_webhook()
            if main:
                out = {EVERYTHING: main, **out}
            self._cache = out
        return dict(self._cache)

    def get(self, key: str) -> str:
        return self.all().get(key, "")

    def set(self, key: str, url: str) -> None:
        url = url.strip()
        if key == EVERYTHING:
            save_webhook(url) if url else forget_webhook()
            self._cache = None
            return
        if url and not valid(url):
            raise NotifyError("That isn't a Discord webhook address. It starts with https://discord.com/api/webhooks/.")
        d = self._read()
        if url:
            blob, dpapi = _protect(url.encode())
            d[key] = {"dpapi": dpapi, "data": blob}
        else:
            d.pop(key, None)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        tmp.replace(self.path)
        self._cache = None


class Notifier:
    """Sends in the background so fishing never waits on the internet."""

    def __init__(self, sender=send, loader=load_webhook):
        self.sender = sender
        self.loader = loader
        self._last = 0.0
        self._lock = threading.Lock()

    def post(self, text: str, on_result=None, wait: bool = False) -> bool:
        """Starts sending; False if no webhook is set or one was sent moments ago.

        With wait=True a message that comes too soon is sent a few seconds later instead of being
        dropped (up to MAX_WAIT_S of backlog), so an event alert never gets lost behind another message.
        """
        url = self.loader()
        if not url:
            return False
        with self._lock:
            now = time.monotonic()
            slot = max(now, self._last + MIN_GAP_S)
            if slot > now and (not wait or slot - now > MAX_WAIT_S):
                return False
            self._last = slot
        delay = slot - now

        def run():
            if delay > 0:
                time.sleep(delay)
            try:
                self.sender(url, text)
                log.info("Sent the Discord alert")
                ok, msg = True, "Sent."
            except NotifyError as exc:
                log.warning("Discord alert not sent: %s", exc)
                ok, msg = False, str(exc)
            if on_result:
                on_result(ok, msg)
        threading.Thread(target=run, name="discord-alert", daemon=True).start()
        return True

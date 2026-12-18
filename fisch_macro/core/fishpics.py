"""Fish pictures for the calculators, from the official Fisch Wiki's image server.

Security: this is the only place the calculators touch the network, and it can only fetch a picture:
- HTTPS only, TLS 1.2 or newer with the certificate and host name checked, to one fixed host
  (static.wikitide.net, where fischipedia.org keeps its images), on port 443. Redirects are refused.
- The address is built here from the picture's file name in the bundled wiki data, never from a web page.
- At most 2 MB is read, and only a real PNG, JPEG, GIF or WebP picture is kept; anything else is thrown away.
- Pictures are saved in the app's data folder under a name made from a hash, so a file name can never point
  outside that folder. Nothing about you or your PC is sent: the request carries no cookies or account.
"""
from __future__ import annotations

import hashlib
import ssl
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote, urlsplit

from fisch_macro import __version__, paths

HOST = "static.wikitide.net"
BASE = f"https://{HOST}/fischwiki/"
WIDTH = 160                   # thumbnail width in pixels
LIMIT = 2 * 1024 * 1024       # bytes
TIMEOUT = 10                  # seconds
MAGIC = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a")


class PictureError(Exception):
    pass


def file_name(image: str) -> str:
    """The wiki's own spelling of a picture's file name: spaces become underscores, first letter upper case."""
    name = image.strip().replace(" ", "_")
    return name[:1].upper() + name[1:]


def urls(image: str, width: int = WIDTH) -> list[str]:
    """Where the wiki keeps a picture: a small thumbnail first, then the full picture (for tiny originals that
    have no thumbnail). MediaWiki stores each file under the first one and two hex digits of its name's MD5."""
    name = file_name(image)
    if not name or "/" in name or "\\" in name or name.startswith("."):
        return []
    digest = hashlib.md5(name.encode("utf-8")).hexdigest()
    folder = f"{digest[0]}/{digest[:2]}/"
    safe = quote(name, safe="")
    thumb = f"{BASE}thumb/{folder}{safe}/{width}px-{safe}"
    if not name.lower().endswith(".png") and not name.lower().endswith((".jpg", ".jpeg", ".gif", ".webp")):
        thumb += ".png"
    return [thumb, BASE + folder + safe]


def check_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != HOST or parts.port not in (None, 443) \
            or parts.username or parts.password:
        raise PictureError("Blocked a picture address that is not the Fisch Wiki's image server.")


def is_picture(data: bytes) -> bool:
    return data.startswith(MAGIC) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")


def _context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise PictureError("The image server tried to send us somewhere else, so it was refused.")


def _opener() -> urllib.request.OpenerDirector:
    # Built by hand so only HTTPS can be used (no http:, file:, ftp: or data: handlers).
    opener = urllib.request.OpenerDirector()
    for handler in (urllib.request.ProxyHandler(), urllib.request.HTTPSHandler(context=_context()),
                    _NoRedirects(), urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor()):
        opener.add_handler(handler)
    return opener


def download(url: str) -> bytes:
    check_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": f"FischyMacro/{__version__}", "Accept": "image/*"})
    try:
        with _opener().open(req, timeout=TIMEOUT) as resp:
            check_url(resp.geturl())
            data = resp.read(LIMIT + 1)
    except urllib.error.HTTPError as exc:
        raise PictureError(f"The image server answered with error {exc.code}.") from None
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, ssl.SSLError) or isinstance(exc, ssl.SSLError):
            raise PictureError("The secure connection to the image server could not be verified.") from None
        raise PictureError("Could not reach the Fisch Wiki's image server.") from None
    if len(data) > LIMIT:
        raise PictureError("The picture was bigger than expected, so it was refused.")
    if not is_picture(data):
        raise PictureError("The image server sent something that is not a picture, so it was refused.")
    return data


def cache_dir() -> Path:
    return paths.fish_pictures_dir()


def cached(image: str) -> Path:
    key = hashlib.sha256(file_name(image).encode("utf-8")).hexdigest()[:32]
    return cache_dir() / f"{key}.img"


def get(image: str) -> bytes:
    """A fish's picture: from the cache, or downloaded once and cached. Raises PictureError."""
    path = cached(image)
    try:
        data = path.read_bytes()
        if is_picture(data):
            return data
    except OSError:
        pass
    last: PictureError | None = None
    for url in urls(image):
        try:
            data = download(url)
        except PictureError as exc:
            last = exc
            continue
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(path)
        except OSError:
            pass
        return data
    raise last or PictureError("This fish has no picture on the wiki.")


def fetch_async(image: str, done) -> None:
    """Get a picture on a background thread, then call done(image, data or None, error text)."""
    def work():
        try:
            result = (get(image), "")
        except PictureError as exc:
            result = (None, str(exc))
        except Exception:      # never let a picture take the app down
            result = (None, "The picture could not be loaded.")
        try:
            done(image, *result)
        except RuntimeError:   # the window that asked was closed meanwhile
            pass
    threading.Thread(target=work, name="fish-picture", daemon=True).start()

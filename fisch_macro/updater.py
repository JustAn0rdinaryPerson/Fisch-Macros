"""Finds, checks and installs new versions of Fischy Macro.

This is the only part of the app that uses the internet. The rules it follows:

* It only talks to GitHub over HTTPS (TLS 1.2 or newer, certificates and host names always
  checked by Windows' trusted roots, no way to turn checking off). Every address, including
  each redirect, must be https on port 443 and one of ALLOWED_HOSTS, or the request stops.
* It only reads releases of this app's repository (REPO).
* Each release carries update.json (version, installer name, size, SHA-256) and
  update.json.sig, an Ed25519 signature made in GitHub Actions with a private key that only
  the repo owner has. The matching public key is built into the app (PUBLIC_KEY). An update
  is only offered when that signature checks out, so a changed or fake release is refused
  even if it came from GitHub.
* Downgrade protection: the signed version must be newer than the running one, and must
  match the release's tag.
* The installer is streamed into a new private folder under %APPDATA%\\FischyMacro\\updates,
  capped at the signed size, and its SHA-256 must match the signed value. It is hashed again
  right before it runs. File names come only from a strict pattern, never from the server.
* Every request has a time limit and a size limit.
* Nothing about the user is sent: only a fixed User-Agent with the app version.
* "Check for updates" can be turned off in Settings > General.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from fisch_macro import __version__, paths

REPO = "JustAn0rdinaryPerson/Fisch-Macros"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOAD_BASE = f"https://github.com/{REPO}/releases/download/"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
# github.com sends release downloads on to one of GitHub's file hosts.
ALLOWED_HOSTS = frozenset({
    "api.github.com", "github.com",
    "objects.githubusercontent.com", "release-assets.githubusercontent.com",
})
# Ed25519 public key matching the UPDATE_SIGNING_KEY secret used by the release workflow.
PUBLIC_KEY = "9SZGmCR8WW1ar0LCU14EBJ5P0/51DFqIRNJtiMzi16c="

MANIFEST_NAME = "update.json"
SIGNATURE_NAME = "update.json.sig"
APP_ID = "FischyMacro"
TIMEOUT = 20                       # seconds, for connecting and for each read
API_LIMIT = 1_000_000              # bytes
MANIFEST_LIMIT = 16_000
SIGNATURE_LIMIT = 1_000
INSTALLER_LIMIT = 400_000_000

VERSION_RE = re.compile(r"^(\d{1,4})\.(\d{1,4})\.(\d{1,7})$")
TAG_RE = re.compile(r"^v\d{1,4}\.\d{1,4}\.\d{1,7}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
CHUNK = 256 * 1024


class UpdateError(Exception):
    """Something went wrong; the message is plain language for the user."""


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    tag: str
    installer: str
    sha256: str
    size: int
    notes: str

    @property
    def installer_url(self) -> str:
        return f"{DOWNLOAD_BASE}{self.tag}/{self.installer}"

    @property
    def page_url(self) -> str:
        return f"{RELEASES_PAGE}/tag/{self.tag}"


# ------------------------------------------------------------------ versions
def parse_version(text: str) -> tuple[int, int, int]:
    m = VERSION_RE.match(text if isinstance(text, str) else "")
    if not m:
        raise UpdateError(f"Unexpected version number {text!r}.")
    return tuple(int(x) for x in m.groups())


def installer_name(version: str) -> str:
    return f"FischyMacro-Setup-{version}.exe"


def can_self_install() -> bool:
    """True when running the installed Windows app (not from source)."""
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


# ------------------------------------------------------------------- network
def check_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise UpdateError("Blocked a connection to an address that is not GitHub.")
    if parts.username or parts.password or parts.port not in (None, 443):
        raise UpdateError("Blocked a connection to an unexpected address.")


def ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()          # verifies certificates and host names
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


class _SafeRedirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            new.remove_header("Authorization")
        return new


def _opener() -> urllib.request.OpenerDirector:
    # Built by hand so only HTTPS can ever be used (no http:, file:, ftp: or data: handlers).
    opener = urllib.request.OpenerDirector()
    for handler in (urllib.request.ProxyHandler(), urllib.request.HTTPSHandler(context=ssl_context()),
                    _SafeRedirects(), urllib.request.HTTPDefaultErrorHandler(),
                    urllib.request.HTTPErrorProcessor()):
        opener.add_handler(handler)
    return opener


def _open(url: str, accept: str):
    check_url(url)
    req = urllib.request.Request(url, headers={
        "User-Agent": f"FischyMacro-Updater/{__version__}", "Accept": accept})
    try:
        resp = _opener().open(req, timeout=TIMEOUT)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("No released version was found on GitHub yet.") from None
        if exc.code in (403, 429):
            raise UpdateError("GitHub asked us to slow down. Try again in an hour.") from None
        raise UpdateError(f"GitHub answered with error {exc.code}.") from None
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, ssl.SSLError) or isinstance(exc, ssl.SSLError):
            raise UpdateError("The secure connection to GitHub could not be verified, so it was stopped.") from None
        raise UpdateError("Could not reach GitHub. Check your internet connection.") from None
    check_url(resp.geturl())
    return resp


def fetch(url: str, limit: int, accept: str = "application/octet-stream") -> bytes:
    with _open(url, accept) as resp:
        data = resp.read(limit + 1)
    if len(data) > limit:
        raise UpdateError("A file from GitHub was bigger than expected, so it was refused.")
    return data


# ---------------------------------------------------------------- signature
def verify_manifest(data: bytes, signature: bytes, public_key: str = PUBLIC_KEY) -> dict:
    """Checks update.json against its signature and returns its contents."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        sig = base64.b64decode(signature.strip(), validate=True)
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key, validate=True))
        key.verify(sig, data)
    except (InvalidSignature, ValueError):
        raise UpdateError("The update's signature did not match, so it was refused. "
                          "Nothing was downloaded or installed.") from None
    try:
        manifest = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise UpdateError("The update description could not be read.") from None
    if not isinstance(manifest, dict) or manifest.get("format") != 1 or manifest.get("app") != APP_ID \
            or manifest.get("repo") != REPO:
        raise UpdateError("The update description is not for this app.")
    version = manifest.get("version")
    parse_version(version)
    if manifest.get("installer") != installer_name(version):
        raise UpdateError("The update description names an unexpected file.")
    if not isinstance(manifest.get("sha256"), str) or not SHA256_RE.match(manifest["sha256"]):
        raise UpdateError("The update description has a bad fingerprint.")
    size = manifest.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= INSTALLER_LIMIT:
        raise UpdateError("The update description has a bad file size.")
    notes = manifest.get("notes", "")
    if not isinstance(notes, str):
        notes = ""
    manifest["notes"] = notes[:4000]
    return manifest


# -------------------------------------------------------------------- check
def check(current: str = __version__) -> UpdateInfo | None:
    """Returns the newer signed release, or None when this version is the newest."""
    try:
        release = json.loads(fetch(API_LATEST, API_LIMIT, "application/vnd.github+json").decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise UpdateError("GitHub's answer could not be read.") from None
    tag = release.get("tag_name") if isinstance(release, dict) else None
    if not isinstance(tag, str) or not TAG_RE.match(tag):
        raise UpdateError("The latest release on GitHub has an unexpected name.")
    if parse_version(tag[1:]) <= parse_version(current):
        return None
    data = fetch(f"{DOWNLOAD_BASE}{tag}/{MANIFEST_NAME}", MANIFEST_LIMIT)
    sig = fetch(f"{DOWNLOAD_BASE}{tag}/{SIGNATURE_NAME}", SIGNATURE_LIMIT)
    manifest = verify_manifest(data, sig)
    if manifest["version"] != tag[1:]:
        raise UpdateError("The release's version does not match its signed description.")
    if parse_version(manifest["version"]) <= parse_version(current):
        return None    # never go back to an older version
    return UpdateInfo(manifest["version"], tag, manifest["installer"], manifest["sha256"],
                      manifest["size"], manifest["notes"])


# ----------------------------------------------------------------- download
def updates_dir() -> Path:
    return paths.data_dir() / "updates"


def clear_downloads() -> None:
    """Deletes earlier downloads. Only touches folders this module made."""
    root = updates_dir()
    if not root.is_dir():
        return
    for child in root.iterdir():
        if child.is_dir() and not child.is_symlink() and child.name.startswith("dl-"):
            shutil.rmtree(child, ignore_errors=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def download(info: UpdateInfo, progress=None) -> Path:
    """Downloads and checks the installer. progress(done_bytes, total_bytes) is called as it goes."""
    if info.installer != installer_name(info.version):
        raise UpdateError("Unexpected installer name.")
    clear_downloads()
    root = updates_dir()
    root.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="dl-", dir=root))   # new folder only this user can use
    dest = folder / info.installer
    h = hashlib.sha256()
    done = 0
    try:
        with _open(info.installer_url, "application/octet-stream") as resp, \
                open(dest, "xb") as out:
            while True:
                block = resp.read(CHUNK)
                if not block:
                    break
                done += len(block)
                if done > info.size:
                    raise UpdateError("The download was bigger than the signed size, so it was refused.")
                h.update(block)
                out.write(block)
                if progress:
                    progress(done, info.size)
        if done != info.size or h.hexdigest() != info.sha256:
            raise UpdateError("The download's fingerprint did not match the signed one, so it was deleted.")
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return dest


def install(path: Path, info: UpdateInfo) -> None:
    """Checks the file once more and starts the installer, which closes and restarts the app."""
    if not can_self_install():
        raise UpdateError("Automatic install only works in the installed app.")
    path = Path(path)
    if path.name != info.installer or path.parent.parent != updates_dir() or path.is_symlink():
        raise UpdateError("Unexpected installer location.")
    if path.stat().st_size != info.size or sha256_file(path) != info.sha256:
        raise UpdateError("The installer changed after it was checked, so it was not run.")
    flags = 0x00000008 | 0x00000200      # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/RELAUNCH=1"],
        close_fds=True, creationflags=flags, cwd=str(path.parent),
        # Leave out PyInstaller's own variables so the new copy starts clean.
        env={k: v for k, v in os.environ.items() if not k.upper().startswith(("_MEI", "_PYI"))},
    )

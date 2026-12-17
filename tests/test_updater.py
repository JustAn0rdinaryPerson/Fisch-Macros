"""The updater only trusts signed releases from this repo, over HTTPS, from GitHub hosts."""
import base64
import hashlib
import io
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from fisch_macro import updater
from fisch_macro.updater import UpdateError

KEY = Ed25519PrivateKey.generate()
PUB = base64.b64encode(KEY.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
INSTALLER = b"MZ fake installer " * 1000


def manifest(version="0.1.50", **over):
    data = {"format": 1, "app": "FischyMacro", "repo": updater.REPO, "version": version,
            "installer": f"FischyMacro-Setup-{version}.exe", "size": len(INSTALLER),
            "sha256": hashlib.sha256(INSTALLER).hexdigest(), "notes": "Better reeling"}
    data.update(over)
    return json.dumps(data).encode()


def sign(body, key=KEY):
    return base64.b64encode(key.sign(body))


@pytest.fixture
def signed_by_test_key(monkeypatch):
    monkeypatch.setattr(updater, "PUBLIC_KEY", PUB)
    orig = updater.verify_manifest
    monkeypatch.setattr(updater, "verify_manifest", lambda d, s, public_key=PUB: orig(d, s, public_key))


def fake_github(monkeypatch, tag="v0.1.50", body=None, sig=None, installer=INSTALLER):
    body = manifest(tag[1:]) if body is None else body
    sig = sign(body) if sig is None else sig
    files = {
        updater.API_LATEST: json.dumps({"tag_name": tag}).encode(),
        f"{updater.DOWNLOAD_BASE}{tag}/update.json": body,
        f"{updater.DOWNLOAD_BASE}{tag}/update.json.sig": sig,
        f"{updater.DOWNLOAD_BASE}{tag}/FischyMacro-Setup-{tag[1:]}.exe": installer,
    }
    seen = []

    class Resp(io.BytesIO):
        def __init__(self, url):
            super().__init__(files[url])
            self.url = url

        def geturl(self):
            return self.url

    def fake_open(url, accept):
        updater.check_url(url)
        seen.append(url)
        return Resp(url)

    monkeypatch.setattr(updater, "_open", fake_open)
    return seen


def test_built_in_key_is_a_valid_ed25519_key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    Ed25519PublicKey.from_public_bytes(base64.b64decode(updater.PUBLIC_KEY, validate=True))


def test_only_https_github_addresses_are_allowed():
    for ok in ("https://api.github.com/repos/x", "https://github.com/a/b",
               "https://release-assets.githubusercontent.com/x", "https://objects.githubusercontent.com/x"):
        updater.check_url(ok)
    for bad in ("http://github.com/a", "https://evil.example/x", "https://github.com.evil.example/x",
                "https://user:pw@github.com/x", "https://github.com:8443/x", "file:///C:/Windows/calc.exe",
                "ftp://github.com/x", "https://raw.githubusercontent.com/x"):
        with pytest.raises(UpdateError):
            updater.check_url(bad)


def test_redirects_off_github_are_blocked():
    import urllib.request
    handler = updater._SafeRedirects()
    req = urllib.request.Request("https://github.com/x")
    with pytest.raises(UpdateError):
        handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example/setup.exe")
    with pytest.raises(UpdateError):
        handler.redirect_request(req, None, 302, "Found", {}, "http://objects.githubusercontent.com/x")


def test_tls_is_strict():
    import ssl
    ctx = updater.ssl_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname
    assert ctx.minimum_version >= ssl.TLSVersion.TLSv1_2


def test_opener_has_no_plain_http_or_file_handlers():
    import urllib.request
    kinds = {type(h) for h in updater._opener().handlers}
    for banned in (urllib.request.HTTPHandler, urllib.request.FileHandler, urllib.request.FTPHandler,
                   urllib.request.DataHandler):
        assert banned not in kinds


def test_signed_manifest_is_accepted():
    m = updater.verify_manifest(manifest(), sign(manifest()), PUB)
    assert m["version"] == "0.1.50"


@pytest.mark.parametrize("body,sig", [
    (manifest(), sign(manifest(), Ed25519PrivateKey.generate())),        # someone else's key
    (manifest(notes="changed"), sign(manifest())),                       # edited after signing
    (manifest(), b"not base64!"),
    (manifest(), b""),
])
def test_bad_signatures_are_refused(body, sig):
    with pytest.raises(UpdateError, match="signature"):
        updater.verify_manifest(body, sig, PUB)


@pytest.mark.parametrize("over", [
    {"app": "Other"}, {"repo": "someone/else"}, {"format": 2}, {"version": "1.0"},
    {"installer": "..\\..\\evil.exe"}, {"installer": "FischyMacro-Setup-9.9.9.exe"},
    {"sha256": "abc"}, {"size": 0}, {"size": 10**10}, {"size": True},
])
def test_signed_but_wrong_manifests_are_refused(over):
    body = manifest(**over)
    with pytest.raises(UpdateError):
        updater.verify_manifest(body, sign(body), PUB)


def test_check_finds_newer_release(monkeypatch, signed_by_test_key):
    fake_github(monkeypatch)
    info = updater.check("0.1.3")
    assert info.version == "0.1.50"
    assert info.installer_url == f"{updater.DOWNLOAD_BASE}v0.1.50/FischyMacro-Setup-0.1.50.exe"


def test_no_update_when_current_or_newer(monkeypatch, signed_by_test_key):
    seen = fake_github(monkeypatch)
    assert updater.check("0.1.50") is None
    assert updater.check("0.2.0") is None
    assert seen == [updater.API_LATEST, updater.API_LATEST]   # nothing else downloaded


def test_downgrade_with_mismatched_tag_is_refused(monkeypatch, signed_by_test_key):
    # An old, genuinely signed manifest served under a newer tag must not be accepted.
    fake_github(monkeypatch, tag="v0.1.99", body=manifest("0.1.2"))
    with pytest.raises(UpdateError):
        updater.check("0.1.10")


def test_unsigned_release_is_refused(monkeypatch, signed_by_test_key):
    fake_github(monkeypatch, sig=sign(manifest(), Ed25519PrivateKey.generate()))
    with pytest.raises(UpdateError, match="signature"):
        updater.check("0.1.3")


def test_weird_tag_is_refused(monkeypatch, signed_by_test_key):
    monkeypatch.setattr(updater, "fetch", lambda url, limit, accept="": json.dumps({"tag_name": "v1/../../x"}).encode())
    with pytest.raises(UpdateError):
        updater.check("0.1.0")


def test_download_checks_fingerprint(home, monkeypatch, signed_by_test_key):
    fake_github(monkeypatch)
    info = updater.check("0.1.3")
    path = updater.download(info)
    assert path.read_bytes() == INSTALLER
    assert path.parent.parent == updater.updates_dir()


def test_tampered_download_is_deleted(home, monkeypatch, signed_by_test_key):
    fake_github(monkeypatch, installer=INSTALLER[:-1] + b"X")
    info = updater.check("0.1.3")
    with pytest.raises(UpdateError, match="fingerprint"):
        updater.download(info)
    assert not any(updater.updates_dir().glob("dl-*/*.exe"))


def test_oversized_download_is_refused(home, monkeypatch, signed_by_test_key):
    fake_github(monkeypatch, installer=INSTALLER + b"extra")
    info = updater.check("0.1.3")
    with pytest.raises(UpdateError, match="bigger"):
        updater.download(info)


def test_install_refuses_outside_the_app(home, monkeypatch, signed_by_test_key):
    fake_github(monkeypatch)
    info = updater.check("0.1.3")
    path = updater.download(info)
    with pytest.raises(UpdateError):
        updater.install(path, info)          # tests are not the installed Windows app


def test_install_rechecks_the_file(home, monkeypatch, signed_by_test_key):
    fake_github(monkeypatch)
    info = updater.check("0.1.3")
    path = updater.download(info)
    path.write_bytes(INSTALLER[:-1] + b"X")
    monkeypatch.setattr(updater, "can_self_install", lambda: True)
    started = []
    monkeypatch.setattr(updater.subprocess, "Popen", lambda *a, **k: started.append(a))
    with pytest.raises(UpdateError, match="changed"):
        updater.install(path, info)
    assert not started


def test_update_bar_shows_available_update(home, qapp, monkeypatch, signed_by_test_key):
    from fisch_macro.ui.context import AppContext
    from fisch_macro.ui.updates import UpdateBar, UpdateManager
    ctx = AppContext()
    mgr = UpdateManager(ctx)
    bar = UpdateBar(ctx, mgr)
    assert bar.isHidden()
    info = updater.UpdateInfo("0.1.50", "v0.1.50", "FischyMacro-Setup-0.1.50.exe", "0" * 64, 1, "")
    mgr._on_checked(info, "")
    assert not bar.isHidden() and "0.1.50" in bar.text.text()
    mgr.dismiss()
    assert bar.isHidden()
    mgr.manual = False
    mgr._on_checked(None, "Could not reach GitHub.")
    assert mgr.state == "idle"           # background check failures stay quiet
    ctx.set("general.check_for_updates", False)
    assert not mgr.timer.isActive()
    ctx.shutdown()


def test_installer_replaces_old_files_and_offers_to_keep_data():
    """Updates must replace the program, not pile up copies; uninstall keeps user data by default."""
    from pathlib import Path
    iss = (Path(__file__).resolve().parent.parent / "installer" / "FischyMacro.iss").read_text(encoding="utf-8")
    assert 'Type: filesandordirs; Name: "{app}\\_internal"' in iss      # old version's files cleared
    assert "AppId={{C9C1B8A0-3659-4145-8462-525852F5FF7B}" in iss       # same app, so it updates in place
    assert "UsePreviousAppDir=no" not in iss                              # updates go to the same folder
    assert "usPostUninstall" in iss and "MB_DEFBUTTON2, IDNO" in iss      # asks, and keeps data by default
    assert '{userappdata}\\FischyMacro\\updates' in iss


def test_old_downloads_are_cleared(home):
    old = updater.updates_dir() / "dl-old"
    old.mkdir(parents=True)
    (old / "FischyMacro-Setup-0.2.1.exe").write_bytes(b"x" * 100)
    keep = updater.updates_dir() / "not-ours.txt"
    keep.write_text("x")
    updater.clear_downloads()
    assert not old.exists() and keep.exists()

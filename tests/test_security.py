"""Checks for the hardening done in the security review."""
from pathlib import Path

from fisch_macro.core.history import _cell
from fisch_macro.settings.store import PROFILE_NAME, SettingsStore

ROOT = Path(__file__).resolve().parent.parent


def test_imported_profile_names_are_cleaned(tmp_path):
    shared = tmp_path / "shared.toml"
    shared.write_text('[profiles."<img src=x>=cmd|calc"]\n[profiles."<b></b>"]\n', encoding="utf-8")
    store = SettingsStore(tmp_path / "settings.toml")
    store.load()
    added = store.import_profile(shared)
    assert added == ["img srcxcmdcalc", "bb"]
    assert all(PROFILE_NAME.match(n) for n in added)


def test_huge_import_is_refused(tmp_path):
    big = tmp_path / "big.toml"
    big.write_text("#" * 2_000_000, encoding="utf-8")
    store = SettingsStore(tmp_path / "settings.toml")
    store.load()
    try:
        store.import_profile(big)
    except ValueError as exc:
        assert "too big" in str(exc)
    else:
        raise AssertionError("expected the file to be refused")


def test_csv_cells_cannot_become_formulas():
    assert _cell("=HYPERLINK(\"x\")") == "'=HYPERLINK(\"x\")"
    assert _cell("@SUM(A1)") == "'@SUM(A1)"
    assert _cell("Rapid Rod") == "Rapid Rod"


def test_wiki_links_only_point_at_the_wiki(qapp):
    from fisch_macro.ui.widgets import safe_wiki_link
    assert safe_wiki_link("https://fischipedia.org/wiki/Rapid_Rod", "Rapid Rod").startswith('<a href="https://fischipedia.org/')
    for bad in ("file:///C:/Windows/System32/calc.exe", "https://evil.example/", 'https://fischipedia.org/wiki/x" onclick="'):
        assert "<a" not in safe_wiki_link(bad, "<b>x</b>")
    assert safe_wiki_link("file:///x", "<b>x</b>") == "&lt;b&gt;x&lt;/b&gt;"


def test_no_dangerous_calls_in_app_code():
    banned = ("eval(", "exec(", "pickle", "yaml.load", "shell=True", "os.system", "__import__", "marshal")
    for path in (ROOT / "fisch_macro").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for word in banned:
            assert word not in text.replace("app.exec(", "").replace(".exec()", ""), f"{word} in {path}"


def test_workflow_actions_are_pinned_to_commits():
    import re
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    uses = re.findall(r"uses:\s*(\S+)", workflow)
    assert uses
    for ref in uses:
        assert re.search(r"@[0-9a-f]{40}$", ref), f"{ref} is not pinned to a commit"


def test_only_the_updater_discord_and_fish_pictures_use_the_network():
    banned = ("import socket", "urllib", "requests", "http.client", "QNetwork", "websocket")
    allowed = (ROOT / "fisch_macro" / "updater.py", ROOT / "fisch_macro" / "notify.py",
               ROOT / "fisch_macro" / "discord" / "api.py", ROOT / "fisch_macro" / "discord" / "gateway.py",
               ROOT / "fisch_macro" / "core" / "fishpics.py")
    for path in (ROOT / "fisch_macro").rglob("*.py"):
        if path in allowed:
            continue
        text = path.read_text(encoding="utf-8")
        for word in banned:
            assert word not in text, f"{word} in {path}"


def test_updater_only_knows_github_https_addresses():
    import re
    text = (ROOT / "fisch_macro" / "updater.py").read_text(encoding="utf-8")
    for url in re.findall(r"[a-z]+://[^\s\"']+", text):
        assert url.startswith(("https://api.github.com/", "https://github.com/")), url
    assert "verify_mode = ssl.CERT_NONE" not in text and "_create_unverified_context" not in text


def test_release_job_is_the_only_one_that_can_write():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    import re
    assert len(re.findall(r"^\s+contents: write$", workflow, re.M)) == 1
    assert "secrets.UPDATE_SIGNING_KEY" in workflow.split("  release:")[1]
    assert "pull_request_target" not in workflow


def test_no_signing_key_in_the_repo():
    """Fails if the update signing key (or any private key) is ever committed."""
    import base64
    import re
    import subprocess
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from fisch_macro.updater import PUBLIC_KEY

    try:
        listed = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT,
                                capture_output=True, text=True, check=True).stdout.splitlines()
        files = [ROOT / f for f in listed]
    except (OSError, subprocess.CalledProcessError):
        files = [p for p in ROOT.rglob("*") if ".git" not in p.parts and ".venv" not in p.parts]
    token = re.compile(rb"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{43}=(?![A-Za-z0-9+/=])")
    for path in files:
        if not path.is_file():
            continue
        assert "SIGNING_KEY" not in path.name.upper() and not path.name.startswith("_PRIVATE"), path
        assert path.suffix.lower() not in (".pem", ".key"), path
        data = path.read_bytes()
        assert b"PRIVATE " + b"KEY-----" not in data, f"private key block in {path}"
        for match in token.findall(data):
            seed = base64.b64decode(match)
            if len(seed) != 32:
                continue
            pub = Ed25519PrivateKey.from_private_bytes(seed).public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
            assert base64.b64encode(pub).decode() != PUBLIC_KEY, f"the update signing key is in {path}"


def test_discord_alerts_only_know_discord_https_addresses():
    import re
    text = (ROOT / "fisch_macro" / "notify.py").read_text(encoding="utf-8")
    for url in re.findall(r"[a-z]+://[^\s\"'<]+", text):
        if "(?" in url:          # the address pattern itself
            continue
        assert url.startswith("https://discord.com/api/webhooks/"), url
    assert "verify_mode = ssl.CERT_NONE" not in text and "_create_unverified_context" not in text
    assert "HTTPHandler()" not in text and "FileHandler" not in text


def test_discord_bot_only_knows_discord_addresses():
    import re
    for name in ("api.py", "gateway.py"):
        text = (ROOT / "fisch_macro" / "discord" / name).read_text(encoding="utf-8")
        for url in re.findall(r"[a-z]+://[^\s\"'<,)]+", text):
            assert url.startswith(("https://discord.com/api/", "wss://gateway.discord.gg",
                                   "https://discord.com/oauth2/authorize", "https://discord.com/api/v10/")), url
        assert "verify_mode = ssl.CERT_NONE" not in text and "_create_unverified_context" not in text
        assert "check_hostname = False" not in text


def test_discord_token_never_goes_to_settings_or_log(home, caplog):
    import logging
    from fisch_macro.discord.api import Config
    token = "MTIzNDU2Nzg5MDEyMzQ1Njc4.GAbcde.ThisIsNotARealTokenJustAShapeForTests12345"
    caplog.set_level(logging.DEBUG, logger="fisch_macro")
    cfg = Config()
    cfg.set_token(token)
    assert Config().token() == token
    raw = (home / "discord_bot.json").read_text(encoding="utf-8")
    assert token not in raw and token.split(".")[2] not in raw
    for f in home.rglob("*.toml"):
        assert token not in f.read_text(encoding="utf-8")
    assert token not in caplog.text


def test_fish_pictures_only_know_the_wiki_image_server():
    import re
    text = (ROOT / "fisch_macro" / "core" / "fishpics.py").read_text(encoding="utf-8")
    assert 'HOST = "static.wikitide.net"' in text
    for url in re.findall(r"[a-z]+://[^\s\"']+", text):
        assert url.startswith("https://"), url

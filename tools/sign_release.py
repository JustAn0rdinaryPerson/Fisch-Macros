"""Writes and signs update.json for a release (run by the release job in CI).

    python -I tools/sign_release.py <installer.exe> <version> <out_dir>

Reads the Ed25519 private key (base64 of the 32-byte seed) from the UPDATE_SIGNING_KEY
environment variable and release notes from RELEASE_NOTES. Writes update.json and
update.json.sig to out_dir, then checks the signature against the public key built into
the app, so a wrong secret fails the release instead of shipping updates nobody can install.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

ROOT = Path(__file__).resolve().parent.parent


def app_constant(name: str) -> str:
    text = (ROOT / "fisch_macro" / "updater.py").read_text(encoding="utf-8")
    m = re.search(rf'^{name} = "([^"]+)"$', text, re.M)
    if not m:
        raise SystemExit(f"{name} not found in fisch_macro/updater.py")
    return m.group(1)


def main(installer: str, version: str, out_dir: str) -> None:
    if not re.fullmatch(r"\d{1,4}\.\d{1,4}\.\d{1,7}", version):
        raise SystemExit(f"bad version {version!r}")
    path = Path(installer)
    if path.name != f"FischyMacro-Setup-{version}.exe":
        raise SystemExit(f"unexpected installer name {path.name}")
    secret = os.environ.get("UPDATE_SIGNING_KEY", "").strip()
    if not secret:
        raise SystemExit("The UPDATE_SIGNING_KEY secret is not set in the repo, so the release can't be signed.")
    key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(secret, validate=True))
    public = base64.b64encode(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
    if public != app_constant("PUBLIC_KEY"):
        raise SystemExit("UPDATE_SIGNING_KEY does not match PUBLIC_KEY in fisch_macro/updater.py.")

    data = path.read_bytes()
    manifest = {
        "format": 1,
        "app": app_constant("APP_ID"),
        "repo": app_constant("REPO"),
        "version": version,
        "installer": path.name,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "notes": os.environ.get("RELEASE_NOTES", "")[:4000],
    }
    body = json.dumps(manifest, indent=1, ensure_ascii=False).encode("utf-8")
    sig = base64.b64encode(key.sign(body))
    Ed25519PublicKey.from_public_bytes(base64.b64decode(public)).verify(base64.b64decode(sig), body)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "update.json").write_bytes(body)
    (out / "update.json.sig").write_bytes(sig + b"\n")
    print(f"Signed update.json for {version}: sha256 {manifest['sha256']}, {len(data)} bytes")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])

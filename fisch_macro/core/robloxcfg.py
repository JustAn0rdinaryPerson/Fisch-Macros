"""Reads Roblox's own settings file, so the Start check can spot settings the macro needs.

Roblox keeps your in-game settings (the Esc menu ones) in
%LOCALAPPDATA%\\Roblox\\GlobalBasicSettings_13.xml. The macro only ever READS this file: it never
changes it, never sends it anywhere and keeps no copy. It is read with a plain pattern match, not
an XML parser, so nothing in the file can make the app fetch or expand anything, and a file that
is missing, too big or odd simply gives no answer.

Fisch's own settings (Camera mode, Higher brightness, Wind shake...) live on Roblox's servers, not
in this file, so those can only be listed for you to check by hand.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

FILE_NAME = "GlobalBasicSettings_13.xml"
MAX_BYTES = 1_000_000       # the real file is a few KB; anything bigger is not it
_VALUE = re.compile(r'<(bool|int|int64|float|token|string)\s+name="([A-Za-z0-9_]{1,64})">([^<]{0,200})</\1>')

# The setting behind Roblox's "UI Navigation Toggle" (Esc > Settings). When it's off, pressing
# backslash does nothing, so Navigation shake and the keyboard backup can't select the button.
UI_NAVIGATION = "UiNavigationKeyBindEnabled"


def default_path() -> Path | None:
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "Roblox" / FILE_NAME if base else None


def parse(text: str) -> dict[str, str]:
    """name -> value text for every simple setting in the file's text."""
    return {m.group(2): m.group(3).strip() for m in _VALUE.finditer(text)}


def read(path: Path | None = None) -> dict[str, str] | None:
    """Roblox's settings, or None when the file can't be found or read."""
    path = path or default_path()
    if path is None:
        return None
    try:
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            return None
        values = parse(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None
    return values or None


def flag(values: dict[str, str] | None, name: str) -> bool | None:
    """A true/false setting, or None when it isn't in the file."""
    if not values or name not in values:
        return None
    return values[name].strip().lower() == "true"

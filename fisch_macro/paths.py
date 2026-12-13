"""Where the app keeps files.

User data (settings, history, logs, debug screenshots) lives only on the
user's PC in %APPDATA%\\FischMacro, never next to the code. Tests and
portable setups can point it elsewhere with the FISCH_MACRO_HOME variable.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def resource_dir() -> Path:
    """Folder holding files shipped with the app (works inside a PyInstaller build)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "fisch_macro"
    return Path(__file__).resolve().parent


def data_dir() -> Path:
    override = os.environ.get("FISCH_MACRO_HOME")
    if override:
        path = Path(override)
    elif sys.platform == "win32":
        path = Path(os.environ.get("APPDATA", Path.home())) / "FischMacro"
    else:
        path = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "FischMacro"
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings_file() -> Path:
    return data_dir() / "settings.toml"


def history_file() -> Path:
    return data_dir() / "history.db"


def window_state_file() -> Path:
    return data_dir() / "window_state.json"


def debug_dir() -> Path:
    return data_dir() / "debug_screenshots"

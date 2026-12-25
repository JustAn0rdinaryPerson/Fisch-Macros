"""Where the app keeps files.

User data (settings, history, logs, debug screenshots) lives only on the
user's PC in %APPDATA%\\FischyMacro, never next to the code. Tests and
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
    else:
        base = Path(os.environ.get("APPDATA", Path.home())) if sys.platform == "win32" else \
            Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        path = base / "FischyMacro"
        old = base / "FischMacro"      # the folder's name before the app was renamed
        if not path.exists() and old.is_dir():
            try:
                old.rename(path)
            except OSError:
                path = old
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings_file() -> Path:
    return data_dir() / "settings.toml"


def history_file() -> Path:
    return data_dir() / "history.db"


def window_state_file() -> Path:
    return data_dir() / "window_state.json"


def learned_file() -> Path:
    """What the macro has learned about each profile's rod (see core/tuning.py)."""
    return data_dir() / "learned.json"


def terminus_file() -> Path:
    """Your best Terminus run and the last one (see core/terminus.py)."""
    return data_dir() / "terminus.json"


def bestiary_shots_dir() -> Path:
    """One picture of each Bestiary page the last scan read (core/bookscan.py)."""
    return debug_dir() / "bestiary_scan"


def debug_dir() -> Path:
    return data_dir() / "debug_screenshots"


def reports_dir() -> Path:
    """Problem reports you made to send to someone (core/report.py)."""
    return data_dir() / "problem_reports"


def app_dir() -> Path:
    """Folder the app runs from: the install folder for the installed app, else the source folder."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def uninstaller() -> Path | None:
    """The installed app's uninstaller (made by the installer), or None when running from source."""
    if not (sys.platform == "win32" and getattr(sys, "frozen", False)):
        return None
    for name in ("unins000.exe", "unins001.exe", "unins002.exe"):
        path = app_dir() / name
        if path.is_file() and not path.is_symlink():
            return path
    return None


def updates_dir() -> Path:
    """Where the updater keeps a downloaded installer until it has run (see updater.py)."""
    return data_dir() / "updates"


def logs_dir() -> Path:
    return data_dir() / "logs"


def fish_pictures_dir() -> Path:
    """Fish pictures the Calculators page downloaded from the Fisch Wiki (see core/fishpics.py)."""
    return data_dir() / "fish_pictures"


def locations() -> list[tuple[str, Path, str]]:
    """Every folder and file the app saves to, for the About page: (name, path, what it holds).
    Keep this list in step with the functions above when the app starts saving something new."""
    data = data_dir()
    return [
        ("App folder", app_dir(),
         "The program itself. Updates replace these files in place, and uninstalling removes them."),
        ("Data folder", data,
         "Everything below lives here, on this PC only. Updating or uninstalling never touches it."),
        ("Settings file", settings_file(),
         "Every profile's settings, with a note above each line. Safe to edit in Notepad."),
        ("Catch history", history_file(), "Your catches and sessions, used by the Home and Stats pages."),
        ("Learned rod data", learned_file(), "What the macro has learned about each profile's rod."),
        ("Learned boss fights", bosses_file(),
         "What the macro has learned about boss fish that attack while you reel: their attacks and warnings."),
        ("Rod power levels", power_file(),
         "The last power level seen on each rod with a Sovereign enchant, and what a catch costs it."),
        ("Window position", window_state_file(), "Where the window was and which mode it was in."),
        ("Upgrade notes", data / "migrations.json", "Which one-time setting upgrades have already run."),
        ("Discord bot", data / "discord_bot.json",
         "Your bot's token (encrypted with your Windows account) and channel ids, if you set one up."),
        ("Discord webhook", data / "discord_webhook.json",
         "Your webhook address (encrypted with your Windows account), if you set one up."),
        ("Logs", logs_dir(), "What the app did, in up to 6 files of 4 MB (about a night of fishing), plus crash.log if the app ever crashed. The oldest is replaced first."),
        ("Debug screenshots", debug_dir(),
         "Short clips of casts and reels that went wrong, Freeze screen pictures and each rod's reference shots. "
         "Cleaned up by age and size."),
        ("Problem reports", reports_dir(),
         "The files Report a problem made for you to send. Only the last 3 are kept, and nothing is uploaded."),
        ("Fish pictures", fish_pictures_dir(),
         "Pictures of fish the Calculators page showed, saved from the Fisch Wiki so they load fast next time."),
        ("Update downloads", updates_dir(),
         "A new version's installer while it installs. Deleted again once the app restarts."),
    ]


def size_of(path: Path) -> int | None:
    """Bytes used by a file or a folder (and everything in it), or None when it does not exist yet."""
    try:
        if path.is_file():
            return path.stat().st_size
        if not path.is_dir():
            return None
        total = 0
        for p in path.rglob("*"):
            try:
                if p.is_file() and not p.is_symlink():
                    total += p.stat().st_size
            except OSError:
                pass
        return total
    except OSError:
        return None


def power_file() -> Path:
    """The last known power level of each rod with a Sovereign enchant (core/power.py)."""
    return data_dir() / "power.json"


def bosses_file() -> Path:
    """What the macro has learned about boss fish that fight back during the reel (core/bosses.py)."""
    return data_dir() / "bosses.json"

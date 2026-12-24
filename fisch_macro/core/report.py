"""Report a problem: one zip file with what is needed to find out why the macro went wrong.

It is only ever saved on this PC, for you to look through and send yourself. Nothing is uploaded.

In it: a readme with the counts of each problem, clips of them (one of each problem first, until the file
would be too big to send over Discord), the end of the log and the profile's settings. Left out: anything
read off the screen as text (chat lines and player names can be in it), Discord settings and lines, your
Windows user name, profile names, and pictures of the whole window.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
import zipfile
from pathlib import Path

from fisch_macro import __version__, paths
from fisch_macro.core import clips

log = logging.getLogger("fisch_macro")

MAX_BYTES = 9_000_000       # Discord takes files up to 10 MB without Nitro
LOG_TAIL = 3_000_000        # of the log, before packing (text packs to about a tenth)
KEEP = 3                    # reports kept in the folder
GROUPS = ("rod", "casting", "shake", "reel", "learning", "skills", "bosses", "detection")   # settings that matter

STAMP = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+ [A-Z]+ ")
# Lines with text read off the screen, or about anything that isn't fishing.
PRIVATE = re.compile(r"event banner|event alert|event list|discord|webhook|catch message|bestiary scan|reads |"
                     r"profile|token|https?:|server|progress: ", re.IGNORECASE)


def clean_log(text: str) -> str:
    """The log without text read off the screen, Discord lines, profile names and your user name."""
    out, keep = [], False
    trace = False
    for line in text.splitlines():
        if STAMP.match(line):
            keep = not PRIVATE.search(line)
            trace = False
        elif line.startswith("Traceback (most recent call last)"):
            trace = keep
        elif not trace:
            continue            # the rest of a message with line breaks in it: screen text
        if keep:
            out.append(line)
    return _no_user("\n".join(out)) + "\n"


def _no_user(text: str) -> str:
    home = str(Path.home())
    for path in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
        if len(path) > 3:
            text = re.sub(re.escape(path), "<your folder>", text, flags=re.IGNORECASE)
    text = re.sub(r"(?i)([\\/]+users[\\/]+)[^\\/\s\"']+", r"\1<you>", text)
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    if len(user) >= 3:
        text = re.sub(rf"(?i)\b{re.escape(user)}\b", "<you>", text)
    return text


def _log_text() -> str:
    path = paths.logs_dir() / "fisch_macro.log"
    try:
        with path.open("rb") as f:
            f.seek(max(0, path.stat().st_size - LOG_TAIL))
            return clean_log(f.read().decode("utf-8", "replace"))
    except OSError:
        return ""


def _pick(rows: list[dict]) -> list[dict]:
    """The clips to send, in order: the newest of every problem, then the second newest of each..."""
    out: list[dict] = []
    for turn in range(clips.KEEP):
        for r in rows:
            if turn < len(r["clips"]):
                out.append(r["clips"][turn])
    return out


def readme(rows: list[dict]) -> str:
    lines = [f"Parallax problem report, version {__version__}", time.strftime("Made %Y-%m-%d %H:%M"), "",
             "What went wrong since this version was installed:"]
    for r in rows:
        lines.append(f"- {r['rod'] or 'no rod picked'}: {r['problem']}, {r['count']} of {r['of']} {r['kind']}s")
        lines += [f"    e.g. {c['text']} ({c['folder']})" for c in r["clips"][:1]]
    if not rows:
        lines.append("- nothing recorded yet")
    lines += ["", "In each clip's folder: overview.jpg (start here), clip.avi (every frame, with what the macro",
              "read and pressed below it) and frames.json (the same as numbers).", "",
              "Left out: text read off the screen, Discord, your Windows user name, profile names and pictures of the",
              "whole window. Clips do show a small part of the game, so look through them before you send this."]
    return "\n".join(lines) + "\n"


def make(settings: dict) -> Path:
    """Writes the report and returns its path. settings: the active profile's values by group."""
    folder = paths.reports_dir()
    folder.mkdir(parents=True, exist_ok=True)
    rows = clips.summary()
    path = folder / f"parallax-report-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    part = path.with_suffix(".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("readme.txt", _no_user(readme(rows)))
        z.writestr("log.txt", _log_text())
        z.writestr("settings.json", _no_user(json.dumps({g: settings[g] for g in GROUPS if g in settings}, indent=1,
                                                        default=str)))
        used = sum(i.compress_size for i in z.infolist())
        for c in _pick(rows):
            src = clips.folder() / c["folder"]
            files = [src / n for n in ("overview.jpg", "clip.avi", "frames.json")]
            try:
                if (src / "whole-window").exists():     # shows the whole window: chat and names
                    files = files[2:]
                size = sum(f.stat().st_size for f in files)
                if used + size > MAX_BYTES:
                    continue
                for f in files:
                    z.write(f, f"clips/{c['folder']}/{f.name}",
                            zipfile.ZIP_DEFLATED if f.suffix == ".json" else zipfile.ZIP_STORED)
                used += size
            except OSError as exc:
                log.debug("Left a clip out of the report: %s", exc)
    part.replace(path)
    for old in sorted(folder.glob("parallax-report-*.zip"))[:-KEEP]:
        try:
            old.unlink()
        except OSError:
            pass
    log.info("Made a problem report: %s", path.name)
    return path

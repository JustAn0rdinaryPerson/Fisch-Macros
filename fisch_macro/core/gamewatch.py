"""Notices when Roblox closes, crashes or loses its connection while the macro runs.

Two signs, both only looked at, never changed:
- The Roblox window: gone for two checks in a row means Roblox was closed or crashed.
- Roblox's own log file (%LOCALAPPDATA%\\Roblox\\logs\\..._Player_..._last.log), which Roblox writes
  on your PC. When the game server drops you (kicked, lost connection, server shut down) it writes
  a disconnect line. Only the part written since the session started is read, a little at a time,
  and only searched for those lines: nothing is kept, copied or sent anywhere.

A teleport inside Fisch also disconnects and then joins again, so a disconnect only counts once no
"Joining game" line follows it for a short while.
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Callable

CHECK_EVERY_S = 5.0
WINDOW_GONE_CHECKS = 2          # Roblox window missing this many checks in a row: closed or crashed
REJOIN_GRACE_S = 25.0           # a disconnect followed by a join within this long is a teleport
MAX_READ = 256 * 1024           # read at most this much new log per check

DISCONNECT = re.compile(r"Client:Disconnect|Disconnection Notification|Lost connection|"
                        r"Sending disconnect with reason|You were kicked", re.IGNORECASE)
JOINING = re.compile(r"! Joining game|Joining game '", re.IGNORECASE)


def logs_dir() -> Path | None:
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "Roblox" / "logs" if base else None


def newest_log(folder: Path | None) -> Path | None:
    """The Roblox player's current log file (not the crash handler's), or None."""
    if folder is None:
        return None
    try:
        logs = [p for p in folder.glob("*_Player_*_last.log") if "CrashHandler" not in p.name and p.is_file()]
    except OSError:
        return None
    if not logs:
        return None
    try:
        return max(logs, key=lambda p: p.stat().st_mtime)
    except OSError:
        return None


class LogTail:
    """Reads only what a log file gained since the last read."""

    def __init__(self, path: Path | None):
        self.path = path
        self.offset = 0
        self._rest = ""
        if path is not None:
            try:
                self.offset = path.stat().st_size       # start from now: older lines don't count
            except OSError:
                self.path = None

    def new_lines(self) -> list[str]:
        if self.path is None:
            return []
        try:
            size = self.path.stat().st_size
            if size < self.offset:                       # the file started over
                self.offset, self._rest = 0, ""
            if size == self.offset:
                return []
            with open(self.path, "rb") as f:
                f.seek(self.offset)
                data = f.read(MAX_READ)
        except OSError:
            return []
        self.offset += len(data)
        text = self._rest + data.decode("utf-8", errors="replace")
        lines = text.split("\n")
        self._rest = lines.pop()[-2000:]                 # an unfinished line waits for the next read
        return [line.rstrip("\r") for line in lines]    # Windows line endings


class GameWatch:
    """poll() returns why fishing must stop ("" while all is well). Cheap enough to call every
    second: it only looks every CHECK_EVERY_S."""

    def __init__(self, find_window: Callable[[], object], log_folder: Path | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.find_window = find_window
        self.clock = clock
        self.tail = LogTail(newest_log(log_folder if log_folder is not None else logs_dir()))
        self._next = 0.0
        self._missing = 0
        self._dropped_at: float | None = None

    def poll(self) -> str:
        now = self.clock()
        if now < self._next:
            return ""
        self._next = now + CHECK_EVERY_S
        if self.find_window():
            self._missing = 0
        else:
            self._missing += 1
            if self._missing >= WINDOW_GONE_CHECKS:
                return "Roblox closed or crashed"
        for line in self.tail.new_lines():
            if DISCONNECT.search(line):
                if self._dropped_at is None:
                    self._dropped_at = now
            elif JOINING.search(line):
                self._dropped_at = None                  # a teleport: joined again
        if self._dropped_at is not None and now - self._dropped_at >= REJOIN_GRACE_S:
            return "Roblox lost its connection to the game (disconnected or kicked)"
        return ""

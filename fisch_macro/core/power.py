"""The power level of a rod with a Sovereign enchant: reading its bar, and what is known per rod.

A rod enchanted with a Sovereign Relic shows a purple bar just above the hotbar while it is in your
hand, with "96.7% Power" written in the middle. The bar is filled from the left and the empty part
is nearly black, with a thin purple outline all round. Fishing drains it and enchant relics refill it (see core/refill.py).

The bar's own length gives the number, made exact by the writing when the Windows text reader (on your
PC) can read it. At first and whenever the bar jumps, the word Power must be read there or the same bar
seen twice in a row, so a purple scene isn't taken for it. The bar sits at the same height as the reel's progress bar, so it is only read when no reel is up.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from fisch_macro.core import invui

log = logging.getLogger("fisch_macro")

# At 1920 x 1080, counted from the area's own left edge (invui.AREAS["power"]).
BAR_X, BAR_W = 719, 481
TEXT = (0.38, 0.62)             # the writing covers this part of the bar
RELIC_GAINS = {"enchant": 5.0, "exalted": 10.0}      # what one relic adds, in percent
RIGHT_LINE = 0.995              # past this is the bar's own outline, purple even when that end is empty
STEADY_DROP = 3.0               # a bigger change than this since the last reading needs the word Power

_NUMBER = re.compile(r"(\d{1,3}(?:[.,]\d)?)")
_POWER = re.compile(r"p[o0]w[e3]r", re.IGNORECASE)


@dataclass(frozen=True)
class Reading:
    power: float                # percent, 0 to 100
    named: bool                 # the word Power was read on it


def fill(img: np.ndarray, scale: float = 1.0) -> float | None:
    """How full the bar in a picture of invui.AREAS["power"] is (0 to 1), or None if there is no bar."""
    if img is None or img.size == 0:
        return None
    px = np.ascontiguousarray(img[:, :, :3]).astype(np.int16)
    b, g, r = px[:, :, 0], px[:, :, 1], px[:, :, 2]
    x0 = (BAR_X - invui.AREAS["power"][0][0]) * scale
    width = BAR_W * scale
    at = (np.arange(px.shape[1]) - x0) / width               # 0 at the bar's left end, 1 at its right
    red = 110 + 87 * np.clip(at, 0, 1)                       # it goes from blue-violet to pink-violet
    purple = (b >= 210) & (g >= 80) & (g <= 155) & (np.abs(r - red) <= 38) & (b - g >= 85)
    dark = px.max(axis=2) <= 110
    inside = (at >= 0.012) & (at <= 0.985)
    first = (at >= 0.004) & (at <= 0.02)
    rows = purple[:, first].mean(axis=1) >= 0.7
    best, start = None, None
    for y in range(len(rows) + 1):
        if y < len(rows) and rows[y]:
            start = y if start is None else start
        elif start is not None:
            if best is None or y - start > best[1] - best[0]:
                best = (start, y)
            start = None
    if best is None or best[1] - best[0] < 4 * scale:
        return 0.0 if _empty(purple, dark, at, inside, scale) else None
    if best[1] - best[0] > 16 * scale:
        return None                                          # a purple scene is not a thin line
    y0, y1 = best
    left = (at >= -0.02) & (at <= -0.012)
    if purple[y0:y1, left].mean() > 0.3:
        return None                                          # it goes on past the bar's left end
    # Keep off the soft top and bottom edges.
    trim = 1 if y1 - y0 > 5 else 0
    col_p = purple[y0 + trim:y1 - trim].mean(axis=0) >= 0.6
    col_d = dark[y0 + trim:y1 - trim].mean(axis=0) >= 0.6
    full = np.flatnonzero(col_p & (at >= 0) & (at <= RIGHT_LINE))
    if not len(full):
        return None
    end = float(at[full[-1]])
    if TEXT[0] - 0.02 <= end <= TEXT[1]:
        # Under the writing only specks of the bar show, between the letters: the last of them is nearest its end.
        inner = purple[y0 + 2 * trim:y1 - 2 * trim]
        specks = np.flatnonzero((inner.sum(axis=0) >= 2 * scale) & (at > end) & (at <= TEXT[1] + 0.01))
        if len(specks):
            end = float(at[specks[-1]])
    text = (at > TEXT[0]) & (at < TEXT[1])
    before, after = inside & ~text & (at < end - 0.008), inside & ~text & (at > end + 0.012)
    if before.any() and col_p[before].mean() < 0.9:
        return None
    if after.any() and col_d[after].mean() < 0.85:
        return None
    return 1.0 if end >= RIGHT_LINE - 0.003 else max(0.0, end)


def _empty(purple, dark, at, inside, scale: float) -> bool:
    """A drained bar: only its outline is left, two thin purple lines with nearly black between them."""
    look = inside & ((at < TEXT[0]) | (at > TEXT[1]))
    lines = np.flatnonzero(purple[:, look].mean(axis=1) >= 0.9)
    if len(lines) < 2 or not 5 * scale <= lines[-1] - lines[0] <= 16 * scale:
        return False
    middle = dark[lines[0] + 1:lines[-1]][:, look].mean(axis=1) >= 0.85
    return bool(middle.sum() >= 4 * scale)


def parse(text: str) -> tuple[bool, list[float]]:
    """(the word Power is there, the numbers that could be the percentage)."""
    m = _POWER.search(text or "")
    if not m:
        return False, []
    numbers = [float(n.replace(",", ".")) for n in _NUMBER.findall(text[:m.start()])]
    return True, [n for n in numbers if 0 <= n <= 100]


def agreeing(length: float, text: str | None) -> list[float]:
    """The numbers written on the bar that fit how long it looks."""
    seen = 100 * length
    # Where the writing covers the bar its end can't be seen well: it can look up to 9% shorter than it is.
    more = 10 if TEXT[0] - 0.02 <= length <= TEXT[1] + 0.02 else 2.5
    return [n for n in parse(text or "")[1] if -2.5 <= n - seen <= more]


def combine(length: float | None, text: str | None) -> Reading | None:
    """One reading from the bar's length and the writing on it. The writing is exact but can be
    misread, so its number only counts when the bar agrees. text None: the writing wasn't read."""
    named = parse(text or "")[0]
    if length is None:
        return None
    seen = 100 * length
    near = agreeing(length, text)
    value = min(near, key=lambda n: abs(n - seen)) if near else seen
    return Reading(round(value, 1), named)


def writing(img: np.ndarray, scale: float) -> np.ndarray:
    """The middle of the bar, where the writing is, without the lines of text above and below it."""
    import cv2
    ax, ay = invui.AREAS["power"][0][:2]
    x0, x1 = BAR_X + BAR_W * 0.33 - ax, BAR_X + BAR_W * 0.67 - ax
    part = img[round((977 - ay) * scale):round((998 - ay) * scale), round(x0 * scale):round(x1 * scale), :3]
    part = cv2.resize(np.ascontiguousarray(part), None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    return cv2.copyMakeBorder(part, 20, 20, 20, 20, cv2.BORDER_REPLICATE)


def clear_writing(img: np.ndarray, scale: float) -> np.ndarray:
    """The same writing as black on white. The letters are nearly white and the bar purple, so they differ
    most in green; what shows above and below the bar is left out."""
    import cv2
    ax, ay = invui.AREAS["power"][0][:2]
    x0, x1 = BAR_X + BAR_W * 0.38 - ax, BAR_X + BAR_W * 0.62 - ax
    part = img[round((982 - ay) * scale):round((993 - ay) * scale), round(x0 * scale):round(x1 * scale), 1]
    part = cv2.resize(np.ascontiguousarray(part), None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC).astype(np.float32)
    gray = (255 - np.clip((part - 135) * (255 / 40), 0, 255)).astype(np.uint8)
    gray = cv2.copyMakeBorder(gray, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


class Watcher:
    """Reads the bar between catches. grab(rect) -> picture, text(picture) -> what is written on it
    or None when there is no text reader, window() -> the game window or None."""

    def __init__(self, grab, text, window):
        self.grab, self.text, self.window = grab, text, window
        self.last: float | None = None          # the last sure reading
        self._maybe: float | None = None        # seen once, without the word Power to check it

    def length(self) -> float | None:
        """How full the bar on screen looks (0 to 1), or None: a quick look that doesn't read the writing."""
        win = self.window()
        return fill(self.grab(invui.area("power", win)), win[3] / invui.BASE_H) if win else None

    def read(self) -> Reading | None:
        """The power level now, or None if there's no bar."""
        win = self.window()
        if not win:
            return None
        scale = win[3] / invui.BASE_H
        img = self.grab(invui.area("power", win))
        length = fill(img, scale)
        if length is None:
            self._maybe = None
            return None
        text = self.text(writing(img, scale))
        if text is not None and not agreeing(length, text):
            clear = self.text(clear_writing(img, scale))
            if agreeing(length, clear) or not parse(text)[0]:
                text = clear or text
        r = combine(length, text)
        log.debug("Power bar: %.1f%% long, the writing reads %r", 100 * length, text)
        steady = self.last is not None and self.last - STEADY_DROP <= r.power <= self.last + 0.6
        if r.named or steady:
            self.last, self._maybe = r.power, None
            return r
        # The word couldn't be read: the same bar twice in a row will do to show the level (a refill
        # still needs the word, see LiveEngine._refill_if_low).
        again, self._maybe = self._maybe, r.power
        if again is not None and abs(again - r.power) <= STEADY_DROP:
            self.last = r.power
            return r
        return None


FULL = 99.95                 # a reading this high is a full bar


def relics_for(power: float, gain: float = 5.0) -> int:
    """How many relics fill the bar to 100%, at least one. The last one may add less than it could."""
    return max(1, math.ceil((100 - power - 0.05) / gain))


class PowerBook:
    """The last known power of each rod and what a catch costs it, kept in power.json on your PC."""

    KEEP = 200                                   # catches the cost per catch looks back on

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        self.rods: dict[str, dict] = {}
        try:
            raw = json.loads(path.read_text("utf-8"))
            for name, e in (raw.get("rods") or {}).items():
                self.rods[str(name)[:80]] = {k: float(e.get(k, 0) or 0) for k in ("power", "at", "drop", "catches")}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            log.warning("Could not read the saved rod power levels: %s", exc)

    def record(self, rod: str, power: float, catches: int | None = None, now: float | None = None) -> None:
        """A reading for a rod. catches: fish caught since the reading before it in this session,
        None when that isn't known (the first one), so nothing is learned about the cost."""
        with self.lock:
            e = self.rods.setdefault(rod[:80], {"power": power, "at": 0.0, "drop": 0.0, "catches": 0.0})
            drop = e["power"] - power
            if catches and drop >= 0:            # it went up: refilled, so that says nothing about the cost
                e["drop"] += drop
                e["catches"] += catches
                if e["catches"] > self.KEEP:
                    e["drop"], e["catches"] = e["drop"] / 2, e["catches"] / 2
            e["power"], e["at"] = power, time.time() if now is None else now
            data = json.dumps({"rods": self.rods}, indent=1)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(data, "utf-8")
            os.replace(tmp, self.path)
        except OSError as exc:
            log.warning("Could not save the rod power levels: %s", exc)

    def get(self, rod: str) -> dict | None:
        return self.rods.get(rod[:80])

    def per_catch(self, rod: str) -> float | None:
        """Percent of power one catch costs, once enough was seen to tell."""
        e = self.get(rod)
        if not e or e["catches"] < 5 or e["drop"] <= 0:
            return None
        return e["drop"] / e["catches"]

    def catches_left(self, rod: str, down_to: float = 0.0) -> int | None:
        cost, e = self.per_catch(rod), self.get(rod)
        return None if cost is None else max(0, int((e["power"] - down_to) / cost))

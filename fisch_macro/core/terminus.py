"""The Terminus challenge: 25 boss fish reeled one after the other, with no casting in between.

You use the Terminus item yourself; about a second after each boss the next one's reel comes up by itself.
The engine's Terminus run (live_engine._terminus) only ever reels. This module knows the rest:

- the bosses in order, and which one is on by the red bar at the top of the screen ("7 / 25"): how far it
  is filled is the boss's number, so no writing has to be read,
- readers for what the last bosses do to the reel, which the usual readers can't see through:
  a whirlpool over the bar (Veiled Charybdis), sand over everything (Photic Terrosunder), a bar glowing pink
  or green (Styx Angler, Olympian Devil), and a black screen with only thin outlines left (Skolopendra).

The bar is found by what is NOT the empty track. The track's own look is learned during the run from the
frames the usual readers read well (EmptyTrack); it hides the scene on most rods, so it hardly changes.

Measured on two players' videos of full runs and on the macro's own first run (lost at boss 3), at 1920x1080.
All sizes are 1080p px and scaled.
"""
from __future__ import annotations

import json
import logging
import math
import time
from collections import deque
from dataclasses import dataclass, replace
from pathlib import Path

import cv2
import numpy as np

from fisch_macro.core.skills import View, _runs, clear_of
from fisch_macro.core.terminusbosses import PROFILES, Profile
from fisch_macro.core.vision import ReelReading, Track

log = logging.getLogger("fisch_macro")

BOSSES = (
    "Frostwyrm", "Livyatan", "Scylla", "Plesiosaur", "Colossal Ethereal Dragon", "Ancient Goldwraith", "Bloop Fish",
    "Wyvern", "Ancestral Pliosaur", "Elder Mossjaw", "Awakened Omnithal", "Profane Leviathan", "Colossus Reef Titan",
    "Ancient Kraken", "Skeletal Leviathan", "Ancestral Abaia", "Veiled Charybdis", "Photic Terrosunder",
    "Tidecrasher Archon", "Helios Sunray", "Kerauno Wyrm", "Legionnaire Lamprey", "Styx Angler", "Skolopendra",
    "Olympian Devil")
COUNT = len(BOSSES)
CHARYBDIS = 17


def boss_name(n: int | None) -> str:
    return BOSSES[n - 1] if n and 1 <= n <= COUNT else ""


# ------------------------------------------------------------------ which boss is on
COUNTER_X = (540, 1380)          # the counter's bar on screen, left and right end
COUNTER_Y = (150, 215)           # ... and the rows it is looked for in
COUNTER_PLAY = 20                # px its ends may be off (it isn't the same size on every screen)


def read_counter(img: np.ndarray, scale: float = 1.0) -> int | None:
    """The boss's number by the red bar at the top of the whole game window, or None while it isn't there.
    The bar shows for a second or two as a boss arrives and then fades."""
    h, w = img.shape[:2]
    pad = 40
    x0 = int(round(w / 2 + (COUNTER_X[0] - pad - 960) * scale))
    x1 = int(round(w / 2 + (COUNTER_X[1] + pad - 960) * scale))
    y0, y1 = int(COUNTER_Y[0] * scale), int(COUNTER_Y[1] * scale)
    if x0 < 0 or x1 > w or y1 > h:
        return None
    part = cv2.resize(img[y0:y1, x0:x1, :3], (COUNTER_X[1] - COUNTER_X[0] + 2 * pad, COUNTER_Y[1] - COUNTER_Y[0]),
                      interpolation=cv2.INTER_AREA).astype(np.int16)
    b, g, r = part[..., 0], part[..., 1], part[..., 2]
    # Its red has as much blue as green in it, also while it fades. An orange scene behind it (lava, crystals)
    # is just as red but has hardly any blue, and would run into it.
    red = (r > 140) & (r - g > 100) & (r - b > 90) & (b >= g - 6)
    wide = COUNTER_X[1] - COUNTER_X[0]
    lengths = []
    for row in range(red.shape[0]):
        for a, z in _runs(red[row]):
            if abs(a - pad) <= COUNTER_PLAY and z - a >= 0.6 * wide / COUNT:
                lengths.append((row, a, z))
                break
    if not 12 <= len(lengths) <= 34 or lengths[-1][0] - lengths[0][0] + 1 > len(lengths) + 3:
        return None                     # not a bar's height: something red in the scene
    left = float(np.median([a for _r, a, _z in lengths]))
    ends = np.array([z for _r, _a, z in lengths], float)
    end = float(np.median(ends))
    if np.mean(np.abs(ends - end) <= 4) < 0.7:
        return None                     # its end isn't straight
    # The far end is where the near one is, mirrored: a smaller window draws the whole bar smaller.
    full = wide - 2 * (left - pad)
    n = (end - left) / full * COUNT
    near = int(round(n))
    return near if 1 <= near <= COUNT and abs(n - near) <= 0.3 else None


def challenge_result(img: np.ndarray, scale: float = 1.0) -> str:
    """"done" or "lost" by the words in the lower middle of the whole game window, "Terminus Challenge
    Complete!" in green or "Terminus Challenge Failed." in crimson, or "" while neither is there."""
    h, w = img.shape[:2]
    part = img[int(h * 0.77):int(h * 0.84), int(w * 0.34):int(w * 0.67), :3].astype(np.int16)
    b, g, r = part[..., 0], part[..., 1], part[..., 2]
    if _words((g > 110) & (g - r > 50) & (g - b > 30), scale):
        return "done"
    return "lost" if _words((r > 150) & (r - g > 100) & (r - b > 60) & (b - g > 20), scale) else ""


def _words(color: np.ndarray, scale: float) -> bool:
    rows, cols = color.sum(axis=1) >= 20 * scale, color.any(axis=0)
    # Writing: a few rows high, and as wide as the words. Something green in the scene fills more or less.
    return bool(8 * scale <= rows.sum() <= 40 * scale and 220 * scale <= cols.sum() <= 520 * scale)


# ------------------------------------------------------------------ the empty track, and the bar on it
ROWS = (7, 25)               # the track's rows that are looked at (y from its top)
SAMPLES = 24                 # empty tracks kept
SEEN_MIN = 4                 # a column must have been seen empty this often
STEADY = 9.0                 # ... and look the same every time, give or take this: else the scene shines through
OFF_TRACK = 16.0             # this far from the empty track's color: something is there
HALF_BAR = 0.49              # how much of the bar Photic Terrosunder leaves
BAR_MIN = 34                 # px: the narrowest bar the pink glow leaves
FISH_HALF = 14


def _line(view: View) -> np.ndarray:
    half = view.half
    return np.median(view.part(-half, half, *ROWS).astype(np.float32), axis=0)


class EmptyTrack:
    """How the track looks without a bar on it, learned over the run."""

    def __init__(self):
        self._kept: deque[np.ndarray] = deque(maxlen=SAMPLES)
        self._look: np.ndarray | None = None
        self._stale = False

    def learn(self, view: View, fish: float, left: float, right: float) -> None:
        """A frame that was read well. Positions in track shares."""
        col = _line(view)
        n = len(col)
        if self._kept and len(self._kept[0]) != n:
            self._kept.clear()
        for a, z in ((left * n - 10, right * n + 10), (fish * n - FISH_HALF, fish * n + FISH_HALF)):
            col[max(0, int(a)):max(0, int(z))] = np.nan
        self._kept.append(col)
        self._stale = True

    def look(self) -> np.ndarray | None:
        """The color of every column of the empty track, or None while it isn't known well enough."""
        if self._stale:
            self._stale = False
            every = np.stack(self._kept)
            seen = (~np.isnan(every[..., 0])).sum(axis=0) >= SEEN_MIN
            self._look = None
            if seen.mean() >= 0.9:
                mid = np.nanmedian(np.where(seen[None, :, None], every, 0), axis=0)
                spread = np.nanmedian(np.abs(np.where(seen[None, :, None], every, 0) - mid).max(axis=2), axis=0)
                if np.median(spread) <= STEADY:
                    mid[~seen] = np.median(mid[seen], axis=0)
                    self._look = mid
        return self._look


def whirlpools(view: View) -> list[tuple[float, float]]:
    """The bright blue whirlpools on the track, as (left, right) track shares."""
    half = view.half
    part = view.part(-half, half, -14, 46).astype(np.int16)
    b, g, r = part[..., 0], part[..., 1], part[..., 2]
    bright = ((b > 200) & (g > 130) & (b - r > 60)).sum(axis=0) >= 14
    return [(a / (2 * half), z / (2 * half)) for a, z in _bridged(_runs(bright), 14) if 36 <= z - a <= 130]


def swords(view: View) -> list[float]:
    """The red swords standing on the track (track shares): thin upright red lines over its whole height. Once
    one tilts it has struck."""
    half = view.half
    part = view.part(-half, half, 4, 27).astype(np.int16)
    b, g, r = part[..., 0], part[..., 1], part[..., 2]
    red = _runs(((r - g > 40) & (r - b > 10)).mean(axis=0) >= 0.8)
    out = []
    for i, (a, z) in enumerate(red):
        # Next to more red it is the edge of something wide (the glow where a spear struck).
        alone = (i == 0 or a - red[i - 1][1] > 16) and (i + 1 == len(red) or red[i + 1][0] - z > 16)
        if 3 <= z - a <= 9 and alone and a > 14 and z < 2 * half - 14:
            out.append((a + z) / (4 * half))
    return out


# ------------------------------------------------------------------ where the Olympus bosses will strike
# What marks the place on the track, and how long after the mark first shows the attack lands there
# (measured frame by frame on a video of a full run).
MARKS_S = {"trident": 1.5, "spear": 1.5, "lightning": 1.4, "beam": 1.1, "harp": 1.0}
MARK_SEEN_S = {"lightning": 0.25}        # ... seen this long: the bar flashes in the same color when it is hit
# What being hit costs, as a share of all progress. Seen on video, only a few hits each; the trident is a guess.
HEAVY = {"harp": 0.18, "lightning": 0.12, "beam": 0.08, "trident": 0.08}
OUTSIDE_COST = 0.12          # ... and what each second with the fish outside the bar costs
MARK_MAX = 0.26              # wider than this (track shares) it is no mark: the bar flashing, a wave, a rod's own look
MARK_MIN = 0.018
BEAM_W = (92, 124)           # the two purple lines of a beam to come are this far apart, px at 1080p
MARK_PUSH = 1.3              # how hard the bar can be pushed, track widths/s2: how long getting away takes
MARK_SPARE_S = 0.3           # ... and this much longer, for frames and clicks that come late
HARP_ROWS = (-640, -430)     # where a harp hangs before it falls, rows from the track's top
HARP_W = (130, 270)          # its width, px at 1080p
HARP_HALF = 0.062            # it lands on this much of the track to each side of its middle
MARK_EARLY_S = 1.0           # the bar goes out of the way this long before the attack lands
MARK_AFTER_S = 0.25          # ... and stays away this long after


def marks(view: View, kinds: tuple[str, ...]) -> list[tuple[str, float, float]]:
    """The places marked for an attack now: (attack, from, to), track shares."""
    half = view.half
    row = view.part(-half, half, 6, 25).astype(np.float32).mean(axis=0)
    b, g, r = row[:, 0], row[:, 1], row[:, 2]
    looks = {
        "trident": (g - r > 20) & (b > 140) & (b - g > 40),                            # blue
        "spear": (r > 140) & (r - g > 55) & (r - b > 35) & (g > 65),                   # orange
        "lightning": (np.abs(r - g) < 22) & (b - r < 48) & (r > 68),                   # grey-yellow
    }
    least = {"lightning": 0.08}
    n, out = len(row), []
    for kind in kinds:
        if kind == "beam":
            out += [(kind, max(0.0, a / n), min(1.0, z / n)) for a, z in _beams(view)]
            continue
        if kind not in looks:
            continue                                           # a harp shows far above: see harp()
        for a, z in _bridged(_runs(looks[kind]), 14):          # the fish line can cross it
            if least.get(kind, MARK_MIN) * n <= z - a <= MARK_MAX * n and a > 8 and z < n - 8:
                out.append((kind, a / n, z / n))
    return out


def _beams(view: View) -> list[tuple[int, int]]:
    """Two thin purple lines, straight up from the track to the top of the screen: a beam will fill the
    space between them. In px from the track's left end; it can reach a little past the ends."""
    out = 40
    half = view.half + out
    votes = np.zeros(2 * half, np.float32)
    bands = [(y, y + 14) for y in range(-200, -20, 18)]
    for y0, y1 in bands:
        band = view.part(-half, half, y0, y1).astype(np.float32).mean(axis=0)
        purple = band[:, 0] - band[:, 1]                       # blue over green
        smooth = np.convolve(np.pad(purple, 3, "edge"), np.full(7, 1 / 7), "valid")
        # A line is more purple than what is 12 px to both its sides.
        side = np.maximum(np.roll(smooth, 12), np.roll(smooth, -12))
        line = (smooth - side > 7) & (band[:, 0] > 70)
        votes += np.convolve(line, np.ones(5), "same") > 0
    lines = [(a + z) // 2 - out for a, z in _runs(votes >= 0.6 * len(bands)) if z - a <= 24 and a > 14 and z < 2 * half - 14]
    return [(a, z) for i, a in enumerate(lines) for z in lines[i + 1:] if BEAM_W[0] <= z - a <= BEAM_W[1]]


def harp(view: View) -> tuple[float, float] | None:
    """Where the harp hanging far above the reel will land (track shares), or None. `view` must reach up to it."""
    out, step = 120, 8
    half = view.half + out
    part = view.part(-half, half, *HARP_ROWS)[step // 2::step, step // 2::step].astype(np.float32)
    b, g, r = part[..., 0], part[..., 1], part[..., 2]
    gold = (r >= 150) & (r <= 223) & (g > 0.54 * r) & (g < 0.8 * r) & (b < 95)
    count = gold.sum(axis=0)
    runs = _bridged(_runs(count >= 2), 9)                      # something of the scene can be behind it
    runs = [(a, z) for a, z in runs if HARP_W[0] <= (z - a) * step <= HARP_W[1] and count[a:z].sum() >= 60]
    if len(runs) != 1:
        return None
    middle = ((runs[0][0] + runs[0][1]) / 2 * step - out) / (2 * view.half)
    return max(0.0, middle - HARP_HALF), min(1.0, middle + HARP_HALF)


def _bridged(runs: list[tuple[int, int]], gap: int) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for a, z in runs:
        if out and a - out[-1][1] <= gap:
            out[-1] = (out[-1][0], z)
        else:
            out.append((a, z))
    return out


def find_fish(view: View, pools: list[tuple[float, float]] = ()) -> float | None:
    """The fish line as the darkest thin line on the track, for a rod with a dark one, however pale sand
    makes it: it must stand out from both its sides more than anything else on the track does."""
    half = view.half
    light = []
    for y0, y1 in ((4, 11), (11, 19), (19, 27)):
        row = view.part(-half, half, y0, y1).astype(np.float32).mean(axis=(0, 2))
        core = np.convolve(row, np.full(7, 1 / 7), "same")
        side = np.minimum(np.roll(core, 13), np.roll(core, -13))
        light.append(side - core)
    dip = np.sort(np.stack(light), axis=0)[1]
    dip[:20] = dip[-20:] = 0
    for a, z in pools:                   # a whirlpool's bright edges have dark ones beside them
        dip[max(0, int(a * 2 * half) - 24):int(z * 2 * half) + 24] = 0
    i = int(np.argmax(dip))
    rest = np.delete(dip, np.arange(max(0, i - 22), min(len(dip), i + 23)))
    return i / (2 * half) if dip[i] >= 7 and dip[i] >= 1.6 * max(1.0, float(rest.max())) else None


def find_bar(view: View, empty: np.ndarray, width: float | None, last: float | None = None,
             pools: list[tuple[float, float]] = (), full: float | None = None,
             fish: float | None = None, bitten: bool = True) -> tuple[float, float, str] | None:
    """(left, right, how) of the bar in track shares: the stretch that isn't the empty track, whatever color
    it has. `width`, `last`: how wide it just was and where its middle was. `full`: its usual width.
    bitten: it may be bitten in half under sand."""
    n = 2 * view.half
    if len(empty) != n:
        return None
    more = _line(view) - empty
    off = np.abs(more).max(axis=1)
    if np.median(np.sort(off)[:n // 5]) > OFF_TRACK * 0.7:
        return _through_sand(more, n, width, full if bitten else None, last, fish)      # not even the emptiest fifth looks like the track
    hidden = np.zeros(n, bool)
    for a, z in pools:
        hidden[max(0, int(a * n) - 26):int(z * n) + 26] = True
    there = off > OFF_TRACK
    there[hidden] = False
    # Over the fish line (it is as dark as an empty track here and there), and over a whirlpool with the
    # bar on both its sides.
    runs: list[tuple[int, int]] = []
    for a, z in _runs(there):
        if z - a < 5:
            continue
        if runs:
            gap = np.arange(runs[-1][1], a)
            if len(gap) <= 16 or hidden[gap].mean() > 0.8:
                runs[-1] = (runs[-1][0], z)
                continue
        runs.append((a, z))
    best = None
    for a, z in runs:
        # The glow around a pink or green bar fades out: its end is where half the color is gone.
        level = float(np.percentile(np.where(hidden[a:z], np.nan, off[a:z])[~hidden[a:z]], 60)) if (~hidden[a:z]).any() else 0
        core = [r for r in _runs((off[a:z] > max(OFF_TRACK, min(level, 90) * 0.55)) | hidden[a:z]) if r[1] - r[0] >= 5]
        if core:
            a, z = a + core[0][0], a + core[-1][1]
        w = z - a
        cut_l, cut_r = bool(a > 0 and hidden[a - 1]), bool(z < n and hidden[z])
        if width and w < 0.92 * width * n and (cut_l or cut_r) and not (cut_l and cut_r):
            a, z = (z - width * n, z) if cut_l else (a, a + width * n)
        elif cut_l and cut_r:
            continue
        if w < BAR_MIN:
            continue
        score = min(w, (width or 1) * n * 1.1) - (0 if last is None else abs((a + z) / 2 - last * n) * 0.5)
        if best is None or score > best[0]:
            best = score, max(0.0, a / n), min(1.0, z / n)
    return None if best is None else (best[1], best[2], "color")


def _through_sand(more: np.ndarray, n: int, width: float | None, full: float | None, last: float | None,
                  fish: float | None):
    """The bar when something pale lies over the whole track: it still makes a step up at its left end and
    one down at its right end, a bar's width apart. Photic Terrosunder also bites the bar in half."""
    light = more.mean(axis=1)
    if fish is not None:                 # the dark fish line makes steps of its own
        a, z = max(1, int(fish * n) - FISH_HALF), min(n - 1, int(fish * n) + FISH_HALF)
        light[a:z] = np.linspace(light[max(0, a - 6):a].mean(), light[z:z + 6].mean(), z - a)
    found = []
    for share, needs in ((width, 1.0), (full and full * HALF_BAR, 1.7)):
        if share and not any(abs(share - f[3]) < 0.03 for f in found):
            hit = _steps(light, n, int(round(share * n)), last)
            if hit is not None:
                found.append((hit[0] / needs, hit[1] / n, hit[2] / n, share))
    if not found:
        return None
    _score, a, z, _share = max(found)
    return a, z, "sand"


def _steps(light: np.ndarray, n: int, w: int, last: float | None) -> tuple[float, int, int] | None:
    """(how clear it is, left, right) of a bar w px wide."""
    if not BAR_MIN <= w < n - 20:
        return None
    total = np.concatenate([[0.0], np.cumsum(light)])
    k = 22

    def mean(a, z):
        a, z = np.clip(a, 0, n), np.clip(z, 0, n)
        return (total[z] - total[a]) / np.maximum(z - a, 1)
    at = np.arange(0, n - w + 1)
    up = mean(at + 5, at + 5 + k) - mean(at - 3 - k, at - 3)
    down = mean(at + w - 5 - k, at + w - 5) - mean(at + w + 3, at + w + 3 + k)
    score = np.minimum(up, down) + 0.5 * (up + down)
    first, end = at < 12, at + w > n - 12            # against an end of the track only one step is left
    score[first], score[end] = 1.5 * down[first], 1.5 * up[end]
    if last is not None:
        score = score - np.abs(at + w / 2 - last * n) * 0.04
    i = int(np.argmax(score))
    far = np.delete(score, np.arange(max(0, i - 30), min(len(score), i + 31)))
    if score[i] < 6 or (far.size and score[i] < 1.35 * far.max()):
        return None
    return float(score[i]), i, i + w


# ------------------------------------------------------------------ Skolopendra's black screen
DARK_MEAN = 26               # the reel's surroundings are this black at most (the red half left out)
OUTLINE = (-8, 39)           # the bar's outline, a little taller than the track's


@dataclass(frozen=True)
class Blackout:
    left: float | None       # the bar's outline, track shares; None: not seen
    right: float | None
    red: int                 # -1: the left half glows red, 1: the right half, 0: neither


def read_blackout(view: View, width: float | None) -> Blackout | None:
    """The reel while the screen is black, or None when it isn't."""
    half = view.half
    pad = 50
    part = view.part(-half - pad, half + pad, -30, 62).astype(np.float32)
    blue_green = part[..., :2].max(axis=2)
    if np.percentile(blue_green, 85) > DARK_MEAN or np.median(blue_green) > DARK_MEAN * 0.6:
        return None
    glow = [float(np.median(p[..., 2])) for p in (part[:, :120], part[:, -120:])]
    red = 0 if max(glow) < 25 or abs(glow[0] - glow[1]) < 15 else (-1 if glow[0] > glow[1] else 1)
    light = part.max(axis=2)
    # Thin upright lines, lighter than their sides or (on red) darker, over the bar's whole height.
    side = (np.roll(light, 5, axis=1) + np.roll(light, -5, axis=1)) / 2
    line = np.abs(light - side)
    line[:, :6] = line[:, -6:] = 0
    y0, y1 = OUTLINE[0] + 30, OUTLINE[1] + 30
    tall = np.maximum.reduce([np.roll(line, k, axis=1) for k in (-1, 0, 1)])
    # The rows only the bar's outline reaches, above and below the track's.
    top = tall[y0:y0 + 6].max(axis=0)
    low = tall[y1 - 6:y1 + 1].max(axis=0)
    inside = np.percentile(tall[y0 + 8:y1 - 8], 25, axis=0)
    score = np.minimum(inside, np.minimum(top, low) * 1.5)
    ends = []
    left_over = score.copy()
    while len(ends) < 4 and left_over.max() >= 9:
        x = int(np.argmax(left_over))
        ends.append(x)
        left_over[max(0, x - 10):x + 11] = 0
    # An end is the left one when the outline's top and bottom go on to its right.
    across = np.abs(light - (np.roll(light, 5, axis=0) + np.roll(light, -5, axis=0)) / 2)
    edge = np.minimum(across[y0 - 4:y0 + 5].max(axis=0), across[y1 - 5:y1 + 5].max(axis=0))
    n = 2 * half
    lefts, rights = [], []
    for x in ends:
        after, before = np.median(edge[x + 6:x + 34]) if x + 34 < len(edge) else 0, np.median(edge[max(0, x - 34):max(1, x - 6)])
        (lefts if after > before else rights).append((float(score[x]), (x - pad) / n))
    best = None
    for sa, a in lefts:
        for sz, z in rights:
            if 0.08 <= z - a <= 0.95 and (best is None or sa + sz > best[0]) \
                    and (width is None or abs(z - a - width) < 0.06):
                best = sa + sz, a, z
    if best is not None:
        return Blackout(best[1], best[2], red)
    if width:
        for some, k in ((lefts, 0), (rights, 1)):
            if some:
                x = max(some)[1]
                if min(abs(x), abs(x - 1)) < 0.015:
                    continue             # that is the track's own end
                a = x if k == 0 else x - width
                if -0.05 <= a and a + width <= 1.05:
                    return Blackout(a, a + width, red)
    return Blackout(None, None, red)


def dark_target(red: int, half: float) -> float:
    """Where the bar's middle belongs on the black screen: on the black half, else in the middle, from
    where both halves are near."""
    return 0.5 if red == 0 else max(half, 0.24) if red > 0 else min(1 - half, 0.76)


# ------------------------------------------------------------------ Veiled Charybdis's second meter
METER = (-206, 208, 92, 100)     # left, right (from the reel's middle), top, bottom (from the track's top)
METER_HIGH, METER_LOW = 0.7, 0.4  # back off the fish above this, until it is down to that


def read_meter(view: View) -> float | None:
    """How full the pink meter right under the progress bar is, or None when there isn't one."""
    x0, x1, y0, y1 = METER
    part = view.part(x0 + 4, x1 - 4, y0 + 1, y1 - 1).astype(np.float32).mean(axis=0)
    b, g, r = part[:, 0], part[:, 1], part[:, 2]
    pink = (r > 125) & (np.maximum(b, r) - g > 70)
    if (pink & (b > 110))[:8].mean() < 0.7:
        return None
    n = len(pink)
    end = next((a for a, z in _runs(~pink) if z - a >= 6), n)
    rest = part[end + 6:].max(axis=1)
    if len(rest) > 20 and np.median(rest) > 125:
        return None                      # no dark empty part: just a pink scene
    return end / n


# ------------------------------------------------------------------ Bloop Fish's break meter
BLOOP = 7
BREAK_ROWS = (41, 45)        # the thin strip right under the bar, rows from the track's top
BREAK_LOW = 0.10             # it is about to run out
DIP_COST = 0.10              # this much progress is given up to refill it ...
DIP_S = 1.5                  # ... in no more than this long
DIP_FROM, DIP_TO = 0.30, 0.85    # only with this much progress: less can't be spared, more is nearly caught
DIP_CALM_S = 4.0             # not this soon after a jump in progress, which drains it for a while
DIP_WORKED = 0.05            # it refilled at least this much ...
DIP_WAIT_S = 3.0             # ... within this long after the dip, or that dip failed
DIP_FAILS = 2                # this many failed in a row: the strip must be read wrong, no more in this reel
BREAK_DROP = 0.12            # its running out takes 40% of the progress, far more than a fish outside does
LOCK_S = 3.0                 # after it ran out the clicks do nothing for this long


def read_break(view: View, left: float, right: float) -> float | None:
    """How full the red strip under the bar is (it is as wide as the bar and moves with it), or None when no
    red is seen at its left end. left, right: the bar, track shares."""
    half = view.track.width / view.scale / 2
    x0, x1 = (int(round((2 * v - 1) * half)) for v in (left, right))
    if x1 - x0 < 40:
        return None
    part = view.part(x0, x1, *BREAK_ROWS).astype(np.float32).mean(axis=0)
    b, g, r = part[:, 0], part[:, 1], part[:, 2]
    red = (r >= 170) & (r - g >= 90) & (r - b >= 90)
    runs = _bridged(_runs(red), 14)              # the fish line hides a little of it
    if not runs or runs[0][0] > 10:
        return None
    beside = view.part(x0 - 14, x0 - 6, *BREAK_ROWS).astype(np.float32).mean(axis=(0, 1))
    if np.abs(part[runs[0][0]:runs[0][0] + 6].mean(axis=0) - beside).max() < 25:
        return None                              # the same red goes on beside the bar: a red scene
    return min(1.0, runs[0][1] / len(red))


# ------------------------------------------------------------------ Skeletal Leviathan's red progress
PROGRESS = (-209, 209, 71, 75)   # the progress bar: left, right (from the reel's middle), rows (from the track's top)


def read_red(view: View) -> tuple[bool, float | None]:
    """(is the progress bar dark red, how full it is or None). It turns red while its progress runs backwards."""
    x0, x1, y0, y1 = PROGRESS
    part = view.part(x0, x1, y0, y1).astype(np.float32).mean(axis=0)
    b, _g, r = part[5:25].mean(axis=0)
    if not (r - b > 20 and r < 130 and _g < 60):
        return False, None
    # Full on the left, empty on the right: the clearest step between two even stretches.
    light, k, n = part.max(axis=1), 12, len(part)
    total = np.concatenate([[0.0], np.cumsum(light)])
    at = np.arange(k, n - k)
    step = np.abs((total[at] - total[at - k]) - (total[at + k] - total[at])) / k
    i = int(np.argmax(step))
    return True, float(at[i] / n) if step[i] >= RED_STEP else None


RED_STEP = 8.0


# ------------------------------------------------------------------ a bar that was thrown aside
GRIP_LOOK_S = 0.22           # the bar's path is judged over this long ...
GRIP_FRAMES = 4              # ... and at least this many readings
GRIP_AGAINST = 0.35          # speeding up against the button at least this much (track widths/s2; it does 1.3 with it)
GRIP_END = 0.02              # this near an end of the track the bar rests on it
GRIP_STILL = 0.012           # it moved no further than this: it is stuck there


class Grip:
    """Does the bar still answer the button? A boss that throws it aside (Ancient Kraken, Ancestral Abaia) also
    decides for the button, and the game goes on with that until the button changes again: one that already is
    the way the macro wants it does nothing. So then the button has to be clicked once more."""

    def __init__(self):
        self._path: deque[tuple[float, float, bool]] = deque()     # (time, bar's middle, at an end)
        self.clicks = 0

    def lost(self, now: float, left: float, right: float, held: bool, changed_at: float, delay: float) -> bool:
        """left, right: the bar as read in this frame, track shares. held: the button pushes it right, since
        `changed_at`. True: click again now. delay: how long the bar takes to answer."""
        self._path.append((now, (left + right) / 2, left <= GRIP_END or right >= 1 - GRIP_END))
        while now - self._path[0][0] > GRIP_LOOK_S + 0.1:
            self._path.popleft()
        run = [p for p in self._path if p[0] > changed_at + delay]
        if len(run) < GRIP_FRAMES or run[-1][0] - run[0][0] < 0.7 * GRIP_LOOK_S:
            return False
        run = [p for p in run if now - p[0] <= GRIP_LOOK_S]
        xs = [p[1] for p in run]
        if all(p[2] for p in run):
            stuck = max(xs) - min(xs) <= GRIP_STILL and (left <= GRIP_END) == held
        elif any(p[2] for p in run):
            return False                     # it bounced off the end: that turns it around as well
        else:
            pull = 2 * np.polyfit([p[0] - now for p in run], xs, 2)[0] if len(run) >= GRIP_FRAMES else 0.0
            stuck = pull < -GRIP_AGAINST if held else pull > GRIP_AGAINST
        self.clicks += stuck
        return bool(stuck)


# ------------------------------------------------------------------ one run through the challenge
COUNTER_LOOKS_S = 3.5        # the counter is looked for this long into a reel
AGAIN_S = 0.08               # ... this often
READINGS = 2                 # the counter is believed once it reads the same this often in a row
SLIDE_S = 0.8                # a new reel slides into its place for about 0.5 s; not waited for longer than this
GONE_S = 0.6                 # a reel not seen for this long is over ...
GONE_SAND_S = 2.5            # ... or this long when sand hid it
DARK_BLIND_S = 1.5           # a black screen without any outline for this long isn't Skolopendra's
SAME_REEL_S = 0.75           # a reel back this soon after it was last seen is the same boss's (the next takes 1 s)
FLASH_S = 0.35               # the hotbar must be back this long: it can flash up in the middle of a reel
HOTBAR_END_S = 1.5           # the hotbar is back this long and no reel: the challenge is over
NEXT_BOSS_S = 30.0           # no next boss for this long: it is over, whatever is on screen
TIMEOUT_S = 240.0            # the longest one boss may take
HIT_DROP = 0.035             # this much progress gone ...
HIT_S = 0.3                  # ... within this long is an attack
HIT_APART_S = 0.8            # what goes on dropping for this long is still the same one
PULSE_RISE = 0.1             # this much more progress within a second is a dragon's pulse
CALM = 0.3                   # brake this early on the way to the fish: more clicks, but the bar swings past it less
#                              (simulated on 11 recorded reels: 5% of the time off the fish instead of 6.5%)
SLOWED_ROOM = 0.35           # how far off the bar's middle the fish may be while the bar is slowed (share of half)
SWORD_HALF = 0.013           # a sword's reach to each side, track shares
SWORD_FRAMES = 2             # it is believed once it was seen this often
AWAY = 0.03                  # share of the track the fish must be inside the bar by while dodging


class Run:
    """What is known about the run so far: which boss is on, how the empty track looks, what the current boss
    is doing to the reel."""

    def __init__(self):
        self.boss: int | None = None
        self.sure = False                    # its number was read, not counted on
        self.restarted = False               # the counter went back to the first boss: the run was lost
        self.lost_at: int | None = None
        self.reels = 0
        self.caught_last = False
        self.empty = EmptyTrack()
        self.full: float | None = None       # the bar's usual width, track shares
        self._widths: deque[float] = deque(maxlen=60)
        self._ended_at: float | None = None
        self._end_boss: int | None = None    # the boss that reel was
        self.reel_boss: int | None = None    # the boss of the reel on screen, or of the last one
        self.reel_sure = False               # ... and its number was read
        self._read = (0, 0)
        self.dips = 0                        # times the fish was let out to refill Bloop Fish's meter
        self.begin()

    def begin(self) -> None:
        self.width: float | None = self.full
        self.closing = False                 # its progress is full: what comes next is the next boss's
        self.late = False                    # too late in it for its own number to show: that is the next one's too
        self.dark: Blackout | None = None
        self.pools: list[tuple[float, float]] = []
        self.meter: float | None = None
        self.how = ""                        # how the last frame was read ("" by the usual readers)
        self.seen_how: dict[str, int] = {}
        self._dark_seen = 0.0
        self._backing_off = self._meter_seen = False
        self._frames = 0
        self.progress: float | None = None
        self.hits = 0                        # attacks that took progress
        self.grip = Grip()
        self._threw_at = -math.inf           # the bar last went against the button
        self.leaving = False         # on its way off a marked spot: no time for calm steering
        self.dodged = 0                      # attacks the bar was kept off
        self._fills: deque[tuple[float, float]] = deque()
        self._hit_at = self._pulse_at = -math.inf
        self._drop: float | None = None      # a drop's new level, not yet read a second time
        self._swords: list[list] = []        # [where, frames seen, last seen, dodged]
        self._marks: list[list] = []         # [attack, from, to, first seen, last seen, frames seen, dodged]
        self.marked: dict[str, int] = {}     # how often each attack's mark was seen
        self.dips_failed = 0                 # dips in a row that did not refill Bloop Fish's meter
        self.breaking: float | None = None   # how full Bloop Fish's meter is
        self._breaks: deque[float] = deque(maxlen=5)
        self._broke_at = -math.inf           # it ran out
        self._dip_level = 0.0
        self._jump_at = -math.inf            # progress last jumped up
        self._dip: tuple[float, float] | None = None     # (since when, progress then)
        self._dip_check: tuple[float, float] | None = None   # (dip over at, the meter's level before it)

    # -------------------------------------------------------------- which boss
    @property
    def name(self) -> str:
        return boss_name(self.boss)

    def note_counter(self, n: int | None) -> bool:
        """A reading of the counter; believed once it is the same twice in a row. True: news."""
        if n is None:
            return False
        self._read = (n, self._read[1] + 1 if n == self._read[0] else 1)
        if self._read[1] < READINGS or (n == self.boss and self.sure):
            return False
        if self.boss is not None and n < self.boss:
            if n == 1 and self.sure and self.boss > 2:
                self.restarted, self.lost_at = True, self.boss
                return True
            if self.sure or n < self.boss - 1:
                return False                 # it only counts up: a misread
        self.boss, self.sure = n, True
        if not (self.closing or self.late):
            self.reel_boss, self.reel_sure = n, True
        return True

    def reel_begins(self, now: float) -> None:
        self.begin()
        if self._ended_at is not None and now - self._ended_at >= SAME_REEL_S:
            if self.boss is not None and self.boss == self._end_boss:     # else the counter told already
                self.boss, self.sure = min(COUNT, self.boss + 1), False
            self.reels += 1
        elif self._ended_at is None:
            self.reels += 1
        self._ended_at = None
        self.reel_boss, self.reel_sure = self.boss, self.sure

    def reel_ends(self, seen: float, caught: bool) -> None:
        """seen: when the reel was last on screen."""
        self._ended_at, self._end_boss, self.caught_last = seen, self.reel_boss, caught

    # -------------------------------------------------------------- what this boss does
    @property
    def profile(self) -> Profile | None:
        """What the boss on the line does, or None while its number isn't known."""
        return PROFILES.get(self.reel_boss or 0)

    def _may(self, what: str) -> bool:
        """Can this boss do that to the reel? Any may while its number was not read."""
        return not self.reel_sure or self.profile is None or bool(getattr(self.profile, what))

    def note_progress(self, now: float, progress: float) -> None:
        """Every progress reading of the reel: tells when an attack took some of it."""
        fills = self._fills
        self.progress = progress
        while fills and now - fills[0][0] > 1.0:
            fills.popleft()
        top = max((p for t, p in fills if now - t <= HIT_S), default=progress)
        if top - progress < HIT_DROP:
            self._drop = None
        elif self._drop is None:
            self._drop = progress                # one reading may be wrong: the next one tells
        elif now - self._hit_at >= HIT_APART_S:
            self._hit_at, self.hits = now, self.hits + 1
            if self.breaking is not None and self.breaking <= BREAK_LOW and top - progress >= BREAK_DROP:
                self._broke_at, self._dip = now, None
                log.info("Bloop Fish: its meter ran out, progress %.2f to %.2f", top, progress)
        if fills and progress - min(p for _t, p in fills) >= PULSE_RISE and fills[-1][1] < progress:
            self._pulse_at = now
        if fills and progress - min(p for _t, p in fills) >= 0.05:
            self._jump_at = now
        fills.append((now, progress))

    def slowed(self, now: float) -> float | None:
        """How fast the clicks move the bar while the boss has slowed it (a share of the usual), else None."""
        p = self.profile
        if p is None:
            return None
        if p.small_slow and self.full and self.width and self.width < (1 + p.bar) / 2 * self.full:
            return p.small_slow
        return p.slow if p.slow and now - self._hit_at <= p.slow_s else None

    def locked(self, now: float) -> bool:
        """Bloop Fish's meter ran out: the bar was thrown aside and the clicks do nothing for a moment."""
        return now - self._broke_at <= LOCK_S

    def regrip(self, now: float, left: float, right: float, held: bool, changed_at: float, delay: float) -> bool:
        """Did this boss take the bar out of the button's hands, so that it must be clicked again? See Grip."""
        if not self._may("throws") or not self.grip.lost(now, left, right, held, changed_at, delay):
            return False
        if now - self._threw_at > 1.0:
            log.debug("The bar goes against the button: clicking again (bar %.2f-%.2f, button %s)",
                      left, right, "held" if held else "let go")
        self._threw_at = now
        return True

    def thrown(self, now: float) -> bool:
        """The bar went against the button a moment ago."""
        return now - self._threw_at <= 0.5

    def _dipping(self, now: float) -> bool:
        """Should the fish be let out of the bar for a moment, to refill Bloop Fish's meter? Giving up progress
        is what refills it (confirmed by a player)."""
        if self.reel_boss != BLOOP or not self.reel_sure:
            return False
        if self._dip is not None:
            since, level = self._dip
            if now - since < DIP_S and self.progress is not None and level - self.progress < DIP_COST:
                return True
            self._dip, self._dip_check = None, (now, self._dip_level)
            log.debug("Bloop Fish: fish back into the bar, progress %.2f after %.1f s", self.progress or 0, now - since)
            return False
        if self._dip_check is not None:
            over, level = self._dip_check
            if self.breaking is not None and self.breaking - level >= DIP_WORKED:
                self.dips_failed, self._dip_check = 0, None
            elif now - over > DIP_WAIT_S:
                self.dips_failed, self._dip_check = self.dips_failed + 1, None
            else:
                return False
            log.info("Bloop Fish: letting the fish out %s its meter (%.2f, was %.2f)",
                     "did not refill" if self.dips_failed else "refilled", self.breaking or 0, level)
        if self.dips_failed >= DIP_FAILS or self.breaking is None or self.breaking > BREAK_LOW or self.progress is None:
            return False
        if not DIP_FROM <= self.progress <= DIP_TO or now - self._jump_at < DIP_CALM_S or now - self._hit_at < DIP_CALM_S:
            return False
        self._dip, self._dip_level, self.dips = (now, self.progress), self.breaking, self.dips + 1
        log.info("Bloop Fish: its meter is at %.2f, letting the fish out for a moment (progress %.2f)",
                 self.breaking, self.progress)
        return True

    def pulsing(self, now: float) -> bool:
        """Progress just shot up and will be taken away again: full isn't caught yet."""
        p = self.profile
        return p is not None and self.reel_sure and now - self._pulse_at <= p.pulse_s

    def widths(self) -> tuple[float, ...]:
        """The bar's sizes this boss makes, track shares: read like that, they are real."""
        p = self.profile
        return () if p is None or not self.full or p.bar >= 0.95 else (self.full, self.full * p.bar)

    def warned_by(self) -> set[str] | None:
        """The bosses whose learned warnings count now. None: any, its number isn't known."""
        return None if self.profile is None or not self.reel_sure else {boss_name(n) for n in self.profile.warnings}

    def _room(self, half: float, now: float) -> float:
        """How far the bar's middle may go off the fish so that the fish stays in the bar if the boss
        strikes now."""
        p = self.profile
        if p is None:
            return 1.0
        if self.slowed(now) is not None:
            return SLOWED_ROOM * half
        coming = p.bar < 1 and now - self._hit_at >= p.rest_s and (self.progress is None or self.progress >= p.above - 0.05)
        if not coming or not self.full:
            return 1.0
        return max(0.0, min(half, self.full / 2 * p.bar) - AWAY)

    def _note_swords(self, view: View, now: float) -> None:
        for x in swords(view):
            old = next((s for s in self._swords if abs(s[0] - x) < 0.01), None)
            if old is None:
                self._swords.append([x, 1, now, False])
            else:
                old[1], old[2] = old[1] + 1, now
        # The bar's edge or the fish line can hide one for a moment.
        self._swords = [s for s in self._swords if now - s[2] <= 0.12]

    @property
    def looks_up(self) -> bool:
        """Does this boss show something far above the reel?"""
        return self.reel_sure and self.profile is not None and "harp" in self.profile.marks

    def look_up(self, tall: np.ndarray, track: Track, scale: float, now: float) -> None:
        """`tall` reaches further up than what read() gets; `track`: where the track is in it."""
        at = harp(View(tall, track, scale))
        self._note_marks([] if at is None else [("harp", *at)], now)

    def _due(self, now: float) -> list[list]:
        """The attacks that will land in a moment, by their marks."""
        return [m for m in self._marks if m[5] >= SWORD_FRAMES and m[4] - m[3] >= MARK_SEEN_S.get(m[0], 0.0)
                and now - m[3] >= MARKS_S[m[0]] - MARK_EARLY_S]

    @staticmethod
    def _worth_it(mark: list, spot: float, fish: float, half: float) -> bool:
        """Does being hit cost more than leaving the fish for as long as getting to `spot` and back takes?"""
        beyond = max(0.0, abs(spot - fish) - half)
        return OUTSIDE_COST * (MARK_AFTER_S + 0.1 + 2 * math.sqrt(2 * beyond / MARK_PUSH)) < HEAVY[mark[0]]

    def _note_marks(self, seen: list[tuple[str, float, float]], now: float) -> None:
        for kind, a, z in seen:
            old = next((m for m in self._marks if m[0] == kind and a < m[2] + 0.01 and z > m[1] - 0.01
                        and now - m[3] <= MARKS_S[kind]), None)
            if old is None:
                self._marks.append([kind, a, z, now, now, 1, False])
                continue
            old[1], old[2], old[4], old[5] = min(old[1], a), max(old[2], z), now, old[5] + 1
            if old[5] == SWORD_FRAMES:
                self.marked[kind] = self.marked.get(kind, 0) + 1
        # The marks fade before the attack lands: they are remembered until it has. One frame alone is a glitch.
        self._marks = [m for m in self._marks if now - m[3] <= MARKS_S[m[0]] + MARK_AFTER_S
                       and (m[5] >= SWORD_FRAMES or now - m[4] <= 0.2)]

    # -------------------------------------------------------------- reading
    def read(self, img: np.ndarray, track: Track, scale: float, r: ReelReading | None, now: float,
             last_bar: float | None = None) -> ReelReading | None:
        """The usual readers' reading `r` of this frame, or a better one when a boss's effect hid the reel from
        them. `track`: where the track is. last_bar: the bar's middle, in the picture's px."""
        self._frames += 1
        if self.closing:
            # Caught: soon there is no reel, and the readers below would make one out of the bare scene.
            self.how, self.dark, self.pools = "", None, []
            return r
        view = View(img, track, scale)
        tw = max(1.0, track.width)
        self.how, was_dark = "", self.dark
        self.dark = read_blackout(view, self._outline()) if self._may("dark") else None
        if self.dark is not None:
            if was_dark is None or self.dark.left is not None or self.dark.red:
                self._dark_seen = now
            if now - self._dark_seen > DARK_BLIND_S:
                self.dark = None
                return None
            self._note("black screen")
            at = dark_target(self.dark.red, (self.full or 0.4) / 2)
            ends = (None, None) if self.dark.left is None else \
                (int(round(track.left + max(0.0, self.dark.left) * tw)), int(round(track.left + min(1.0, self.dark.right) * tw)))
            return ReelReading(track, track.left + at * tw, *ends)
        here = self.reel_boss in (None, CHARYBDIS)
        self.pools = whirlpools(view) if here else []
        self.meter = read_meter(view) if here else None
        if self.profile is not None and self.profile.swords:
            self._note_swords(view, now)
        if self.profile is not None and self.profile.marks and self.reel_sure:
            self._note_marks(marks(view, self.profile.marks), now)
        if self.meter is not None and self.meter < 0.9:
            self._meter_seen = True
        elif not self._meter_seen:
            self.meter = None                # a pink scene looks like a full one
        if r is not None and self.profile is not None and self.profile.red:
            red, fill = read_red(View(img, r.track, scale))
            if red:                          # the usual readers take it for empty
                r = replace(r, progress=self.progress if fill is None else fill)
        good = r is not None and r.bar_found and r.fish_x is not None
        if good and (r.exact or not self._disagrees(view, r)):
            left, right, fish = ((v - r.track.left) / max(1.0, r.track.width) for v in (r.bar_left, r.bar_right, r.fish_x))
            self.width = right - left
            if self.reel_boss == BLOOP and self.reel_sure:
                level = read_break(View(img, r.track, scale), left, right)
                if level is not None:
                    self._breaks.append(level)
                    if len(self._breaks) >= 3:
                        self.breaking = float(np.median(self._breaks))
            if not self.pools and self._frames % 5 == 0:
                self.empty.learn(View(img, r.track, scale), fish, left, right)
                p = self.profile
                if not (self.full and p is not None and p.bar < 1
                        and abs(right - left - self.full * p.bar) < 0.03 * self.full):     # that is its attack
                    self._widths.append(right - left)
                    self.full = float(np.median(self._widths))
            return r
        look = self.empty.look()
        if look is None:
            return r
        middle = None if last_bar is None else (last_bar - track.left) / tw
        fish = (r.fish_x - track.left) / tw if r is not None and r.exact and r.fish_x is not None else find_fish(view, self.pools)
        bar = find_bar(view, look, self.width or self.full, middle, self.pools, self.full, fish, self._may("sand"))
        if bar is None and fish is None:
            return None
        self._note("sand" if bar is not None and bar[2] == "sand" else "hidden bar")
        if bar is not None:
            self.width = bar[1] - bar[0]
        progress = r.progress if r is not None and r.exact else None
        return ReelReading(track, None if fish is None else track.left + fish * tw,
                           None if bar is None else int(round(track.left + bar[0] * tw)),
                           None if bar is None else int(round(track.left + bar[1] * tw)), progress)

    def _outline(self) -> float | None:
        return None if not self.full else self.full + 0.02      # the outline goes around the bar

    def _disagrees(self, view: View, r: ReelReading) -> bool:
        """The general reader's bar isn't where the empty track ends."""
        look = self.empty.look()
        bar = None if look is None else find_bar(view, look, self.width, None, self.pools, self.full)
        if bar is None:
            return False
        tw = max(1.0, r.track.width)
        return max(abs((r.bar_left - r.track.left) / tw - bar[0]), abs((r.bar_right - r.track.left) / tw - bar[1])) > 0.06

    def _note(self, how: str) -> None:
        self.how = how
        self.seen_how[how] = self.seen_how.get(how, 0) + 1

    @property
    def gone_s(self) -> float:
        """How long the reel may be out of sight before it is over."""
        return GONE_SAND_S if self.seen_how.get("sand", 0) >= 10 and not self.closing else GONE_S

    # -------------------------------------------------------------- steering
    def steer(self, fish: float, left: float, right: float, want: float, now: float = 0.0) -> float:
        """Where the bar's middle should go (track shares): `want`, unless this boss needs it elsewhere."""
        half = (right - left) / 2
        self.leaving = False
        if self.dark is not None:
            return dark_target(self.dark.red, half)
        if self.meter is not None:
            self._backing_off = self.meter > (METER_LOW if self._backing_off else METER_HIGH)
        elif self.reel_boss != CHARYBDIS:
            self._backing_off = False
        if self._dipping(now):
            spot = clear_of([(fish - 0.02, fish + 0.02)], (left + right) / 2, half)
            if spot is not None:
                return spot
        if self._backing_off:
            for zones in ([*self.pools, (fish - 0.02, fish + 0.02)], [(fish - 0.02, fish + 0.02)]):
                spot = clear_of(zones, (left + right) / 2, half)
                if spot is not None:
                    return spot
        elif self.pools:
            spot = clear_of(self.pools, want, half)
            if spot is not None and abs(spot - fish) <= half - AWAY:
                return spot                 # off the whirlpool with the fish still in the bar
        for sword in self._swords:
            if sword[1] < SWORD_FRAMES:
                continue
            spot = clear_of([(sword[0] - SWORD_HALF, sword[0] + SWORD_HALF)], want, half)
            if spot is not None and abs(spot - fish) <= half - AWAY:
                if abs(spot - want) > 1e-6 and not sword[3]:
                    sword[3], self.dodged = True, self.dodged + 1
                want = spot
        due = self._due(now)
        if due:
            zones = [(m[1] - 0.012, m[2] + 0.012) for m in due]
            spot = clear_of(zones, want, half)
            if spot is None or abs(spot - fish) > half - AWAY:
                # Not with the fish in the bar: only for what costs more than that, by the shortest way and no
                # sooner than getting there takes.
                due = [m for m in due if m[0] in HEAVY]
                spot = clear_of([(m[1] - 0.012, m[2] + 0.012) for m in due], fish, half) if due else None
                if spot is not None and not any(self._worth_it(m, spot, fish, half) for m in due):
                    spot = None
                if spot is not None:
                    way = 2 * math.sqrt(abs(spot - fish) / MARK_PUSH) + MARK_SPARE_S
                    if min(m[3] + MARKS_S[m[0]] for m in due) - now > way:
                        spot = None
            if spot is not None:
                for m in due:
                    if not m[6] and want - half < m[2] and want + half > m[1]:
                        m[6], self.dodged = True, self.dodged + 1
                self.leaving = abs(spot - want) > 1e-6
                if abs(spot - fish) > half - AWAY:
                    return spot
                want = spot
        # With the fish out of the bar only getting it back counts: each second costs what six inside give.
        room = 0.0 if not left <= fish <= right else self._room(half, now)
        return min(max(want, fish - room), fish + room)


# ------------------------------------------------------------------ the best run so far
class Book:
    """Your best run and the last one, kept in a small file."""

    def __init__(self, path: Path):
        self.path = path
        self.best, self.clears, self.last = 0, 0, {}
        try:
            d = json.loads(path.read_text("utf-8"))
            self.best = max(0, min(COUNT, int(d.get("best", 0))))
            self.clears = max(0, int(d.get("clears", 0)))
            self.last = d["last"] if isinstance(d.get("last"), dict) else {}
        except (OSError, ValueError, TypeError, AttributeError):
            pass                             # none yet, or not readable: start afresh

    def add(self, beaten: int, result: str, boss: int | None) -> None:
        """beaten: bosses beaten. result: "done" or "lost". boss: the one it ended at."""
        self.best = max(self.best, min(COUNT, beaten))
        self.clears += result == "done"
        self.last = {"result": result, "boss": boss, "at": time.time()}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"best": self.best, "clears": self.clears, "last": self.last}), "utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            log.warning("Couldn't save the Terminus run: %s", exc)

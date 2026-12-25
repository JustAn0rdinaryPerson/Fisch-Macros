"""Balances a nuke that comes up with a fish, so it goes into your inventory instead of going off.

Now and then a nuke comes up with a catch. The game turns the camera to your face and shows a dial, "Balance
The Nuke!", with a white needle and a countdown of about ten seconds. The needle falls away from the middle by
itself, faster for the bigger nukes, and each press of Q moves it to the left and of E to the right. If it gets
to the end of the dial, the nuke goes off.

Measured from recordings of the game (six clips) and from
screenshots. Sizes are shares of the dial's half width:

- The dial is half a ring in the middle of the screen, a bit flatter than round. From each end to the top it is
  red, yellow, green, and it is see-through: on a blue floor its red looks magenta, on a green nuke orange. How
  much redder than green a part is still always goes red > yellow > green, so that is what it is found by.
- The needle turns around the middle of the dial's bottom edge. It falls at about 42 degrees a second with an
  ordinary nuke and 70 with an Atomic Nuke. One press moves it about 15 degrees.
- The caught fish and its message are drawn over the dial for most of the time, and can hide the needle while
  it is near the middle. It is only pressed for while it is seen, and it is always seen well before the ends.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass

import cv2
import numpy as np

log = logging.getLogger("fisch_macro")

SQUASH = 0.87                 # the dial's height compared with its half width
END_DEG = 88                  # the needle at either end of the dial

# Where the dial is looked for: shares of the window's height (its middle is always the window's middle).
BASE_Y = (0.76, 0.95)
HALF_W = (0.13, 0.20)
AREA = (0.29, 0.50, 0.99)     # half the width, the top and the bottom of the part of the screen it is in

# Spots inside each color of the right half of the dial: (sideways, up), in half widths.
RED = ((0.84, 0.06), (0.82, 0.18), (0.66, 0.08), (0.52, 0.06), (0.52, 0.14), (0.74, 0.30), (0.62, 0.22), (0.76, 0.12))
YELLOW = ((0.66, 0.48), (0.60, 0.54), (0.50, 0.36), (0.42, 0.40), (0.38, 0.45), (0.50, 0.60), (0.56, 0.42), (0.47, 0.50))
GREEN = ((0.36, 0.67), (0.12, 0.76), (0.22, 0.73), (0.22, 0.48), (0.10, 0.48), (0.16, 0.58), (0.28, 0.62), (0.10, 0.66))
MIN_GAP = 22                  # red - green levels: how far apart neighboring colors have to be
MAX_UNEVEN = 30               # two halves of the same color can't differ more than this
FAST_H = 360                  # the search runs on a picture this many pixels high


@dataclass(frozen=True)
class Dial:
    x: float                  # the middle of its bottom edge, in the picture
    y: float
    r: float                  # half its width
    score: float = 0.0


def _redness(img: np.ndarray) -> np.ndarray:
    return img[:, :, 2].astype(np.int16) - img[:, :, 1]


def _scores(red: np.ndarray, x: np.ndarray, y: np.ndarray, r: np.ndarray) -> np.ndarray:
    """How much each candidate dial (x, y, r) looks like one, 0 for not at all."""
    h, w = red.shape
    part = {}
    for name, spots in (("r", RED), ("y", YELLOW), ("g", GREEN)):
        s = np.array(spots)
        for side in (-1, 1):
            px = np.rint(x[:, None] + side * r[:, None] * s[None, :, 0]).astype(int)
            py = np.rint(y[:, None] - r[:, None] * s[None, :, 1]).astype(int)
            ok = (px >= 0) & (px < w) & (py >= 0) & (py < h)
            v = np.where(ok, red[np.clip(py, 0, h - 1), np.clip(px, 0, w - 1)], 0).astype(np.float32)
            v.sort(axis=1)
            mid = v[:, v.shape[1] // 2]
            spread = v[:, -2] - v[:, 1]                       # one spot at each end may be covered
            part[name, side] = (mid, spread)
    best = np.zeros(len(x), np.float32)
    level = np.abs(part["r", -1][0] - part["r", 1][0]) <= MAX_UNEVEN
    for side in (-1, 1):
        r_, y_, g_ = (part[k, side] for k in "ryg")
        gap = np.minimum(r_[0] - y_[0], y_[0] - g_[0])
        even = np.maximum(np.maximum(r_[1], y_[1]), g_[1])
        # Each color has to be flat compared with the step to the next one.
        score = np.where((gap >= MIN_GAP) & (even <= 1.3 * gap + 12) & level, gap - 0.35 * even, 0)
        best = best + np.maximum(score, 0)
    return best


def _search(red: np.ndarray, x: float, ys: np.ndarray, rs: np.ndarray) -> Dial | None:
    yy, rr = (a.ravel() for a in np.meshgrid(ys, rs, indexing="ij"))
    s = _scores(red, np.full(len(yy), x, np.float32), yy, rr)
    top = float(s.max(initial=0))
    if top <= 0:
        return None
    near = s >= 0.9 * top                                   # the middle of all the places that fit as well
    return Dial(x, float(np.average(yy[near], weights=s[near])), float(np.average(rr[near], weights=s[near])), top)


def find_dial(img: np.ndarray, x: float, height: float, top: float = 0.0) -> Dial | None:
    """Finds the dial in a picture. `x` is the window's middle in the picture, `height` the window's height
    and `top` how far down the window the picture starts."""
    f = min(1.0, FAST_H / height)
    small = img if f == 1.0 else cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    h = height * f
    ys = np.arange(BASE_Y[0] * h, BASE_Y[1] * h, 1.5) - top * f
    rs = np.geomspace(HALF_W[0] * h, HALF_W[1] * h, 22)
    d = _search(_redness(small), x * f, ys, rs)
    return None if d is None else Dial(d.x / f, d.y / f, d.r / f, d.score)


def red_ends(img: np.ndarray, d: Dial) -> bool:
    """True if the dial is red at both ends. The search only compares its colors with each other, so shaded
    snow and rock can have the right order. The caught fish covers the middle, not the ends."""
    red = _redness(img)
    h, w = red.shape
    for side in (-1, 1):
        v = [int(red[y, x]) for y, x in ((round(d.y - d.r * sy), round(d.x + side * d.r * sx)) for sx, sy in RED)
             if 0 <= y < h and 0 <= x < w]
        if not v or float(np.median(v)) < MIN_RED:
            return False
    return True


def still_there(img: np.ndarray, d: Dial) -> bool:
    """True while the dial is still on screen where it was found (the fish may cover much of it)."""
    red = _redness(img)
    h, w = red.shape
    seen = []
    for side in (-1, 1):
        mids = []
        for spots in (RED, YELLOW, GREEN):
            v = [int(red[y, x]) for y, x in ((round(d.y - d.r * sy), round(d.x + side * d.r * sx)) for sx, sy in spots)
                 if 0 <= y < h and 0 <= x < w]
            mids.append(float(np.median(v)) if v else 0.0)
        seen.append(mids[0] - mids[1] >= MIN_GAP * 0.7)
        seen.append(mids[1] - mids[2] >= MIN_GAP * 0.7)
    return sum(seen) >= 2


# ---------------------------------------------------------------- the needle
_ANGLES = np.arange(-END_DEG, END_DEG + 1, 1.0)
_ALONG = np.arange(0.56, 0.97, 0.03)
SIDE_DEG = 8                  # the needle is thinner than this on either side of its middle
MIN_NEEDLE = 26               # how much brighter than both its sides it has to be


def read_needle(img: np.ndarray, d: Dial) -> float | None:
    """The needle's angle in degrees, 0 upright, minus to the left. None when it can't be seen."""
    white = img.min(axis=2)                                  # white is the only color high in all three
    a = np.deg2rad(np.arange(-END_DEG - SIDE_DEG, END_DEG + SIDE_DEG + 1, 1.0))
    # The needle is a picture that is turned, so its tip goes round in a true circle.
    px = (d.x + d.r * _ALONG[None, :] * np.sin(a)[:, None]).astype(np.float32)
    py = (d.y - d.r * _ALONG[None, :] * np.cos(a)[:, None]).astype(np.float32)
    v = cv2.remap(white, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    mid = v[SIDE_DEG:-SIDE_DEG]
    stands = mid - np.maximum(v[:-2 * SIDE_DEG], v[2 * SIDE_DEG:])     # above both sides, spot by spot
    stands = np.clip(stands, -30, 90)
    stands.sort(axis=1)
    n = stands.shape[1]
    score = stands[:, n // 4: n].mean(axis=1) * (stands[:, n // 3] > 8)   # most of its length has to show
    i = int(score.argmax())
    if score[i] < MIN_NEEDLE:
        return None
    lo, hi = max(0, i - 3), min(len(score), i + 4)
    w = np.clip(score[lo:hi] - 0.5 * score[i], 0, None)
    return float((w * _ANGLES[lo:hi]).sum() / w.sum())


# ---------------------------------------------------------------- balancing
MIN_SCORE = 40                # how sure the search has to be of a dial: 95 to 190 on real ones, up to 28 on snow and rock
MIN_RED = 40                  # both ends have to be really red (84 to 135 on dials, up to 25 on snow and rock)
PRESS_AT = 6.0                # degrees off upright from which it presses
PRESS_GAP_S = 0.05            # between presses, if one isn't enough
PRESS_SHOWS_S = 0.11          # what a press did shows on screen within this long
PRESS_DEG = 15                # how far one press moves it
FALL_USUAL = 55               # degrees a second (42 to 70 seen)
FALL_MAX = 110                # faster than any needle seen
HIDDEN_S = 0.3                # out of sight for this long, the last angle no longer says where it is now
ENDS_S = 25.0                 # never longer than this (the countdown is about ten seconds)
GONE_S = 0.4                  # the dial has to be gone this long
LOST_DEG = 68                 # last seen past this, the nuke most likely went off


class Balancer:
    """Says which key to press, from where the needle is seen."""

    def __init__(self) -> None:
        self.angle: float | None = None       # last believed reading, and when
        self.at = 0.0
        self.pressed_at = -9.0
        self.pushes: list[tuple[float, int]] = []      # when, and which way each press should move it
        self.doubt: list[tuple[float, float]] = []     # readings that don't fit the last one
        self.flip = 1                         # -1 once the keys turn out to work the other way round
        self.votes = 0
        self._judge: tuple[float, float, int] | None = None     # when, the angle and the way of the last press
        self.widest = 0.0

    def _fits(self, a: float, now: float) -> bool:
        if self.angle is None:
            return True
        dt = now - self.at
        if dt > HIDDEN_S:
            return False
        # Where it should be by now: it fell on, and the presses that hadn't shown yet moved it.
        late = [way for t, way in self.pushes if t >= self.at - PRESS_SHOWS_S]
        here = self.angle + math.copysign(FALL_USUAL * dt, self.angle)
        some = [here, *(here + PRESS_DEG * sum(late[:i + 1]) for i in range(len(late)))]     # not all may have shown
        slack = 10 + 40 * dt
        return min(some) - slack <= a <= max(some) + slack

    def _falls(self) -> bool:
        """The last readings move outward the way a needle does. Something else white (the edge of a fish, a
        line of the dial) stays where it is."""
        d = self.doubt[-3:]
        if len(d) < 3 or d[-1][0] - d[0][0] < 0.03:
            return False
        speed = (abs(d[-1][1]) - abs(d[0][1])) / (d[-1][0] - d[0][0])
        same_side = d[0][1] * d[-1][1] > 0
        steady = all(abs(q[1]) > abs(p[1]) for p, q in zip(d, d[1:]))
        return same_side and steady and 15 <= speed <= FALL_MAX

    def look(self, angle: float | None, now: float) -> str | None:
        """Takes the needle's angle (None if not seen). Returns "q", "e" or None."""
        if angle is None:
            return None
        if self._fits(angle, now):
            self.doubt.clear()
        else:
            self.doubt = [d for d in self.doubt if now - d[0] <= 0.5] + [(now, angle)]
            if not self._falls():
                return None
            self.doubt.clear()
        self.angle, self.at = angle, now
        self.widest = max(self.widest, abs(angle))
        self._learn_way(now)
        self.pushes = [p for p in self.pushes if now - p[0] < 1.0]
        way = -1 if angle > 0 else 1
        coming = sum(PRESS_DEG for t, w in self.pushes if w == way and now - t < PRESS_SHOWS_S)
        if abs(angle) - coming < PRESS_AT or now - self.pressed_at < PRESS_GAP_S:
            return None
        self.pressed_at = now
        self.pushes.append((now, way))
        if self._judge is None:
            self._judge = (now, angle, way)
        return "q" if way * self.flip < 0 else "e"

    def _learn_way(self, now: float) -> None:
        """Checks that a press moved the needle the way it should, and swaps the keys if it keeps going the
        other way."""
        if self._judge is None or now - self._judge[0] < 0.1:
            return
        _t, was, way = self._judge
        moved = (self.angle - was) * way
        self._judge = None
        if moved > 4:
            self.votes = 5                    # settled: the keys work as expected
        elif moved < -12 and self.votes < 5:  # falling alone is under 9 degrees in this time
            self.votes -= 1
            if self.votes <= -2:
                self.flip, self.votes = -self.flip, 0
                log.info("Nuke: the keys work the other way round here, swapping them")


def area(rect: tuple[int, int, int, int]) -> tuple[list[int], float, float]:
    """The part of a Roblox window (x, y, width, height) the dial can be in, as a screen region; where the
    window's middle is in it; and how far down the window it starts."""
    x, y, w, h = rect
    half = min(w / 2, AREA[0] * h)
    left, top = round(x + w / 2 - half), round(y + AREA[1] * h)
    return ([left, top, round(2 * half), round((AREA[2] - AREA[1]) * h)], x + w / 2 - left, float(top - y))


def look_for(img: np.ndarray, x: float, height: float, top: float) -> Dial | None:
    """The dial, if one is on screen with its needle showing."""
    d = find_dial(img, x, height, top)
    if d is None or d.score < MIN_SCORE or not red_ends(img, d) or read_needle(img, d) is None:
        return None
    return d


def same_dial(a: Dial, b: Dial) -> bool:
    return abs(a.y - b.y) <= 0.12 * a.r and math.isclose(a.r, b.r, rel_tol=0.12)


def slot_area(rect: tuple[int, int, int, int], slot: int) -> list[int]:
    """A hotbar slot (1 to 9) on screen, for a Roblox window at x, y, width, height."""
    x, y, w, h = rect
    s = h / 1080
    return [round(x + w / 2 + (-310 + 69 * (slot - 1)) * s), round(y + 1010 * s), round(68 * s), round(68 * s)]


def slot_lit(img: np.ndarray) -> bool:
    """True if a hotbar slot has the white frame of the item in your hand. The others have none (a starred
    item's is yellow, and only at the top)."""
    v = img.min(axis=2).astype(np.int16)
    h, w = v.shape
    lit = 0
    for edge, inside in ((v[:, :3].max(axis=1), v[:, 5]), (v[:, -3:].max(axis=1), v[:, -6]),
                         (v[-3:].max(axis=0), v[-6])):
        lit += float((edge - inside > 60).mean()) > 0.6
    return lit >= 2

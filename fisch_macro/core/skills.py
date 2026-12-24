"""The extra games some rods play on top of the reel: a parry, a spinning record, zodiac signs to click...

Each rod's game is one class here. The engine shows it every frame (`look`), which may answer with something
to press, and asks it where the bar should go (`steer`), which is the fish unless the game needs the bar
somewhere else. Nothing is pressed unless the game itself is on screen in that very frame.

All measures are px at 1920x1080, taken from showcase videos (Dec 24): x from the middle of the reel, y from
the top of its track (negative is above). Positions along the track are shares of its width, 0 to 1.
The Black Fairy's knife has its own file (blackfairy.py), Tranquility's music game too (musicgame.py).
"""
from __future__ import annotations

import logging
import math
import threading
from dataclasses import dataclass

import cv2
import numpy as np

from fisch_macro.core.vision import Track

log = logging.getLogger("fisch_macro")

SPECIAL_KEYS = ("space", "shift", "ctrl", "alt", "f", "right click")   # what the game's Special Action can be
PRESS_LEAD_S = 0.04          # from seeing a frame to the game acting on a press after it (a guess, see blackfairy)
DEFAULT_ACC = 2.2            # how hard the bar can be thrown sideways, track widths per second squared


# ------------------------------------------------------------------ what a game sees and answers
class View:
    """One frame: the reel and everything above it, cut out in 1080p px whatever the screen's size."""

    def __init__(self, img: np.ndarray, track: Track, scale: float = 1.0):
        self.img, self.track, self.scale = img, track, scale
        self.mid = (track.left + track.right) / 2

    def part(self, x0: int, x1: int, y0: int, y1: int) -> np.ndarray:
        """x from the reel's middle, y from the track's top. What is off the picture is black."""
        s = self.scale
        ax, bx = int(round(self.mid + x0 * s)), int(round(self.mid + x1 * s))
        ay, by = int(round(self.track.top + y0 * s)), int(round(self.track.top + y1 * s))
        h, w = self.img.shape[:2]
        cx0, cx1, cy0, cy1 = max(0, ax), min(w, bx), max(0, ay), min(h, by)
        if cx1 <= cx0 or cy1 <= cy0:
            return np.zeros((y1 - y0, x1 - x0, 3), np.uint8)
        out = self.img[cy0:cy1, cx0:cx1, :3]
        if (cx0, cx1, cy0, cy1) != (ax, bx, ay, by):
            out = cv2.copyMakeBorder(out, cy0 - ay, by - cy1, cx0 - ax, bx - cx1, cv2.BORDER_CONSTANT)
        if out.shape[:2] != (y1 - y0, x1 - x0):
            shrink = out.shape[0] > y1 - y0
            out = cv2.resize(out, (x1 - x0, y1 - y0),
                             interpolation=cv2.INTER_AREA if shrink else cv2.INTER_LINEAR)
        return out

    @property
    def half(self) -> int:
        """Half the track's length."""
        return int(round(self.track.width / 2 / self.scale))

    def share(self, x: float) -> float:
        return 0.5 + x * self.scale / max(1.0, self.track.width)

    def screen(self, x: float, y: float) -> tuple[float, float]:
        """A place in this frame's own px."""
        return self.mid + x * self.scale, self.track.top + y * self.scale


@dataclass(frozen=True)
class Press:
    """key: "special" (the Special Action key), "right" (right click) or "click" (left click at `at`)."""
    key: str
    wait: float = 0.0                          # seconds after the frame was grabbed
    at: tuple[float, float] | None = None      # in the frame's own px
    why: str = ""


class Skill:
    """A rod's game. `above`: px above the track it needs to see."""
    name = ""
    above = 220
    box: tuple[int, int, int, int] | None = None     # drawn above the reel: hidden from the boss watcher

    def __init__(self) -> None:
        self.acc = DEFAULT_ACC                       # the bar's learned push, set by the engine
        self.fish = self.left = self.right = None    # track shares, as of the last frame read
        self.pressed = 0

    def look(self, view: View, now: float, frame_s: float) -> Press | None:
        return None

    def aim(self, now: float) -> float | None:
        """Where the bar's middle should go instead of onto the fish, or None."""
        return None

    def steer(self, now: float, fish: float, left: float, right: float, aim: float) -> float:
        self.fish, self.left, self.right = fish, left, right
        other = self.aim(now)
        return aim if other is None else other

    def summary(self) -> str:
        return f"{self.pressed} pressed" if self.pressed else ""

    # -- helpers for steering
    @property
    def half(self) -> float:
        return 0.15 if self.left is None else max(0.01, (self.right - self.left) / 2)

    def covers(self, spot: float, margin: float = 0.0) -> bool:
        return self.left is not None and self.left + margin <= spot <= self.right - margin

    def travel_s(self, to: float) -> float:
        """About how long the bar's middle takes to get to `to` and stop there."""
        here = (self.left + self.right) / 2 if self.left is not None else 0.5
        return 2 * math.sqrt(abs(to - here) / max(0.3, self.acc)) + 0.1


def cover(spot: float, fish: float, half: float, margin: float = 0.25) -> float:
    """The bar's middle nearest the fish that still has `spot` well inside the bar."""
    room = half * (1 - margin)
    return min(max(min(max(fish, spot - room), spot + room), half), 1 - half)


def clear_of(zones: list[tuple[float, float]], want: float, half: float) -> float | None:
    """The bar's middle nearest `want` that touches none of the zones, or None if there is no such place."""
    spots = [min(max(want, half), 1 - half)]
    for a, b in zones:
        spots += [a - half, b + half]
    ok = [c for c in spots if half - 1e-6 <= c <= 1 - half + 1e-6
          and all(c + half <= a + 1e-6 or c - half >= b - 1e-6 for a, b in zones)]
    return min(ok, key=lambda c: abs(c - want)) if ok else None


def _runs(on: np.ndarray) -> list[tuple[int, int]]:
    """(start, end) of every stretch of True, end not included."""
    d = np.diff(np.concatenate([[0], on.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1).tolist(), np.flatnonzero(d == -1).tolist()))


def _longest(on: np.ndarray, bridge: int = 3) -> tuple[int, int]:
    """The longest stretch of True, over gaps of up to `bridge`."""
    merged: list[list[int]] = []
    for a, b in _runs(on):
        if merged and a - merged[-1][1] <= bridge:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return tuple(max(merged, key=lambda r: r[1] - r[0])) if merged else (0, 0)


# ------------------------------------------------------------------ the Oppressor's parry
@dataclass(frozen=True)
class Brackets:
    x: float             # middle, px from the reel's middle
    width: float
    light: float         # how light it is between them: they fill with light when it is time to press


def find_brackets(view: View) -> Brackets | None:
    """Four white corners around a black diamond, closing in on the spot where the beam lands."""
    x0, top = -view.half - 40, -18
    part = view.part(x0, -x0, top, 52)
    dark = part.min(axis=2)
    white = dark >= 185
    best = None
    ups, downs = _bar_ends(white[:18]), _bar_ends(white[46:])
    for a, b in ups:
        for c, d in ups:
            if c < a or not 44 <= d - a <= 170 or (c == a and d != b):
                continue
            if not any(abs(e - a) <= 4 for e, _ in downs) or not any(abs(e - d) <= 4 for _, e in downs):
                continue
            m = (a + d) // 2
            core = part[27:41, m - 14:m + 15].max(axis=2)
            if np.median(core) > 75 or core.max() < 170:        # the black diamond with its white "!"
                continue
            if best is None or d - a < best[1]:
                w = d - a
                k = max(4, min(9, w // 6))
                fill = np.concatenate([part[y:y + 6, x:x + k].mean(axis=2).ravel()
                                       for y in (17, 44) for x in (a + 7, d - 7 - k)])
                best = (x0 + (a + d) / 2, w, float(np.median(fill)))
    return None if best is None else Brackets(*best)


def _bar_ends(white: np.ndarray) -> list[tuple[int, int]]:
    """Level white strokes 9 to 70 px long, 2 rows thick or more."""
    found = {r for y in range(len(white) - 1) for r in _runs(white[y] & white[y + 1]) if 9 <= r[1] - r[0] <= 70}
    return sorted(found)


class Parry(Skill):
    """Oppressor: a beam comes down on a spot of the track. Have the bar there and press while the brackets
    around it are lit (they close in for about 0.85 s, then are lit for 0.2 to 0.3 s): +25% progress."""
    name = "parry"
    LIGHT_UP = 18            # the fill gets this much lighter
    CLOSED = 62              # px: the brackets are this narrow shortly before they are lit
    LIT_AFTER_S = 0.20       # ... which is this long after they got that narrow (0.15 to 0.2 s in three clips)

    def __init__(self) -> None:
        super().__init__()
        self.shown = 0
        self._spot = self._seen = None
        self._frames = 0
        self._widest = 0.0
        self._base: float | None = None            # how light it is inside before they are lit
        self._narrow_at = self._lit_at = None
        self._done = False

    def look(self, view, now, frame_s):
        b = find_brackets(view)
        if b is None:
            if self._seen is not None and now - self._seen > 0.2:
                self._spot = self._seen = None
            return None
        spot = view.share(b.x)
        if self._seen is None or abs(spot - self._spot) > 0.04:
            self._frames, self._widest, self._done = 0, 0.0, False
            self._base = self._narrow_at = self._lit_at = None
        self._spot, self._seen = spot, now
        self._frames += 1
        self._widest = max(self._widest, b.width)
        if self._frames == 3 and self.real:
            self.shown += 1
        if self._done or not self.real:
            return None
        if b.width > self.CLOSED:
            self._base = b.light
            return None
        if self._narrow_at is None:
            self._narrow_at = now
        self._base = b.light if self._base is None else min(self._base, b.light)
        closed = now - self._narrow_at
        # Over something as light as the light itself it can't be seen: the time tells then.
        if not (closed >= 0.09 and b.light >= self._base + self.LIGHT_UP) and closed < self.LIT_AFTER_S:
            return None
        self._lit_at = self._lit_at or now
        if not self.covers(self._spot) and now - self._lit_at < 0.12:
            return None                          # the bar is still on its way
        self._done = True
        self.pressed += 1
        return Press("special", why="the parry brackets are lit")

    @property
    def real(self) -> bool:
        """They start wide and close in: anything else that looks like them for a frame isn't them."""
        return self._frames >= 3 and self._widest >= 70

    def aim(self, now):
        if self._seen is None or now - self._seen > 0.2 or not self.real:
            return None
        return cover(self._spot, self.fish, self.half)

    def summary(self):
        return f"parry: {self.shown} shown, {self.pressed} pressed" if self.shown else ""


# ------------------------------------------------------------------ the Record Breaker's record
DIAL_Y = -542
DIAL_R = 140


@dataclass(frozen=True)
class Dial:
    """Angles in degrees, clockwise from the top."""
    needle: float | None
    sweet: float             # middle of the yellow part
    arc: tuple[float, float]


def find_dial(view: View) -> Dial | None:
    """A black record with a pink arc (yellow in its middle) near its rim and a white needle going around."""
    part = view.part(-DIAL_R - 10, DIAL_R + 10, DIAL_Y - DIAL_R - 10, DIAL_Y + DIAL_R + 10)
    c = DIAL_R + 10
    polar = cv2.warpPolar(part, (c, 720), (c, c), c, cv2.WARP_POLAR_LINEAR | cv2.INTER_LINEAR)
    polar = np.roll(polar, 180, axis=0).astype(np.int16)       # row 0 = the top, half a degree a row
    rim = polar[:, 119:132]
    b, g, r = (np.median(rim[:, :, i], axis=1) for i in range(3))
    pink = (r > 170) & (g < 120) & (b > 90)
    yellow = (r > 190) & (g > 170) & (b < 150)
    if not 14 <= pink.sum() <= 130 or not 6 <= yellow.sum() <= 50:
        return None
    if np.median(polar[:, 60:100].max(axis=2)) > 90:           # the record itself is nearly black
        return None
    mid = _circle_mean(np.flatnonzero(yellow))
    off = ((np.flatnonzero(pink) - mid + 360) % 720) - 360
    if np.abs(off).max() > 100:
        return None
    white = (polar[:, 103:115].min(axis=2) >= 175).mean(axis=1) >= 0.6
    needle = None
    if 4 <= white.sum() <= 50:
        at = _circle_mean(np.flatnonzero(white))
        if np.abs(((np.flatnonzero(white) - at + 360) % 720) - 360).max() <= 24:
            needle = at / 2
    return Dial(needle, mid / 2, ((mid + off.min()) / 2, (mid + off.max()) / 2))


def _circle_mean(rows: np.ndarray) -> float:
    a = rows * (2 * math.pi / 720)
    return float(math.atan2(np.sin(a).mean(), np.cos(a).mean()) * 720 / (2 * math.pi)) % 720


class RecordCheck(Skill):
    """Record Breaker: press as the needle passes the yellow (+15%) or pink (+10%) mark. It goes around
    once in about a second, starting from the top; a miss costs 9%."""
    name = "record check"
    above = 720
    box = (-170, 170, -712, -340)

    def __init__(self) -> None:
        super().__init__()
        self.shown = 0
        self._trail: list[tuple[float, float]] = []
        self._seen = -9.0
        self._done = False

    def look(self, view, now, frame_s):
        d = find_dial(view)
        if d is None:
            return None
        if now - self._seen > 0.5:
            self.shown += 1
            self._trail, self._done = [], False
        self._seen = now
        if self._done or d.needle is None:
            return None
        angle = d.needle
        if self._trail:
            t, last = self._trail[-1]
            angle = last + ((d.needle - last + 180) % 360) - 180
            if angle < last - 4 or angle - last > 900 * (now - t) + 12:
                self._trail = []
                angle = d.needle
        self._trail = (self._trail + [(now, angle)])[-10:]
        if len(self._trail) < 4 or now - self._trail[0][0] < 0.05:
            return None
        ts = np.array([t for t, _ in self._trail]) - now
        speed, at = np.polyfit(ts, [a for _, a in self._trail], 1)
        if speed < 60:
            return None
        left = (d.sweet - at) % 360
        wait = left / speed - PRESS_LEAD_S
        if left > 300:                           # just past the yellow: the pink behind it still counts
            past = 360 - left + speed * PRESS_LEAD_S
            if past < (d.arc[1] - d.sweet) - 3:
                wait = 0.0
        if wait > frame_s:
            return None
        self._done = True
        self.pressed += 1
        return Press("special", max(0.0, wait), why="the needle is on the mark")

    def summary(self):
        return f"record check: {self.shown} shown, {self.pressed} pressed" if self.shown else ""


# ------------------------------------------------------------------ the Xorcist's static
def static_ready(view: View) -> bool:
    """The "RMB" badge left of the static bar: there from 25% static on. White letters on a dark box."""
    part = view.part(-230, -177, -50, -17)
    light, white = part.max(axis=2), part.min(axis=2) >= 165
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            box = light[6 + dy:27 + dy, 6 + dx:47 + dx]                    # 41 x 21 px
            around = np.concatenate([box[2:5, 4:-4].ravel(), box[-5:-2, 4:-4].ravel(),
                                     box[4:-4, 2:6].ravel(), box[4:-4, -6:-2].ravel()])
            if np.percentile(around, 95) > 110:
                continue
            text = white[13 + dy:21 + dy, 12 + dx:41 + dx]
            if 0.2 <= text.mean() <= 0.7 and text.any(axis=0).mean() >= 0.6:
                return True
    return False


class StaticCharge(Skill):
    """Xorcist: a right click spends 25% static for +8% progress and +25% progress speed for 6 s."""
    name = "static"

    def __init__(self) -> None:
        super().__init__()
        self._run = 0
        self._last = -9.0

    def look(self, view, now, frame_s):
        self._run = self._run + 1 if static_ready(view) else 0
        if self._run < 2 or now - self._last < 0.6:
            return None
        self._last = now
        self.pressed += 1
        return Press("right", why="the static is charged")

    def summary(self):
        return f"static spent {self.pressed} times" if self.pressed else ""


# ------------------------------------------------------------------ the Dutchman's ghost fish
def wall_width(view: View) -> float:
    """How far the green walls reach in from the track's ends (share of the track), 0 when there are none."""
    h = view.half
    part = view.part(-h, h, -40, 0).astype(np.int16)
    b, g, r = part[:, :, 0], part[:, :, 1], part[:, :, 2]
    green = ((g > r + 25) & (g > b + 8) & (g > 50)).mean(axis=0) >= 0.6
    gap = 5
    left, right = _runs(green[:h]), _runs(green[::-1][:h])
    ends = [r[0][1] for r in (left, right) if r and r[0][0] <= gap]
    if len(ends) < 2 or min(ends) < 8 or abs(ends[0] - ends[1]) > 12 or max(ends) > 0.8 * h:
        return 0.0
    return min(ends) / (2 * h)


class GhostFish(Skill):
    """Dutchman's Rod: every press sends out one stored ghost fish (up to 5): progress, and walls that hold
    the fish in. How many are stored doesn't show, so it goes on only while the walls grow."""
    name = "ghost fish"
    TRIES = 2

    def __init__(self) -> None:
        super().__init__()
        self._start: float | None = None
        self._last = -9.0
        self._wide = self._before = 0.0
        self._failed = 0
        self._waiting = False

    def look(self, view, now, frame_s):
        if self._start is None:
            self._start = now
        self._wide = max(self._wide, wall_width(view))
        if now - self._start < 1.0 or now - self._last < 1.0:
            return None
        if self._waiting:
            self._waiting = False
            self._failed = 0 if self._wide > self._before + 0.008 else self._failed + 1
        if self._failed >= self.TRIES or self.pressed >= 7:
            return None
        self._before, self._waiting, self._last = self._wide, True, now
        self.pressed += 1
        return Press("special", why="sending out a ghost fish")

    def summary(self):
        return f"ghost fish: {self.pressed} pressed, walls {self._wide * 100:.0f}% wide"


# ------------------------------------------------------------------ the Stellarwave Melody's zodiac
SIGN_X0, SIGN_STEP, SIGN_Y, STAR_Y = -365.0, 66.4, -166, -110       # the row above
SLOT_X0, SLOT_STEP, SLOT_Y = -480.0, 87.27, 28                      # the twelve places on the track
SIGN_BOX = (66, 50)          # a sign on the track is as big as fits in this
SLOT_REACH = 9               # px a sign may be off its place
SIGN_MATCH, SIGN_LEAD = 0.30, 0.04
UNSURE_S = 3.0               # not sure where a sign is for this long: try the likeliest place


class Zodiac(Skill):
    """Stellarwave Melody: twelve signs in a row above, each with a star that lights up once it is done. The
    same signs stand mixed up in twelve fixed places along the track; click them in the row's order.

    The signs on the track are drawn in the bar's own colors, and the bar's ends, the fish and the piano on
    the bar cross them, so what each place looks like is averaged over the reel. The row above gives the
    shapes to compare with: no pictures are kept in the app."""
    name = "zodiac"
    above = 260
    box = (-420, 420, -200, -70)
    PER_FRAME = 1            # places looked at in one frame
    SIZES = (0.9, 1.0)       # not every sign fills its place

    def __init__(self) -> None:
        super().__init__()
        self.done = 0
        self._shapes: list[list[np.ndarray]] | None = None
        self._sum = np.zeros((12, 12))
        self._n = np.zeros(12)
        self._at = 0
        self._clicked: tuple[int, int, float] | None = None      # (sign, place, when)
        self._not: dict[tuple[int, int], int] = {}               # clicks on a place that lit nothing
        self._since = self._tried_at = 0.0

    @staticmethod
    def read_row(view: View) -> tuple[int, list[np.ndarray]] | None:
        """(how many stars are lit, the twelve signs' pictures), or None when the row isn't there."""
        light = view.part(-420, 420, -200, -70).min(axis=2)
        lit, signs = [], []
        for i in range(12):
            x = int(round(420 + SIGN_X0 + i * SIGN_STEP))
            star = light[200 + STAR_Y - 6:200 + STAR_Y + 7, x - 4:x + 5]
            lit.append(float(np.median(star)) >= 170)
            signs.append(light[200 + SIGN_Y - 21:200 + SIGN_Y + 22, x - 24:x + 25])
        # The row must really be there: every sign white on something dark, stars lit from the left.
        if any(not 0.05 <= (s >= 150).mean() <= 0.5 or np.median(s) > 110 for s in signs):
            return None
        n = sum(lit)
        return None if any(lit[n:]) else (n, signs)

    @staticmethod
    def shape_of(sign: np.ndarray, size: float = 1.0) -> np.ndarray:
        """What a sign looks like on the track: a darker stroke with a glow around it."""
        ys, xs = np.nonzero(sign >= 120)
        tight = sign[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        grow = size * min(SIGN_BOX[0] / tight.shape[1], SIGN_BOX[1] / tight.shape[0])
        big = cv2.resize(tight, None, fx=grow, fy=grow, interpolation=cv2.INTER_CUBIC).astype(np.float32) / 255
        big = cv2.copyMakeBorder(big, 7, 7, 7, 7, cv2.BORDER_CONSTANT)
        glow = cv2.GaussianBlur((big > 0.4).astype(np.float32), (0, 0), 5)
        return glow - cv2.GaussianBlur(big, (0, 0), 1)

    @staticmethod
    def scores(view: View, place: int, shapes: list[list[np.ndarray]]) -> np.ndarray:
        """How much the sign in one place on the track looks like each of the twelve."""
        x = int(round(SLOT_X0 + place * SLOT_STEP))
        img = view.part(x - 60, x + 60, SLOT_Y - 50, SLOT_Y + 50)[:, :, 1].astype(np.float32)
        img = np.clip(cv2.GaussianBlur(img, (0, 0), 1) - cv2.GaussianBlur(img, (0, 0), 4), -40, 40)
        out = np.zeros(12)
        for j, sizes in enumerate(shapes):
            for t in sizes:
                h, w = t.shape
                y0, x0 = 50 - h // 2 - SLOT_REACH, 60 - w // 2 - SLOT_REACH
                area = img[max(0, y0):y0 + h + 2 * SLOT_REACH, max(0, x0):x0 + w + 2 * SLOT_REACH]
                out[j] = max(out[j], cv2.matchTemplate(area, t, cv2.TM_CCOEFF_NORMED).max())
        return out

    def best_place(self, sign: int, guess: bool = False) -> int | None:
        """Where the sign stands, or None: not sure yet. With guess, the likeliest place anyway."""
        mean = self._sum / np.maximum(self._n, 1)[:, None]
        best = None
        for p in range(12):
            if self._n[p] < 2:
                continue
            rest = max(mean[p, j] for j in range(max(0, sign - 2), 12) if j != sign)     # done ones fade away
            off = 0.12 * self._not.get((sign, p), 0)
            lead = mean[p, sign] - rest - off
            if (guess or (mean[p, sign] - off >= SIGN_MATCH and lead >= SIGN_LEAD)) and (best is None or lead > best[0]):
                best = (lead, p)
        return None if best is None else best[1]

    def look(self, view, now, frame_s):
        row = self.read_row(view)
        if row is None:
            return None
        lit, signs = row
        if self._shapes is None:
            self._shapes = [[self.shape_of(s, z) for z in self.SIZES] for s in signs]
            self._since = now
        if self._clicked is not None and lit <= self._clicked[0] and now - self._clicked[2] > 0.45:
            key = self._clicked[:2]
            self._not[key] = self._not.get(key, 0) + 1
            self._clicked = None
        if lit > self.done:
            self.done, self._clicked, self._since = lit, None, now
        if lit >= 12:
            return None
        for _ in range(self.PER_FRAME):
            p, self._at = self._at, (self._at + 1) % 12
            s = self.scores(view, p, self._shapes)
            if self._n[p] >= 12:                       # the latest looks count most: signs come in one by one
                self._sum[p] *= 11 / 12
                self._n[p] = 11
            self._sum[p] += s
            self._n[p] += 1
        if self._clicked is not None or sum(n for (s, _p), n in self._not.items() if s == lit) >= 8:
            return None
        unsure_for = now - max(self._since, self._tried_at)
        place = self.best_place(lit, unsure_for > UNSURE_S)
        if place is None:
            return None
        self._clicked = (lit, place, now)
        self._tried_at = now
        self.pressed += 1
        return Press("click", at=view.screen(SLOT_X0 + place * SLOT_STEP, SLOT_Y), why=f"zodiac sign {lit + 1}")

    def summary(self):
        return f"zodiac: {self.done} of 12 signs lit, {self.pressed} clicks"


# ------------------------------------------------------------------ games the bar has to be moved for
class Dodge(Skill):
    """Something is about to land on part of the track: the bar leaves that part just in time."""
    KEEP = 0.015             # clear of it by at least this share of the track

    def dodge(self, zones: list[tuple[float, float]], in_s: float | None, fish: float) -> float | None:
        """Where to go so the bar is off `zones` in `in_s` seconds (None: not known, so now)."""
        half = self.half
        spot = clear_of([(a - self.KEEP, b + self.KEEP) for a, b in zones], fish, half)
        if spot is None:                             # no place is wide enough: only the first one then
            spot = clear_of([(zones[0][0], zones[0][1])], fish, half)
        if spot is None:
            return None
        if in_s is not None and in_s > self.travel_s(spot) + 0.25:
            return None                              # there is time: stay on the fish
        return spot


# -- the Meteoric Rod's rock
ROCK_HALF = 0.065            # it hits 13% of the track


def find_rock(view: View) -> tuple[float, float] | None:
    """(middle in px, share of its timer bar that is gold) of the rock on the track."""
    h = view.half
    part = view.part(-h, h, -44, 31).astype(np.int16)
    b, g, r = part[:, :, 0], part[:, :, 1], part[:, :, 2]
    tan = (np.minimum(np.minimum(b, g), r) >= 95) & (r - b >= 6) & (r - b <= 75) & (r >= g - 3) & (g >= b)
    cols = tan[48:72].mean(axis=0) >= 0.7
    a, z = _longest(cols, 6)
    if not 34 <= z - a <= 104:
        return None
    x = (a + z) / 2
    # The gold timer above it, about 88 px long: gold from the left, dark after that.
    x0, x1 = max(0, int(x - 41)), min(2 * h, int(x + 41))
    best = 0.0
    seen = False
    for y in range(4, 24):
        gold = (r[y, x0:x1] >= 170) & (g[y, x0:x1] >= 110) & (b[y, x0:x1] <= 110)
        dark = part[y, x0:x1].max(axis=1) <= 80
        if (gold | dark).mean() >= 0.85:
            seen = True
            best = max(best, float(gold.mean()))
    return (x - h, best) if seen else None


class Meteor(Dodge):
    """Meteoric Rod: a rock lies on the track until its timer runs out. The bar off it then: +10%, on it: -15%."""
    name = "meteor"

    def __init__(self) -> None:
        super().__init__()
        self.shown = 0
        self._seen = -9.0
        self._spot = 0.5
        self._timer: list[tuple[float, float]] = []

    def look(self, view, now, frame_s):
        rock = find_rock(view)
        if rock is None:
            return None
        spot = view.share(rock[0])
        if now - self._seen > 0.5 or abs(spot - self._spot) > 0.05:
            self._timer = []
        self._timer = (self._timer + [(now, rock[1])])[-20:]
        if len(self._timer) == 3:
            self.shown += 1
        self._spot, self._seen = spot, now
        return None

    def left_s(self, now: float) -> float | None:
        """Seconds until it hits, from how fast its timer goes, or None."""
        if len(self._timer) < 8 or self._timer[-1][0] - self._timer[0][0] < 0.1:
            return None
        t = np.array([a for a, _ in self._timer])
        speed, at = np.polyfit(t - now, [b for _, b in self._timer], 1)
        if abs(speed) < 0.1:
            return None
        return max(0.0, ((1.0 - at) if speed > 0 else at) / abs(speed))

    def aim(self, now):
        if now - self._seen > 0.2 or len(self._timer) < 3:
            return None
        return self.dodge([(self._spot - ROCK_HALF, self._spot + ROCK_HALF)], self.left_s(now), self.fish)

    def summary(self):
        return f"meteor: {self.shown} rocks" if self.shown else ""


# -- the Nutcracker Caster's bite
BITE_EVERY_S, BITE_WINDUP_S = 8.0, 1.5


def doll_solid(view: View, fish: float) -> bool:
    """True when the nutcracker standing on the fish isn't see-through: a pure red coat on both sides of a
    white beard, just below the track."""
    x = int(round((fish - 0.5) * view.track.width / view.scale))
    part = view.part(x - 95, x + 95, 38, 94)
    beard = np.median(part[4:32, 87:103].min(axis=2))
    if beard < 195:
        return False
    for a, b in ((10, 35), (155, 180)):
        blue, green, red = np.median(part[26:54, a:b].reshape(-1, 3), axis=0)
        if red < 55 or green > 0.22 * red or blue > 0.32 * red:
            return False
    return True


class Nutcracker(Dodge):
    """Nutcracker Caster: a see-through doll stands on the fish. Every 8 s it turns solid for 1.5 s and bites:
    +15% and a 2 s stun with the bar off the fish, a quarter of the bar lost with the bar on it."""
    name = "nutcracker"
    def __init__(self) -> None:
        super().__init__()
        self.bites = 0
        self._solid_at: float | None = None
        self._seen = -9.0
        self._run = 0
        self._over_at = -9.0

    def look(self, view, now, frame_s):
        if self.fish is None:
            return None
        self._run = self._run + 1 if doll_solid(view, self.fish) else 0
        if self._run >= 2:
            if self._solid_at is None and now - self._over_at > 2.5:
                self._solid_at = now
                self.bites += 1
            self._seen = now
        elif self._solid_at is not None and now - self._seen > 0.25:
            self._solid_at, self._over_at = None, now
        if self._solid_at is not None and now - self._solid_at > BITE_WINDUP_S + 0.35:
            self._solid_at, self._over_at = None, now          # bitten: back onto the fish
        return None

    def aim(self, now):
        if self._solid_at is None:
            return None
        left = max(0.0, self._solid_at + BITE_WINDUP_S - now)
        return self.dodge([(self.fish - 0.02, self.fish + 0.02)], left, self.fish)

    def summary(self):
        return f"nutcracker: {self.bites} bites" if self.bites else ""


# -- the Pinion's Aria's falling notes
def find_notes(view: View, fish: float | None) -> list[tuple[float, float]]:
    """(x, y) in px of the white music notes above the track, without the wing on the fish."""
    h = view.half
    y0 = -210
    part = view.part(-h, h, y0, 4)
    b, g, r = (part[:, :, i].astype(np.int16) for i in range(3))
    white = ((np.minimum(r, g) >= 165) & (b >= 200) & (b - np.minimum(r, g) <= 75)).astype(np.uint8)
    white = cv2.morphologyEx(white, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    n, _l, stats, mid = cv2.connectedComponentsWithStats(white, connectivity=8)
    skip = None if fish is None else (fish - 0.5) * 2 * h
    out = []
    for i in range(1, n):
        x, y, w, tall, area = (int(v) for v in stats[i])
        if not (22 <= w <= 80 and 34 <= tall <= 80 and 0.2 * w * tall <= area <= 0.75 * w * tall):
            continue
        if skip is not None and x - 8 <= skip + h <= x + w + 8:
            continue
        out.append((float(x + w / 2 - h), float(y + tall + y0)))
    return out


class FallingNotes(Skill):
    """Pinion's Aria: notes fall onto the track every 2 to 1 s. Caught by the bar: +3%; missed: -10%."""
    name = "falling notes"

    def __init__(self) -> None:
        super().__init__()
        self.shown = 0
        self._notes: list[dict] = []

    def look(self, view, now, frame_s):
        for x, y in find_notes(view, self.fish):
            at = view.share(x)
            n = next((n for n in self._notes if abs(n["x"] - at) < 0.04 and y >= n["y"] - 6), None)
            if n is None:
                self._notes.append({"x": at, "y": y, "y0": y, "t0": now, "seen": now, "n": 1})
                continue
            n.update(x=at, y=y, seen=now, n=n["n"] + 1)
            self.shown += n["n"] == 3
        self._notes = [n for n in self._notes if now - n["seen"] < 0.25]
        return None

    def aim(self, now):
        due = []
        for n in self._notes:
            fell, took = n["y"] - n["y0"], n["seen"] - n["t0"]
            if n["n"] < 3 or fell < 4 or took <= 0:
                continue                             # not falling: something else that is white
            due.append((max(0.0, -n["y"] / (fell / took)), n["x"]))
        if not due:
            return None
        left, x = min(due)
        spot = cover(x, self.fish, self.half, 0.3)
        if abs(spot - self.fish) > self.half and left > self.travel_s(spot) + 0.2:
            return None                              # too far to have the fish too: go only when it's time
        return spot

    def summary(self):
        return f"falling notes: {self.shown} seen" if self.shown else ""


# -- the Noiseform's shapes
ZONE_HALF = 0.06             # each zone is 12% of the track
SHAPES = ("circle", "square", "triangle")


def shape_of(mask: np.ndarray) -> str | None:
    """Which of the three shapes a filled mask is, from how wide it is at a quarter and three quarters down."""
    ys, xs = np.nonzero(mask)
    if len(ys) < 20:
        return None
    h, w = ys.max() - ys.min() + 1, xs.max() - xs.min() + 1
    if not 0.65 <= w / h <= 1.55:
        return None
    rows = [np.flatnonzero(mask[y]) for y in range(ys.min(), ys.max() + 1)]
    wide = np.array([r[-1] - r[0] + 1 if len(r) else 0 for r in rows]) / w

    def at(share):
        i = int(share * (h - 1))
        k = max(1, h // 12)
        return float(np.median(wide[max(0, i - k):i + k + 1]))
    top, low = at(0.12), at(0.88)
    if top <= 0.5 and low - top >= 0.3:
        return "triangle"
    if top >= 0.86 and low >= 0.86:
        return "square"
    if abs(top - low) <= 0.2 and 0.45 <= (top + low) / 2 < 0.86 and at(0.5) >= 0.9:
        return "circle"
    return None


def find_zones(view: View) -> dict[str, float]:
    """The zones on the track by the white shape in the middle of each: {shape: px from the reel's middle}."""
    h = view.half
    light = cv2.resize(view.part(-h, h, 2, 29).min(axis=2), None, fx=4, fy=4, interpolation=cv2.INTER_LINEAR)
    found: dict[str, float] = {}
    # The square's zone has light stripes that touch it: they are taken away first.
    solid = cv2.morphologyEx((light >= 170).astype(np.uint8), cv2.MORPH_OPEN, np.ones((34, 34), np.uint8))
    for white, kinds in (((light >= 150).astype(np.uint8), ("circle", "triangle")), (solid, ("square",))):
        outs, _ = cv2.findContours(white, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        for c in outs:
            x, y, w, tall = (v / 4 for v in cv2.boundingRect(c))
            if not (12 <= w <= 25 and 11 <= tall <= 23 and y >= 1 and y + tall <= 26.5):
                continue
            mask = np.zeros(white.shape, np.uint8)
            cv2.drawContours(mask, [c], -1, 1, -1)
            kind, at = shape_of(mask), x + w / 2 - h
            if kind in kinds and kind not in found and all(abs(at - o) > 60 for o in found.values()):
                found[kind] = at
    return found


class Shapes(Dodge):
    """Noiseform: a big sign above the reel flashes a shape three times, then three zones show on the track,
    each with a shape, and beams strike them 2 s later. The bar on the zone with the sign's shape: +20%; on
    another one: 28% less control."""
    name = "shapes"
    above = 520
    box = (-190, 190, -500, -180)

    def __init__(self) -> None:
        super().__init__()
        self.shown = 0
        self._past: list[tuple[float, np.ndarray]] = []      # what is behind the sign, from just before it
        self._votes: list[tuple[float, str]] = []
        self._zones: dict[str, float] = {}
        self._zones_at = self._since = -9.0
        self._frames = 0

    def look(self, view, now, frame_s):
        found = {k: view.share(x) for k, x in find_zones(view).items()}
        if len(found) >= 2:
            if now - self._zones_at > 0.4:
                self._zones, self._since, self._frames = {}, now, 0
                self.shown += 1
            self._zones.update(found)
            self._zones_at = now
            self._frames += 1
            self._past = []
            return None
        if now - self._zones_at < 0.6:
            return None
        gray = cv2.cvtColor(view.part(-190, 190, -500, -180), cv2.COLOR_BGR2GRAY)
        gray = cv2.resize(gray, (95, 80), interpolation=cv2.INTER_AREA).astype(np.int16)
        kind = self.sign(gray, now)
        if kind is not None:
            self._votes = [(t, k) for t, k in self._votes if now - t < 2.5] + [(now, kind)]
        self._past = [(t, g) for t, g in self._past if now - t <= 0.5]
        if not self._past or now - self._past[-1][0] >= 0.05:
            self._past.append((now, gray))
        return None

    def sign(self, gray: np.ndarray, now: float) -> str | None:
        """The shape that has just come up there: all of it is much darker than a moment ago, only what was
        dark already doesn't show it."""
        for t, before in self._past:
            if not 0.05 <= now - t <= 0.45:
                continue
            new = (before - gray >= 14).astype(np.uint8)
            new = cv2.morphologyEx(new, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
            n, labels, stats, _c = cv2.connectedComponentsWithStats(new, connectivity=8)
            for i in range(1, n):
                if stats[i][4] < 60:
                    new[labels == i] = 0
            ys, xs = np.nonzero(new)
            if len(ys) < 900:
                continue
            c = cv2.convexHull(np.stack([xs, ys], axis=1).astype(np.int32))
            x, y, w, h = cv2.boundingRect(c)
            if not (45 <= w <= 92 and 45 <= h <= 78 and abs(x + w / 2 - 47) <= 12):
                continue
            mask = np.zeros(new.shape, np.uint8)
            cv2.drawContours(mask, [c], -1, 1, -1)
            kind = shape_of(mask)
            if kind is not None:
                return kind
        return None

    def wanted(self) -> str | None:
        votes = [k for t, k in self._votes if self._since - t < 2.5]
        return max(set(votes), key=votes.count) if votes else None

    def aim(self, now):
        if self._frames < 2 or now - self._zones_at > 0.25 or now - self._since > 3.0:
            return None
        want = self.wanted()
        if want in self._zones:
            spot, half = self._zones[want], self.half
            others = [(x - ZONE_HALF, x + ZONE_HALF) for k, x in self._zones.items() if k != want]
            # On the right zone and off the wrong ones, as near to the fish as that allows.
            tries = [c for c in np.arange(half, 1 - half + 1e-6, 0.01)
                     if abs(c - spot) <= half + ZONE_HALF - 0.05
                     and all(c + half <= a or c - half >= b for a, b in others)]
            if tries:
                return float(min(tries, key=lambda c: abs(c - self.fish)))
            return cover(spot, self.fish, half)
        # The sign wasn't read: at least stay off all of them.
        return self.dodge([(x - ZONE_HALF, x + ZONE_HALF) for x in self._zones.values()],
                          max(0.0, self._since + 1.9 - now), self.fish)

    def summary(self):
        return f"shapes: {self.shown} times, last sign {self.wanted() or 'not read'}" if self.shown else ""


# -- the MiguRod's slashes and counterattack
def find_marks(view: View) -> list[float]:
    """px of the exclamation marks standing on the track: red to white with a thick dark red outline, their
    tops sticking out above the track."""
    h = view.half
    part = view.part(-h, h, -14, 30).astype(np.int16)
    dark = (part[:, :, 0] <= 55) & (part[:, :, 1] <= 50) & (part[:, :, 2] <= 140)
    lines = (dark[6:36].mean(axis=0) >= 0.45).astype(np.uint8)[None]
    lines = cv2.morphologyEx(lines, cv2.MORPH_CLOSE, np.ones((1, 15), np.uint8)).ravel() > 0
    return [(a + b) / 2 - h for a, b in _runs(lines)
            if 9 <= b - a <= 30 and dark[1:12, a:b].any(axis=0).mean() >= 0.5]


@dataclass(frozen=True)
class Spindle:
    marker: float | None        # the white marker from the middle, in half lengths of the spindle (-1 to 1)


def find_spindle(view: View) -> Spindle | None:
    """The counterattack: a long red spindle, pointed at both ends, with an orange gem in the middle."""
    part = view.part(-480, 480, -620, -60)[::2, ::2]
    b, g, r = (part[:, :, i].astype(np.int16) for i in range(3))
    red = ((r >= 150) & (r - g >= 85) & (r - b >= 60)).astype(np.uint8)
    red = cv2.morphologyEx(red, cv2.MORPH_CLOSE, np.ones((5, 13), np.uint8))
    n, labels, stats, _c = cv2.connectedComponentsWithStats(red, connectivity=8)
    for i in sorted(range(1, n), key=lambda i: -stats[i][4])[:3]:
        x, y, w, h, area = (int(v) for v in stats[i])
        if not (w >= 90 and 3.0 <= w / h <= 9.0 and area >= 0.5 * w * h):
            continue
        # Its own rows: the label above and the key below may touch it.
        widest = int(np.argmax((labels[y:y + h] == i).sum(axis=1))) + y
        row = np.flatnonzero(labels[widest] == i)
        left, right = int(row[0]), int(row[-1])
        mid, half = (left + right) / 2, (right - left) / 2
        # How tall it is, right of the middle, where nothing touches it.
        side = labels[:, int(mid + 0.12 * half):int(mid + 0.3 * half)] == i
        tall = float(np.median(side.sum(axis=0)))
        if not 0.1 * half <= tall <= 0.6 * half:
            continue
        # The marker is the only light line as tall as the spindle: the gem's outline is slanted there.
        reach = int(0.36 * tall)
        light = part[max(0, widest - reach):widest + reach + 1, left:right + 1].min(axis=2)
        near = max(1, int(0.03 * half))
        lines = cv2.morphologyEx(((light >= 140).mean(axis=0) >= 0.85).astype(np.uint8)[None], cv2.MORPH_CLOSE,
                                 np.ones((1, 2 * near + 1), np.uint8)).ravel() > 0
        marks = [((a + z - 1) / 2 + left - mid) / half for a, z in _runs(lines)
                 if 0.03 * half <= z - a <= 0.1 * half + 2]
        marks = [m for m in marks if abs(m) < 0.93]             # not the pointed ends
        gem = part[widest - 2:widest + 3, int(mid) - 2:int(mid) + 4].reshape(-1, 3)
        blue, green, rd = np.median(gem, axis=0)
        if not (rd >= 200 and 85 <= green <= 225 and blue <= 130) and not any(abs(m) < 0.15 for m in marks):
            continue
        return Spindle(marks[0] if len(marks) == 1 else None)
    return None


class Slashes(Dodge):
    """MiguRod: three marks show where slashes will cut the bar, in the order they came up; each one the bar
    isn't under gives +4%. After dodging them all a counterattack shows above: press on its middle."""
    name = "slashes"
    above = 640
    box = (-480, 480, -620, -60)
    MARK_HALF = 0.018

    def __init__(self) -> None:
        super().__init__()
        self.shown = 0
        self._marks: list[dict] = []
        self._trail: list[tuple[float, float]] = []
        self._seen = -9.0
        self._done = False
        self._blank = 0

    def look(self, view, now, frame_s):
        for x in find_marks(view):
            at = view.share(x)
            m = next((m for m in self._marks if abs(m["x"] - at) < 0.02), None)
            if m is None:
                self._marks.append({"x": at, "seen": now, "n": 1})
            else:
                m["seen"], m["n"] = now, m["n"] + 1
                self.shown += m["n"] == 3
        # A mark is gone as its slash lands: keep off it a moment longer.
        self._marks = [m for m in self._marks if now - m["seen"] < (0.35 if m["n"] >= 3 else 0.1)]
        return self._counter(view, now, frame_s)

    def _counter(self, view, now, frame_s) -> Press | None:
        sp = find_spindle(view)
        if sp is None or sp.marker is None:
            return None
        if now - self._seen > 0.4:
            self._trail, self._done = [], False
        self._seen = now
        self._trail = [(t, x) for t, x in self._trail if now - t < 0.2] + [(now, sp.marker)]
        if self._done or len(self._trail) < 3 or now - self._trail[0][0] < 0.03:
            return None
        t = np.array([a for a, _ in self._trail]) - now
        speed, at = np.polyfit(t, [x for _, x in self._trail], 1)
        if abs(speed) < 0.3:
            return None
        wait = -at / speed - PRESS_LEAD_S
        if wait > frame_s or wait < -0.06:
            return None
        self._done = True
        self.pressed += 1
        return Press("special", max(0.0, wait), why="the counterattack's marker is on the middle")

    def aim(self, now):
        marks = [m for m in self._marks if m["n"] >= 3]
        if not marks:
            return None
        zones = [(m["x"] - self.MARK_HALF, m["x"] + self.MARK_HALF) for m in marks]
        return self.dodge(zones, None, self.fish)

    def summary(self):
        return f"slashes: {self.shown} marks, {self.pressed} counterattacks pressed" if self.shown or self.pressed else ""


# ------------------------------------------------------------------ meters that fill while the button is held
METER_FILLED = 138           # the darkest channel of its filled part: at least this (its empty part: 73 to 105)
METER_ROWS = (-21, -7)       # px from the track's top: where the thin line is, a few px off per rod
METER_GAP = 7                # px the fish's line covers of it


def read_meter(view: View, left: float, right: float, margin: float) -> float:
    """How full the line above the bar is, 0 to 1. left, right: the bar, as track shares. margin: how far the
    line starts and ends inside the bar's ends, as a share of the bar."""
    wide = 2 * view.half
    x0, x1 = (left - 0.5) * wide, (right - 0.5) * wide
    inset = margin * (x1 - x0)
    a, b = int(round(x0 + inset)), int(round(x1 - inset))
    if b - a < 40:
        return 0.0
    on = view.part(a, b, *METER_ROWS).min(axis=2) >= METER_FILLED
    best = 0
    for row in on:
        end = 0
        for start, stop in _runs(row):
            if start - end > METER_GAP:
                break
            end = stop
        best = max(best, end)
    return best / (b - a)


class Charge(Skill):
    """Cupid's Bow and Maelstrom: holding fills a line above the bar in 0.3 to 0.6 s, another speed each time;
    after 100% it falls again. Letting go over 80% with the fish in the bar pays, sooner pays nothing.

    When to press and let go is up to reel.ChargeController; this only reads the line."""
    name = "charge meter"
    MARGIN = 0.142
    WORTH = 0.15             # progress a good release gives
    PIECE_S = None           # (for HoldDrops)

    def __init__(self) -> None:
        super().__init__()
        self._view: View | None = None
        self.good = self.tries = 0

    def look(self, view, now, frame_s):
        self._view = view
        return None

    def read(self, left: float, right: float) -> float | None:
        """This frame's charge, read where the bar is in this same frame."""
        view, self._view = self._view, None
        return None if view is None else read_meter(view, left, right, self.MARGIN)

    def released(self, charge: float) -> None:
        self.tries += 1
        self.good += charge >= 0.8

    def summary(self):
        return f"charge meter: let go {self.tries} times, {self.good} of them at 80% or more" if self.tries else ""


class CupidCharge(Charge):
    MARGIN = 0.072
    WORTH = 0.07


class HoldDrops(Charge):
    """Santa's Wishkeeper and Lemonade Serenade: every 0.5 s of holding readies a present or a drop (up to 7 or
    5), the bar gets narrower meanwhile; letting go sends them down for progress. Nothing has to be read."""
    name = "hold and release"
    WORTH = 0.05
    PIECE_S = 0.5
    MOST = 5

    def read(self, left, right):
        self._view = None
        return None

    def released(self, pieces: float) -> None:
        self.tries += 1
        self.good += int(pieces)

    def summary(self):
        return f"held for {self.good} presents or drops" if self.good else ""


class Presents(HoldDrops):
    MOST = 7


# ------------------------------------------------------------------ things to catch with the bar
class Falling(FallingNotes):
    """Something worth catching falls onto the track. The bar goes under it as far as it can without letting
    go of the fish: losing the fish costs more than any of these give."""
    name = "falling items"
    REACH = 0.8              # the fish may be this far off the bar's middle, in half bars

    def find(self, view: View) -> list[tuple[float, float]]:
        """(x, y) in px of the middle of each."""
        raise NotImplementedError

    def look(self, view, now, frame_s):
        for x, y in self.find(view):
            at = view.share(x)
            n = next((n for n in self._notes if abs(n["x"] - at) < 0.05 and -8 <= y - n["y"] <= 40 + 1500 * (now - n["seen"])),
                     None)
            if n is None:
                self._notes.append({"x": at, "y": y, "y0": y, "t0": now, "seen": now, "n": 1})
                continue
            n.update(x=at, y=y, seen=now, n=n["n"] + 1)
            self.shown += n["n"] == 3
        self._notes = [n for n in self._notes if now - n["seen"] < 0.15]
        return None

    def aim(self, now):
        due = []
        for n in self._notes:
            fell, took = n["y"] - n["y0"], n["seen"] - n["t0"]
            if n["n"] < 3 or took <= 0 or fell / took < 150:
                continue                             # it doesn't fall: only something of the same color
            if abs(n["x"] - self.fish) <= 1.7 * self.half:
                due.append((-n["y"] / (fell / took), n["x"]))
        return hold_both(min(due)[1], self.fish, self.half, self.REACH) if due else None

    def summary(self):
        return f"{self.name}: {self.shown} seen" if self.shown else ""


def hold_both(spot: float, fish: float, half: float, reach: float = 0.8, margin: float = 0.1) -> float:
    """The bar's middle nearest the fish with `spot` in the bar too, never further off the fish than `reach`."""
    c = cover(spot, fish, half, margin)
    return min(max(min(max(c, fish - reach * half), fish + reach * half), half), 1 - half)


def _blobs(mask: np.ndarray, x0: float, y0: float, size: tuple[int, int], full: float) -> list[tuple[float, float]]:
    """Middles of the blobs that are `size` px (from, to) both ways and fill this share of their box."""
    n, _l, stats, _c = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    return [(x0 + x + w / 2, y0 + y + h / 2) for x, y, w, h, area in stats[1:].tolist()
            if size[0] <= w <= size[1] and size[0] <= h <= size[1] and area >= full * w * h]


class Shells(Falling):
    """Starshell Rod: a pink star comes down every 4 s, about 400 px a second. Caught: +6%."""
    name = "falling shells"
    above = 420

    def find(self, view):
        h = view.half
        part = view.part(-h, h, -410, 8).astype(np.int16)
        b, g, r = part[:, :, 0], part[:, :, 1], part[:, :, 2]
        pink = (r >= 185) & (r - g >= 65) & (r - b >= 65) & (np.abs(g - b) <= 45) & (g >= 60)
        return _blobs(pink, -h, -410, (32, 78), 0.35)


class RedPresents(Falling):
    """Santa's Miracle Rod: a red present with a gold ribbon drops, about 1000 px a second. Caught: +10%."""
    name = "falling presents"
    above = 420

    def find(self, view):
        h = view.half
        part = view.part(-h, h, -410, 8).astype(np.int16)
        b, g, r = part[:, :, 0], part[:, :, 1], part[:, :, 2]
        red = ((r >= 140) & (g <= 75) & (b <= 75)).astype(np.uint8)
        gold = (r >= 160) & (g >= 100) & (b <= 110) & (r - b >= 90)
        red = cv2.morphologyEx(red, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
        out = []
        for x, y in _blobs(red, -h, -410, (34, 90), 0.45):
            cx, cy = int(x + h), int(y + 410)
            if gold[max(0, cy - 25):cy + 26, max(0, cx - 25):cx + 26].mean() >= 0.04:
                out.append((x, y))
        return out


class Harpoons(Skill):
    """Halibut Harpoon: every 5 s or sooner a round blue "!" shows above the track for about a second. Then 15 to
    35 harpoons come down around it, the first 0.15 s after it goes and the last about 0.65 s after. Each one
    gives +1% progress or more with the fish in the bar, so both are held in it until the last has landed."""
    name = "harpoon marks"
    Y = -37                  # its middle
    R = 21
    LANDS_S = 0.65           # the last one, after the mark is gone
    AHEAD_S = 0.4            # a fish swimming away from the mark is met where it will be this much later
    SPREAD = 0.2             # how far inside the bar's end the mark is held: they land up to 27 px beside it

    def __init__(self) -> None:
        super().__init__()
        self.shown = 0
        self._marks: list[dict] = []
        self._swam: list[tuple[float, float]] = []       # (time, where the fish was), the last 0.25 s

    @classmethod
    def _sign(cls) -> np.ndarray:
        n = 2 * cls.R + 9
        sign = np.full((n, n), 255, np.uint8)
        c = n // 2
        cv2.circle(sign, (c, c), cls.R, 0, 3)
        cv2.line(sign, (c, c - 14), (c, c + 6), 0, 4)
        cv2.circle(sign, (c, c + 14), 2, 0, -1)
        return cv2.GaussianBlur(sign, (0, 0), 1)

    @classmethod
    def _disc(cls) -> np.ndarray:
        """The same mark by how blue it is: only its inside, without the "!"."""
        disc = np.zeros((2 * cls.R + 9,) * 2, np.uint8)
        cv2.circle(disc, (len(disc) // 2,) * 2, cls.R, 255, -1)
        return cv2.min(disc, cls._sign())

    def find(self, view: View) -> list[float]:
        h, k = view.half, self.R + 4
        part = view.part(-h, h, self.Y - k - 5, self.Y + k + 6)
        # Its dark ring and "!" stand out on a light scene; on a dark one only its blue does.
        blue = cv2.subtract(part[:, :, 0], cv2.max(part[:, :, 1], part[:, :, 2]))
        like = np.maximum(*(cv2.matchTemplate(of, sign, cv2.TM_CCOEFF_NORMED).max(axis=0)
                            for of, sign in ((part.max(axis=2), self._sign()), (blue, self._disc()))))
        out: list[float] = []
        for i in np.argsort(-like)[:60]:
            if like[i] < 0.5:
                break
            x = int(i) + k
            if any(abs(x - h - o) < 50 for o in out):
                continue
            mid = part[k - 7:k + 8, x - 14:x + 15].reshape(-1, 3).astype(int)
            blue, green, red = np.median(mid[mid.max(axis=1) >= 90], axis=0) if (mid.max(axis=1) >= 90).any() else (0, 0, 0)
            if blue - red >= 50 and blue - green >= 50:
                out.append(float(x - h))
        return out

    def look(self, view, now, frame_s):
        for x in self.find(view):
            at = view.share(x)
            m = next((m for m in self._marks if abs(m["x"] - at) < 0.03), None)
            if m is None:
                self._marks.append({"x": at, "seen": now, "n": 1})
            else:
                m["seen"], m["n"] = now, m["n"] + 1
                self.shown += m["n"] == 4
        self._marks = [m for m in self._marks if now - m["seen"] < (self.LANDS_S if m["n"] >= 4 else 0.1)]
        return None

    def aim(self, now):
        self._swam = [(t, x) for t, x in self._swam if now - t <= 0.25] + [(now, self.fish)]
        near = [m for m in self._marks if m["n"] >= 4 and abs(m["x"] - self.fish) <= 1.7 * self.half]
        if not near:
            return None
        spot, (t0, x0) = near[0]["x"], self._swam[0]
        speed = (self.fish - x0) / (now - t0) if now - t0 >= 0.08 else 0.0
        # The bar at its furthest from the fish can't turn around in time once the fish swims off the other
        # way, and nothing pays without the fish (it got out for 0.7 s on Dec 24).
        fish = self.fish + speed * self.AHEAD_S if speed * (self.fish - spot) > 0 else self.fish
        return hold_both(spot, min(max(fish, 0.0), 1.0), self.half, margin=self.SPREAD)      # the one that lands first

    def summary(self):
        return f"harpoon marks: {self.shown} seen" if self.shown else ""


class Fruit(Skill):
    """Fruitline: fruit lies on the track for 5 s, a new one about twice a second. Touched by the bar: +1.2%."""
    name = "fruit"
    HALF = 0.02              # half a fruit, share of the track

    def __init__(self) -> None:
        super().__init__()
        self.shown = 0
        self._fruit: list[dict] = []

    def find(self, view: View) -> list[float]:
        h = view.half
        part = view.part(-h, h, -14, 46)
        light, dark = part.max(axis=2).astype(np.int16), part.min(axis=2).astype(np.int16)
        vivid = ((light >= 120) & (light - dark >= 90)).astype(np.uint8)
        vivid = cv2.morphologyEx(vivid, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        return [x for x, y in _blobs(vivid, -h, -14, (18, 62), 0.3) if 4 <= y <= 30]

    def look(self, view, now, frame_s):
        for x in self.find(view):
            at = view.share(x)
            if self.left is not None and self.left - 0.005 <= at <= self.right + 0.005:
                continue                             # it is being eaten, or drawn on the bar itself
            f = next((f for f in self._fruit if abs(f["x"] - at) < 0.015), None)
            if f is None:
                self._fruit.append({"x": at, "seen": now, "n": 1})
            else:
                f["seen"], f["n"] = now, f["n"] + 1
                self.shown += f["n"] == 4
        self._fruit = [f for f in self._fruit if now - f["seen"] < 0.12 and not self.covers(f["x"])]
        return None

    def aim(self, now):
        far = (1.75 * self.half) + self.HALF             # the fish stays a quarter of half a bar inside
        near = [f["x"] for f in self._fruit if f["n"] >= 4 and abs(f["x"] - self.fish) <= far]
        if not near:
            return None
        x = min(near, key=lambda x: abs(x - self.fish))
        reach = self.half + self.HALF / 2
        return min(max(min(max(self.fish, x - reach), x + reach), self.half), 1 - self.half)

    def summary(self):
        return f"fruit: {self.shown} seen" if self.shown else ""


# ------------------------------------------------------------------ which rod has which game, and pressing
ROD_SKILLS: dict[str, type[Skill]] = {
    "oppressor": Parry, "record breaker": RecordCheck, "xorcist": StaticCharge, "dutchman": GhostFish,
    "stellarwave": Zodiac, "meteoric": Meteor, "nutcracker": Nutcracker, "pinion": FallingNotes,
    "noiseform": Shapes, "migurod": Slashes, "cupid's bow": CupidCharge, "maelstrom": Charge,
    "wishkeeper": Presents, "lemonade serenade": HoldDrops, "starshell": Shells, "santa's miracle": RedPresents,
    "halibut harpoon": Harpoons, "fruitline": Fruit,
}


def for_rod(rod: str, profile: str = "") -> Skill | None:
    """This rod's game, by the picked rod or by the profile's name (the picked rod is often left on another)."""
    for name in (rod, profile):
        for key, kind in ROD_SKILLS.items():
            if key in (name or "").lower():
                return kind()
    return None


def hidden(img: np.ndarray, track: Track, scale: float, box: tuple[int, int, int, int]) -> np.ndarray:
    """A copy with the game's place blacked out, for whatever watches the space around the reel."""
    x0, x1, y0, y1 = box
    mid = (track.left + track.right) / 2
    out = img.copy()
    out[max(0, int(track.top + y0 * scale)):max(0, int(track.top + y1 * scale)),
        max(0, int(mid + x0 * scale)):max(0, int(mid + x1 * scale))] = 0
    return out


class Taps:
    """Presses at the exact moment, each on a thread of its own, so steering never waits for one. The input's
    guard is asked at that moment: nothing is sent once the macro stops, pauses or Roblox loses focus."""

    def __init__(self) -> None:
        self._cancel = threading.Event()
        self._threads: list[threading.Thread] = []

    def at(self, seconds: float, press) -> None:
        """Calls `press` in this many seconds."""
        self._threads = [t for t in self._threads if t.is_alive()]
        t = threading.Thread(target=self._run, args=(seconds, press), name="skill-press", daemon=True)
        self._threads.append(t)
        t.start()

    def _run(self, seconds: float, press) -> None:
        if seconds > 0 and self._cancel.wait(seconds):
            return
        if not self._cancel.is_set():
            press()

    def close(self) -> None:
        """The reel is over: presses still waiting are dropped, one under way lets go of its key first."""
        self._cancel.set()
        for t in self._threads:
            t.join(0.2)

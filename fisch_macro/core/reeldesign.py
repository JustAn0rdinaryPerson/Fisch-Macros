"""How each rod draws its own reel, and a reader that uses it: what to look for, what to leave alone.

About fifty rods (and some skins) replace the usual white bar on a dark see-through track with their
own art: a pink bar with a heartbeat on a pale track, a black bar on a grey one, green outlines, a
progress bar that fills with black. The general reader in vision.py knows the usual reel, so on many
of these it finds nothing, takes a border for the fish, or reads the progress bar as empty. A look
learned in calibration starts from the same readings, so it learned those mistakes.

data/reel_designs.json holds numbers measured from the two wikis' pictures of each reel by
tools/reel_designs.py (no picture is part of the app):

- fish: the colors across the fish line, column by column, above, on and below the track,
- bar: the colors along the bar, end to end, and at its two ends, and how far it sticks out,
- track: the colors along the track, and whether it hides the scene behind it,
- progress: the colors of the filled and the empty part.

Everything drawn around these (glows, ribbons, gears, swords, charge meters, slashes) is left alone:
the reader only accepts the reel's parts in their own place, shape and colors, and says "not this
rod's reel" (None) when they are not there. Then the usual readers judge, as before.

All measures are at 1920x1080, where nearly every single reel is the same size: a 776 x 31 px track with
a 420 px progress bar under it. A design whose reel is bigger, sits elsewhere or moves says so (size, rest,
floats).
"""
from __future__ import annotations

import functools
import json
import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from fisch_macro.core import blackfairy, vision
from fisch_macro.core.vision import ReelReading, Track

log = logging.getLogger(__name__)

DATA = Path(__file__).resolve().parent.parent / "data" / "reel_designs.json"

# The strip every reading works on, at 1080p: the track sits at the same place in it every time.
PAD_X, PAD_TOP, STRIP_W, STRIP_H = 70, 110, 916, 262
TRACK_W, TRACK_H = 776, 31
REST_TOP = 909                       # the track's top row on screen once the reel has slid in
FISH_HALF = 10                       # columns kept on each side of the fish line's middle
FISH_ROWS = ((94, 99), (117, 135), (152, 156))      # above the bar, on the track, below the bar
BAR_ROWS = (116, 136)
BAR_N = 32                           # colors kept along the bar
END_N = 6                            # ... and columns kept at each of its ends
TRACK_N = 24
PROGRESS = (250, 666, 180, 186)      # inside of the usual progress bar in the strip: left, right, top, bottom
PROGRESS_N = 16
CAP = 80.0                           # one wild pixel (a slash, a spark) counts at most this much

FISH_SURE = 12.0                     # a fish line this close to its design's colors is taken as it is
FISH_ONLY = 6.0                      # ... and this close, even where the bar can't be read
FISH_MAX = 36.0                      # ... up to this far off if nothing else on the track comes
FISH_CLEAR = 7.0                     # within this much of it
BAR_MAX = 30.0                       # most a bar may be off
TOTAL_MAX = 14.0                     # most the fish and the bar may be off together ...
BAR_SURE = 3.0                       # ... unless the bar itself is this clearly this rod's ...
TOTAL_MAX_DARK = (7.0, 10.0)         # most for a very dark bar: of another width than the rod's control gives, or of it
TOTAL_MAX_LINE = 7.0                 # most with a black fish line, whose cost says little about whose reel it is
TRACKING_MAX = 40.0                  # ... or it is where, and as wide as, it just was
TRACKING_STEP = 60                   # px a bar moves between two frames at most
LINE_MIN = 40.0                      # a see-through bar's frame stands out from both its sides this much
LINE_ROWS = ((105, 109), (114, 138), (142, 146))
FISH_CLEAR_FRAMED = 3.0              # a see-through fish line, inside a bar that is sure
FISH_MAX_FRAMED = 29.0
PROGRESS_MAX = 34.0
DARK, SHINE_MAX, SHINE_CLEAR = 60, 170, 40   # an empty part this dark may be see-through, up to this bright
BAR_MIN_W, BAR_MAX_W = 40, 740
DARK_ROWS = ((114, 121), (121, 128), (128, 135))
DARK_SIDE, DARK_FAR = 13, 20         # a black fish line: px from its middle to what is beside it; most looked at
DARK_END = 9                         # ... and px at the track's ends that aren't searched
DARK_COLOR = 50                      # ... and how far off the rod's own bar or track the color there may be
DARK_LINE, DARK_COST = 0.35, 40.0    # ... it is this dark next to that or darker; what being lighter costs
TONE_ROWS, TONE_CAP = (128, 140), 40.0     # where a sand pile is widest; what one column counts at most
EVEN_COST = 10.0
EDGES = 26                           # the sharpest edges looked at when pairing up the bar's ends


def _bgr(colors) -> np.ndarray:
    return np.array([vision.hex_to_bgr(c) for c in colors], np.float32).reshape(-1, 3)


def _along(profile: np.ndarray, n: int) -> np.ndarray:
    """A color profile stretched to n columns."""
    x = np.linspace(0, len(profile) - 1, n)
    return np.stack([np.interp(x, np.arange(len(profile)), profile[:, c]) for c in range(3)], axis=1)


def _off(diff: np.ndarray) -> np.ndarray:
    """How far apart two colors are: the largest of the three channels' differences (last axis). The same
    as np.abs(diff).max(axis=-1), which is several times slower on an axis this short. A frame is read
    many times a second while the bar moves, so this decides how late the steering is."""
    d = np.abs(diff)
    return np.maximum(np.maximum(d[..., 0], d[..., 1]), d[..., 2])


@dataclass
class Design:
    rod: str
    skin: str = ""
    fish: list = field(default_factory=list)         # one FISH_HALF * 2 + 1 color row per FISH_ROWS
    fish_weight: list = field(default_factory=list)  # how much each of those columns is the fish line's
    bar: np.ndarray = None
    left: np.ndarray = None
    right: np.ndarray = None
    track: np.ndarray = None
    solid: bool = False
    texture: float = 0.0                             # how far the bar's own pattern is from smooth
    fill: np.ndarray = None
    empty: np.ndarray = None
    box: tuple = PROGRESS                            # where the progress bar is in the strip
    fish2: list = field(default_factory=list)        # a second fish on the same reel (D.R.E.D.), or nothing
    fish2_weight: list = field(default_factory=list)
    cover: int = FISH_HALF                           # px on each side of the fish line that hide the bar
    floats: int = 0                                  # px the whole reel can rise up the screen (Floatie Rod)
    size: float = 1.0                                # how much bigger than the usual reel it is drawn
    rest: float = REST_TOP                           # the track's top row on screen once it has slid in
    whole: bool = False                              # the bar can be as wide as the track
    tones: bool = False                              # an uneven bar of one color on a track of one color
    dark: bool = False                               # the fish line is found by being dark, not by its colors
    seen_at: float = 0.0                             # when it was last on screen

    @property
    def elsewhere(self) -> bool:
        """Whether this reel isn't where, or as big as, every other one."""
        return bool(self.floats) or self.size != 1.0 or self.rest != REST_TOP

    @property
    def name(self) -> str:
        return f"{self.rod} ({self.skin})" if self.skin else self.rod

    @classmethod
    def from_json(cls, d: dict) -> Design:
        return cls(d["rod"], d.get("skin", ""), [_bgr(r) for r in d["fish"]],
                   [np.array(w, np.float32) for w in d["fish_weight"]], _bgr(d["bar"]), _bgr(d["bar_left"]),
                   _bgr(d["bar_right"]), _bgr(d["track"]), bool(d["solid"]), float(d["texture"]), _bgr(d["fill"]), _bgr(d["empty"]),
                   tuple(int(v) for v in d["progress"]), [_bgr(r) for r in d.get("fish2", ())],
                   [np.array(w, np.float32) for w in d.get("fish2_weight", ())],
                   int(d.get("cover", FISH_HALF)), int(d.get("floats", 0)),
                   float(d.get("size", 1.0)), float(d.get("rest", REST_TOP)),
                   bool(d.get("whole", False)), bool(d.get("tones", False)), bool(d.get("dark", False)))

    def __post_init__(self):
        self._T = np.linspace(0, 1, 2 * BAR_N)
        self._bar_n = _along(self.bar, 2 * BAR_N)
        # A bar drawn dark over the wiki's black may be see-through: how much its inside can be
        # trusted over a brighter scene. Its frame is solid, so its ends count for more then.
        self._sure = float(np.clip(np.median(self.bar.max(axis=1)) / 170, 0.25, 1.0))
        self._end_w = []
        for end, inner in ((self.left, self.bar[1]), (self.right, self.bar[-2])):
            w = np.clip(np.abs(end - inner).max(axis=1) / 60, 0, 1)
            self._end_w.append(w if self._sure < 0.8 and w.max() >= 0.7 else np.ones(END_N, np.float32))
        # A dark bar with a thin bright line at both ends: which color each line is.
        self._lines = None
        if self._sure < 0.8 and all(w.max() >= 0.7 and w.min() < 0.05 for w in self._end_w):
            self._lines = []
            for end, w in zip((self.left, self.right), self._end_w):
                way = end[int(np.argmax(w))] - end[int(np.argmin(w))]
                self._lines.append(way / max(float(np.linalg.norm(way)), 1.0))

    # ---------------------------------------------------------------- the parts
    def places(self, img: np.ndarray, middle: float, known: Track | None, scale: float, above: float) -> list[float]:
        """The rows of `img` its track's top can be at: where it was just seen, then where it rests.
        `above`: how many rows of the game window lie above the picture."""
        rest = self.rest * scale - above
        if self.floats:
            # It has moved a few px since it was last seen, or is anywhere on its way up.
            first, last = (rest - self.floats * scale, rest + 4) if known is None \
                else (known.top - 24 * scale, known.top + 24 * scale)
            top = self.find_top(img, middle, first, last, scale * self.size)
            return [] if top is None else [top]
        if known is None:
            return [rest]
        near = 2 * scale <= abs(rest - known.top) <= 12 * scale
        return [known.top, rest] if near else [known.top]

    def find_top(self, img: np.ndarray, middle: float, first: float, last: float, scale: float) -> float | None:
        """The top row of a reel that moves up the screen, between two rows: where most of the columns
        have the track's colors over the height of a track."""
        x = np.linspace(middle - (TRACK_W / 2 - 4) * scale, middle + (TRACK_W / 2 - 4) * scale, 97).astype(int)
        y0, y1 = max(0, int(first)), min(img.shape[0], int(last + (TRACK_H + 1) * scale))
        tall = int(round(TRACK_H * scale))
        if y1 - y0 < tall or x[0] < 0 or x[-1] >= img.shape[1]:
            return None
        off = np.abs(img[y0:y1][:, x, :3].astype(np.float32) - _along(self.track, len(x))).max(axis=2)
        mine = np.concatenate([[0], np.cumsum((off < 45).mean(axis=1))])
        inside = mine[tall:] - mine[:-tall]
        i = int(np.argmax(inside))
        same = np.flatnonzero(inside >= inside[i] - 0.05)
        same = same[np.abs(same - i) <= 3]
        return y0 + float(same.mean()) if inside[i] >= 0.35 * tall else None

    def fish_costs(self, strip: np.ndarray, second: bool = False) -> np.ndarray:
        """How far each column of the strip is from being the middle of the fish line. The worst of the
        three heights is left out: a slash or a spark may cross one of them."""
        if self.dark:
            return self._dark_costs(strip)
        rows = []
        line = (self.fish2, self.fish2_weight) if second else (self.fish, self.fish_weight)
        for (y0, y1), want, w in zip(FISH_ROWS, *line):
            if w.sum() < 1:
                continue
            col = np.median(strip[y0:y1], axis=0)
            use = np.flatnonzero(w > 0)
            cost = np.zeros(STRIP_W, np.float32)
            for i in use:
                d = np.minimum(_off(col - want[i]), CAP) * w[i]
                d = np.minimum(d, np.minimum(np.roll(d, 1), np.roll(d, -1)))    # a pixel of play
                cost += np.roll(d, FISH_HALF - i)
            rows.append(cost / w.sum())
        if not rows:
            return np.full(STRIP_W, CAP, np.float32)
        r = np.sort(np.stack(rows), axis=0)
        return r[0] if len(r) == 1 else r[:2].mean(axis=0)

    def _dark_costs(self, strip: np.ndarray) -> np.ndarray:
        """The same for a black line: how dark the middle of each column is next to both its sides, on the
        track only. Above and below it the line lies on whatever the reel's frame or the scene shows there.
        The middle one of three heights counts: a slash over the fish crosses the line at one of them."""
        at = np.arange(DARK_FAR, STRIP_W + DARK_FAR)
        costs = []
        for y0, y1 in DARK_ROWS:
            light = np.pad(np.median(strip[y0:y1], axis=0).max(axis=1), DARK_FAR, mode="edge")
            mean = np.convolve(light, np.full(5, 0.2), "same")
            side = np.convolve(light, np.full(7, 1 / 7), "same")
            beside = np.minimum(side[at - DARK_SIDE], side[at + DARK_SIDE])
            c = np.clip((mean[at] / np.maximum(beside, 1) - DARK_LINE) * DARK_COST, 0, CAP)
            c[beside < DARK] = CAP
            costs.append(c)
        cost = np.sort(np.stack(costs), axis=0)[1]
        # ... and with this rod's bar or track beside it: a dark line on another reel is not its fish.
        col = np.median(strip[FISH_ROWS[1][0]:FISH_ROWS[1][1]], axis=0)
        mine = np.minimum(_off(col - np.median(self.bar, axis=0)), _off(col - np.median(self.track, axis=0)))
        there = np.pad(np.convolve(mine < DARK_COLOR, np.ones(7), "same") >= 4, DARK_FAR, mode="edge")
        cost[~(there[at - DARK_SIDE] | there[at + DARK_SIDE])] = CAP
        cost[:PAD_X + DARK_END] = cost[PAD_X + TRACK_W - DARK_END:] = CAP      # the frame's own dark rim
        return cost.astype(np.float32)

    def find_frame(self, strip: np.ndarray) -> tuple[int, int] | None:
        """(left, right) of a see-through bar by the bright line at each of its ends, which stands out
        on, above and below the track whatever the scene behind it is."""
        if self.rod == "Black Fairy" and not self.skin:
            return blackfairy.find_bar(strip, PAD_X, PAD_X + TRACK_W)
        if self._lines is None:
            return None
        cols = [np.median(strip[y0:y1], axis=0) for y0, y1 in LINE_ROWS]
        fish = int(np.argmin(self.fish_costs(strip)[PAD_X:PAD_X + TRACK_W]))
        ends = []
        for way in self._lines:
            out = [np.minimum((c - np.roll(c, 3, axis=0)) @ way, (c - np.roll(c, -3, axis=0)) @ way) for c in cols]
            seen = np.sort(np.stack(out), axis=0)[1][PAD_X:PAD_X + TRACK_W]     # two of the three heights
            seen = np.where(out[1][PAD_X:PAD_X + TRACK_W] >= LINE_MIN, seen, 0)
            seen[max(0, fish - FISH_HALF - 2):fish + FISH_HALF + 3] = 0          # the fish line has a rim too
            ends.append(np.where(seen >= LINE_MIN, seen, 0))
        # The two lines' colors can be alike, so the best pair counts, not each one's best.
        best = (0.0, 0, 0)
        for a in np.argsort(-ends[0])[:6]:
            past = ends[1][a + BAR_MIN_W:a + BAR_MAX_W]
            if ends[0][a] <= 0 or not past.size or past.max() <= 0:
                continue
            z = a + BAR_MIN_W + int(np.argmax(past))
            best = max(best, (float(ends[0][a] + ends[1][z]), int(a), int(z)))
        return (PAD_X + best[1], PAD_X + best[2] + 1) if best[0] else None

    def find_fish(self, strip: np.ndarray, last: float | None = None,
                  clear: float = FISH_CLEAR, second: bool = False) -> tuple[float, float] | None:
        """(middle, cost) of the fish line in the strip."""
        cost = self.fish_costs(strip, second)[PAD_X:PAD_X + TRACK_W].copy()
        if last is not None:         # of two equally good places, the one near where it just was
            cost += np.minimum(np.abs(np.arange(TRACK_W) - (last - PAD_X)) * 0.02, 5.0)
        i = int(np.argmin(cost))
        rest = np.delete(cost, np.arange(max(0, i - 12), min(TRACK_W, i + 13)))
        if cost[i] > FISH_MAX or (cost[i] > FISH_SURE and cost[i] > rest.min() - clear):
            return None
        near = np.flatnonzero(cost[max(0, i - 3):i + 4] <= cost[i] + 1.0) + max(0, i - 3)
        return PAD_X + float(near.mean()), float(cost[i])

    def find_bar(self, strip: np.ndarray, fish: float, progress: float | None = None,
                 width: float | None = None, last: float | None = None,
                 hint: float | None = None) -> tuple[int, int, float] | None:
        """(left, right, cost) of the bar. `width`: how wide it just was (px). `last`: where its middle
        just was. `hint`: how wide the rod's control makes it, for the first look at a reel: it chooses
        between the places a bar could be, but doesn't count against a bar of another width."""
        if self.tones:
            return self._find_by_tone(strip, fish)
        x0, x1 = PAD_X, PAD_X + TRACK_W
        col = np.median(strip[BAR_ROWS[0]:BAR_ROWS[1]], axis=0)
        # Both a step on the track and one just above and below it count: most bars are a little
        # taller than the track.
        over = np.concatenate([strip[106:109], strip[143:146]])
        over = np.median(over, axis=0)
        step = np.zeros(STRIP_W, np.float32)
        for c in (col, over):
            step[2:-2] += _off(c[4:] - c[:-4])
        step[max(0, int(fish) - self.cover - 2):int(fish) + self.cover + 3] = 0     # the fish line's own edges
        xs, left_over = [], step.copy()
        left_over[:x0 + 4] = left_over[x1 - 3:] = 0
        while len(xs) < EDGES and left_over.max() > 12:
            x = int(np.argmax(left_over))
            flat = np.flatnonzero(step[max(0, x - 2):x + 3] >= 0.97 * step[x]) + max(0, x - 2)
            xs.append(int(round(flat.mean())))
            left_over[max(0, x - 3):x + 4] = 0
        # A learned width gives one end from the other when a glow or an effect hides it.
        guess = width or hint
        if guess:
            w = int(round(guess))
            xs = sorted(set(xs) | {x + w for x in xs if x + w <= x1} | {x - w for x in xs if x - w >= x0})
        xs = [x0] + sorted(xs) + [x1]
        off = dull(progress)
        track = _along(self.track, TRACK_W) if self.solid else None
        out_cost = None
        if track is not None:
            d = np.minimum(_off(col[x0:x1] - track), CAP)
            d[max(0, int(fish) - x0 - FISH_HALF):int(fish) - x0 + FISH_HALF + 1] = 0
            out_cost = np.concatenate([[0], np.cumsum(d)])
        ends = np.array(xs)
        i, j = np.triu_indices(len(ends), 1)
        a, z = ends[i], ends[j]
        ok = (z - a >= BAR_MIN_W) & (z - a <= (TRACK_W if self.whole else BAR_MAX_W))
        a, z = a[ok], z[ok]
        if a.size == 0:
            return None
        # Colors along the bar, leaving out what the fish line covers.
        at = (a[:, None] + 3 + (z - a - 7)[:, None] * self._T).astype(int)
        seen = np.abs(at - fish) > self.cover
        got = col[at]
        n = np.maximum(seen.sum(axis=1), 1)

        def off_by(want):
            return (np.minimum(_off(got - want), CAP) * seen).sum(axis=1) / n
        left, right = self._end_costs(col)
        share = 0.65 * self._sure
        cost = share * np.maximum(off_by(self._bar_n) - self.texture, 0) + (1 - share) / 2 * (left[a] + right[z])
        # Off the fish many bars turn dull red, brown or green, and an ability can tint them: any one
        # even color will do then, at a price.
        main = np.median(got, axis=1, keepdims=True)
        bare = _along(self.track, TRACK_W)[np.clip(at - x0, 0, TRACK_W - 1)]
        like_track = np.median(_off(main - bare), axis=1) < 14
        even = off_by(main) + EVEN_COST + np.where(like_track, 20, 0)
        outside = (fish < a - 4) | (fish > z + 4)
        any_color = np.where(outside, np.minimum(off_by(dull(progress)) + 4, even), even + 16)
        cost = np.minimum(cost, any_color + (12 if self._sure < 0.8 else 0))
        if out_cost is not None:
            rest = (out_cost[-1] - out_cost[z - x0] + out_cost[a - x0]) / np.maximum(TRACK_W - (z - a), 1)
            cost = cost + 0.5 * np.minimum(rest, 16)
        # More of the same color past an end: that was an arrow's edge, not the bar's.
        cost = cost + self._more(col, a, a + 3, -1, self._bar_n[1]) \
            + self._more(col, z, z - 4, 1, self._bar_n[-2])
        sharp = np.maximum.reduce([np.roll(step, k) for k in (-2, -1, 0, 1, 2)])
        for x in (a, z):
            cost = cost - np.where((x == x0) | (x == x1), -4, 0.06 * np.minimum(sharp[np.minimum(x, STRIP_W - 1)], CAP))
        free = np.zeros_like(cost)
        if guess:
            # A dark bar's end is easily lost in the scene, so the width counts for more there.
            most = 8 / max(self._sure, 0.4)
            other = np.minimum(np.maximum(np.abs(z - a - guess) - (0 if width else 3), 0) * 0.4, most)
            cost = cost + other
            free = other if width is None else np.maximum(other - 8, 0)
        if last is not None:
            cost = cost + np.minimum(np.abs((a + z) / 2 - last) * 0.03, 6)
        k = int(np.argmin(cost))
        off = float(cost[k] - free[k])
        return (int(a[k]), int(z[k]), off) if off <= BAR_MAX else None

    def _find_by_tone(self, strip: np.ndarray, fish: float) -> tuple[int, int, float] | None:
        """The stretch of the track that is most of all the bar's color and not the track's: for a bar
        without straight ends, like a pile of sand. What else lies on it may cost a little."""
        col = np.median(strip[TONE_ROWS[0]:TONE_ROWS[1]], axis=0)[PAD_X:PAD_X + TRACK_W]
        like = [_off(col - np.median(c, axis=0)) for c in (self.track, self.bar)]
        gain = np.clip(like[0] - like[1], -TONE_CAP, TONE_CAP)
        gain[max(0, int(fish) - PAD_X - self.cover):int(fish) - PAD_X + self.cover + 1] = 0
        total = np.concatenate([[0], np.cumsum(gain)])
        z = int(np.argmax(total - np.minimum.accumulate(total)))
        a = int(np.argmin(total[:z + 1]))
        if not BAR_MIN_W <= z - a <= BAR_MAX_W or total[z] - total[a] < TONE_CAP / 2 * (z - a):
            return None
        return PAD_X + a, PAD_X + z, 0.0

    def _more(self, col: np.ndarray, end: np.ndarray, inner: np.ndarray, way: int, own: np.ndarray) -> np.ndarray:
        """How much of the 40 px past a bar's end has the color it has just inside that end, or the
        color this rod's bar has there."""
        at = end[:, None] + way * np.arange(4, 44)
        there = (at >= PAD_X) & (at < PAD_X + TRACK_W)
        past = col[np.clip(at, 0, STRIP_W - 1)]
        d = _off(past - own)
        bare = _off(past - _along(self.track, TRACK_W)[np.clip(at - PAD_X, 0, TRACK_W - 1)])
        same = (_off(past - col[inner][:, None]) < 9) | ((d < 14) & (d < bare))
        return 40.0 * (same & there).mean(axis=1)

    def _end_costs(self, col: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """How far each column is from being the bar's left end, and its right end (a pixel or two of
        play)."""
        out = []
        for want, first, w in ((self.left, 0, self._end_w[0]), (self.right, -END_N, self._end_w[1])):
            c = np.zeros(STRIP_W, np.float32)
            for i in np.flatnonzero(w > 0.05):
                c += w[i] * np.roll(np.minimum(_off(col - want[i]), CAP), -(first + i))
            c /= w.sum()
            way = -1 if first == 0 else 1
            out.append(np.minimum.reduce([np.roll(c, way * d) for d in (-1, 0, 1, 2)]))
        return out[0], out[1]

    def find_progress(self, strip: np.ndarray) -> float | None:
        """How full the progress bar is: the split where everything left of it looks like this rod's
        filled part and everything right of it like the empty one."""
        if not len(self.fill):
            return None              # filled and empty look alike in its picture
        x0, x1, y0, y1 = self.box
        col = np.median(strip[y0:y1], axis=0)[x0:x1:2]
        n = len(col)
        at = np.arange(n)
        p = np.arange(0, n + 1, 2)
        # The fill's colors stretch with it.
        want = _along(self.fill, n)[np.minimum(at[None] * n // np.maximum(p, 1)[:, None], n - 1)]
        filled = np.minimum(_off(col[None] - want), CAP) * (at[None] < p[:, None])
        bare = _along(self.empty, n)
        looks = [bare]
        end = None
        # An empty part that is black over the wiki's black lets the scene through in game. Only asked
        # when the plain look doesn't fit: a full bar has no empty part to learn the scene from.
        if np.median(bare.max(axis=1)) < DARK:
            def through(last):
                shine = np.median(col[-last:] - bare[-last:], axis=0)
                seen = np.median(bare, axis=0) + shine
                ok = 0 <= shine.min() and shine.max() <= SHINE_MAX and _off(self.fill - seen).min() > SHINE_CLEAR
                return bare + shine if ok else None
            looks += [look for look in [through(n // 6)] if look is not None]
            end = through(n // 26)       # nearly full: only its last few px are still empty

        def fit(look):
            empty = np.minimum(_off(col - look), CAP)
            right = np.concatenate([np.cumsum(empty[::-1])[::-1], [0]])
            costs = (filled.sum(axis=1) + right[p]) / n
            i = int(np.argmin(costs))
            return float(costs[i]), min(1.0, float(p[i]) / n)
        for look in looks:
            cost, full = fit(look)
            if cost <= PROGRESS_MAX:
                if full >= 0.8 and end is not None:
                    # A short empty part costs little, so a bar at 90% passes for a full one.
                    cost, full = min((cost, full), fit(end))
                return full
        return None

    def read_strip(self, strip: np.ndarray, width=None, last_fish=None, last_bar=None, hint=None):
        """(fish, bar left, bar right, progress, cost) in the strip, or None if this isn't the reel."""
        strip = strip.astype(np.float32)
        frame = self.find_frame(strip)
        fish = self.find_fish(strip, last_fish, FISH_CLEAR if frame is None else FISH_CLEAR_FRAMED)
        if fish is None or (frame is not None and fish[1] > FISH_MAX_FRAMED):
            return None
        progress = self.find_progress(strip)
        if frame is not None:
            return fish[0], frame[0], frame[1], progress, fish[1]
        bar = self.find_bar(strip, fish[0], progress, width, last_bar, hint)
        # Mid-reel, a fish line this clear is this rod's even while an effect hides the bar.
        only_fish = (fish[0], None, None, progress, fish[1]) if width and fish[1] <= FISH_ONLY else None
        if bar is None:
            return only_fish
        off = fish[1] + bar[2]
        if width is None and hint and self._sure < 0.4:
            # A stripe of the scene passes for the end of a bar this dark: less so at the right width.
            if off > TOTAL_MAX_DARK[abs(bar[1] - bar[0] - hint) <= 0.06 * hint]:
                return None
        if off > (TOTAL_MAX_LINE if self.dark else TOTAL_MAX) and bar[2] > BAR_SURE:
            # Each near enough, too far off together: another rod's reel, unless it carries on from
            # what was just read.
            same = width and last_bar is not None and off <= TRACKING_MAX \
                and abs(bar[1] - bar[0] - width) <= 0.08 * width \
                and abs((bar[0] + bar[1]) / 2 - last_bar) <= TRACKING_STEP
            if not same:
                return only_fish
        return self._both(strip, fish[0], bar[1] - bar[0]), bar[0], bar[1], progress, off

    def _both(self, strip: np.ndarray, fish: float, bar_w: int) -> float:
        """Where to hold the bar on a reel with two fish: between them when the bar can hold both."""
        other = self.find_fish(strip, second=True) if self.fish2 else None
        if other is None or abs(other[0] - fish) > bar_w - 4 * FISH_HALF:
            return fish
        return (fish + other[0]) / 2


# With the fish outside it a bar turns this color, the further the reel the greener (measured on the
# wiki's clips of Acidgrinder, Trident and the default bar).
DULL = ((0.0, "#4A2425"), (0.28, "#4A322D"), (0.7, "#4A5A3C"), (1.0, "#4A6342"))


def dull(progress: float | None) -> np.ndarray:
    p = 0.4 if progress is None else progress
    cs = _bgr([c for _p, c in DULL])
    return np.array([np.interp(p, [q for q, _c in DULL], cs[:, i]) for i in range(3)], np.float32)


# ------------------------------------------------------------------ which design, and where on screen
@functools.lru_cache(maxsize=1)
def designs() -> tuple[Design, ...]:
    try:
        return tuple(Design.from_json(d) for d in json.loads(DATA.read_text("utf-8"))["designs"])
    except (OSError, ValueError, KeyError, TypeError):
        log.exception("Could not read the rods' reel designs; the usual readers are used")
        return ()


def _name(text: str) -> str:
    """A rod's name without case, signs and the word "rod"."""
    return " ".join(w for w in re.sub(r"[^a-z0-9 ]", "", (text or "").lower()).split() if w not in ("rod", "the"))


@functools.lru_cache(maxsize=64)
def for_rod(rod: str, profile: str = "") -> tuple[Design, ...]:
    """The designs a rod can show (its own and its skins'). When the rod picked has none, the one the
    profile is named after: the rod in the settings is often left on another."""
    name = _name(rod)
    found = tuple(d for d in designs() if name and _name(d.rod) == name)
    if found:
        return found
    words = f" {_name(profile)} "
    return tuple(d for d in designs() if len(_name(d.rod)) >= 5 and f" {_name(d.rod)} " in words)


def read(img: np.ndarray, which: tuple[Design, ...], scale: float = 1.0, origin: tuple[int, int] = (0, 0),
         known: Track | None = None, last_fish: float | None = None, last_bar: float | None = None,
         width: float | None = None, hint: float | None = None) -> ReelReading | None:
    """The reel in `img`, if it is drawn like one of these designs. `origin`: where the picture's
    top-left sits in the game window. `known`: where the track is, once seen; without it the reel is
    looked for where every reel rests, which needs the whole window. last_fish, last_bar (middle) and
    width are the last reading's, in the picture's px, and hint is the width the rod's control gives."""
    if not which or scale <= 0:
        return None
    h, w = img.shape[:2]
    if known is None and origin != (0, 0):
        return None
    middle = w / 2 if known is None else (known.left + known.right) / 2
    order = sorted(which, key=lambda d: -d.seen_at)
    places = {id(d): d.places(img, middle, known, scale, origin[1]) for d in order}
    best = None
    for k in range(2):                   # where the track was just seen, then where it rests
        for d in order:
            if k >= len(places[id(d)]):
                continue
            top, own = places[id(d)][k], scale * d.size
            x0, y0 = middle - STRIP_W / 2 * own, top - PAD_TOP * own
            if x0 < -PAD_X * own or y0 < -PAD_TOP * own or x0 + (PAD_X + TRACK_W) * own > w + 1 \
                    or top + TRACK_H * own > h:
                continue

            def there(x):
                return None if x is None else (x - x0) / own
            r = d.read_strip(_cut(img, x0, y0, own), None if width is None else width / own, there(last_fish),
                             there(last_bar), None if hint is None else hint / scale)
            if r is not None and (best is None or (r[1] is None, r[4]) < (best[0][1] is None, best[0][4])):
                best = r, d, x0, y0, top
            if r is not None and r[1] is not None and last_fish is not None:
                break                # mid-reel the skin doesn't change: the others need no look
        if best is not None:
            break
    if best is None:
        return None
    (fish, left, right, progress, _off), d, x0, y0, top = best
    scale *= d.size
    d.seen_at = time.monotonic()
    t0 = int(round(x0 + PAD_X * scale))
    track = Track(int(round(top)), int(round(top + TRACK_H * scale)), t0, t0 + int(round(TRACK_W * scale)), d.solid)
    if not len(d.fill):
        progress = vision.find_progress(img, track, scale)
    if left is None:
        return ReelReading(track, x0 + fish * scale, None, None, progress, exact=True)
    return ReelReading(track, x0 + fish * scale, int(round(x0 + left * scale)), int(round(x0 + right * scale)),
                       progress, exact=True)


def _cut(img: np.ndarray, x0: float, y0: float, scale: float) -> np.ndarray:
    """The strip around the track at 1080p size; what lies outside the picture repeats its edge."""
    if abs(scale - 1.0) < 1e-3:
        x, y = int(round(x0)), int(round(y0))
        if x >= 0 and y >= 0 and x + STRIP_W <= img.shape[1] and y + STRIP_H <= img.shape[0]:
            return img[y:y + STRIP_H, x:x + STRIP_W, :3]
        rows = np.clip(np.arange(y, y + STRIP_H), 0, img.shape[0] - 1)
        cols = np.clip(np.arange(x, x + STRIP_W), 0, img.shape[1] - 1)
        return img[rows][:, cols, :3]
    m = np.float32([[1 / scale, 0, -x0 / scale], [0, 1 / scale, -y0 / scale]])
    return cv2.warpAffine(img[:, :, :3], m, (STRIP_W, STRIP_H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

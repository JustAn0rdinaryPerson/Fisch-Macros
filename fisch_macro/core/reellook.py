"""A rod's own reel look, learned by calibration, and the reader that uses it.

Every rod draws the reel minigame its own way: a white bar that turns red or orange off the fish, a
rainbow bar, a solid purple track with gold arrows, a pastel bar in a frame, a bar that shrinks while
failing. Instead of guessing each look with hand-written rules, calibration records real reels of the
rod and learns:

- where the track sits (its box, at 1920x1080) and whether it is see-through or solid,
- every width the bar takes (as a share of the track),
- the bar's palette: every color seen inside the bar (white, red, a rainbow, glow, arrows, symbols),
  minus any color that also shows in the track around it, so the palette only ever matches the bar,
- the fish's palette, its width, and the colors where it sticks out above and below the track.

The reader scores each column of the track against those palettes: the bar is the run of bar colored
columns whose width matches a learned width; the fish is a thin run of fish colored columns. When it
finds nothing, the caller falls back to the general reader in vision.py, so a calibrated rod never
reads worse than an uncalibrated one.

Labels to learn from come from two places: the general reader (vision.find_reel), and, for rods it
cannot read, a structure reader that needs no colors at all: the fish is the thin thing that moves
where it sticks out of the track, and the bar is the block around it that differs from what that
spot of the track looks like the rest of the time. Readings with the wrong bar width are dropped.
Then the learned reader labels the frames neither could read, and everything is learned again.

Only plain numbers go in or out (see ReelLook.to_json / from_json); nothing here touches the disk.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field

import cv2
import numpy as np

from fisch_macro.core import reeldesign, vision
from fisch_macro.core.vision import ReelReading, Track, _runs

VERSION = 1
LABELS = 2                  # how the frames a look is learned from are read; 1: a tinted track could pass for the bar
log = logging.getLogger(__name__)

MAX_WIDTHS = 4
MAX_BAR_SHARE = 0.95     # a bar read this wide was the whole track, not the bar
MAX_GROWTH = 1.75        # a bar read this many times wider than the rod's stats give, next to one that fits them,
#                          was the bar and dark track read as one
WIDTH_TOL = 0.14          # a bar reading may be this much (share of its width) off a learned width
BG_LEAK = 0.02            # a bar palette may match at most this share of the track around the bar
MIN_LABELS = 12           # labeled frames needed to learn anything
OUT_ROWS = (3, 11)        # rows above / below the track where a fish line sticks out (at 1080p)
REEL_TRACK_W = 776        # px at 1920x1080: a single reel's track
REEL_TRACK_Y = (0.78, 0.92)
BITS = 3                  # colors are grouped in cubes of 8 x 8 x 8 (B, G, R)
SIDE = 256 >> BITS
MAX_BINS = 6000
EDGE_FISH_W = 4.0         # px at 1080p: thinner than this, a "fish" can be the bar's own border


# ---------------------------------------------------------------------- colors
def _index(px: np.ndarray) -> np.ndarray:
    """The color cube of each pixel (..., 3 BGR)."""
    p = px[..., :3].astype(np.int32) >> BITS
    return (p[..., 0] * SIDE + p[..., 1]) * SIDE + p[..., 2]


def fish_is_an_edge(fish_w: float, fish: Palette, bar: Palette) -> bool:
    """Whether what was learned as the fish is really a thin line of the bar's own frame: far thinner than
    any fish line (7 px and up at 1080p) and with a main color of the bar. It happened on Nate's Blade, whose
    bar has a dark border next to a red glow: the "fish" stayed at the bar's edge and never moved off it."""
    if fish_w >= EDGE_FISH_W or not fish.colors or not bar.colors:
        return False
    rgb = [[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in fish.colors + bar.colors]
    mine, bars = np.array(rgb[:len(fish.colors)]), np.array(rgb[len(fish.colors):])
    return bool((np.abs(mine[:, None] - bars[None]).max(axis=-1) <= 16).any())


def _is_hex(c: str) -> bool:
    return len(c) == 7 and c[0] == "#" and all(ch in "0123456789abcdefABCDEF" for ch in c[1:])


@dataclass
class Palette:
    """A set of colors: every color cube that was seen on a thing (the bar, the fish) and not on what
    is around it. Any number of colors, so a rainbow or a glow fits as well as a plain white bar."""
    bins: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int32))
    colors: list = field(default_factory=list)      # a few main colors, as #RRGGBB, for showing
    _lut: np.ndarray | None = field(default=None, repr=False, compare=False)

    def __bool__(self) -> bool:
        return self.bins.size > 0

    @property
    def lut(self) -> np.ndarray:
        if self._lut is None:
            lut = np.zeros(SIDE ** 3, bool)
            lut[self.bins] = True
            self._lut = lut
        return self._lut

    def match(self, px: np.ndarray) -> np.ndarray:
        if not self:
            return np.zeros(px.shape[:-1], bool)
        return self.lut[_index(px)]

    def to_json(self) -> dict:
        return {"bins": [int(b) for b in self.bins], "colors": list(self.colors)}

    @classmethod
    def from_json(cls, v) -> Palette:
        if not isinstance(v, dict) or not isinstance(v.get("bins"), list):
            return cls()
        bins = [b for b in v["bins"][:MAX_BINS]
                if isinstance(b, int) and not isinstance(b, bool) and 0 <= b < SIDE ** 3]
        colors = v.get("colors") if isinstance(v.get("colors"), list) else []
        colors = [c for c in colors[:8] if isinstance(c, str) and _is_hex(c)]
        return cls(np.unique(np.array(bins, np.int32)), colors)


def _dilate(mask3: np.ndarray) -> np.ndarray:
    """Grows a set of color cubes by one cube each way (shading and anti-aliasing in between)."""
    out = mask3.copy()
    for ax in range(3):
        for d in (-1, 1):
            shifted = np.roll(mask3, d, axis=ax)
            idx = [slice(None)] * 3
            idx[ax] = 0 if d == 1 else SIDE - 1      # no wrapping round from 255 to 0
            shifted[tuple(idx)] = False
            out |= shifted
    return out


def _main_colors(px: np.ndarray, k: int = 6) -> list[str]:
    if px.shape[0] < 10:
        return []
    k = min(k, max(1, px.shape[0] // 30))
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 15, 1.0)
    cv2.setRNGSeed(3)
    _c, labels, centers = cv2.kmeans(px.astype(np.float32), k, None, crit, 1, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.ravel(), minlength=k)
    out = []
    for i in np.argsort(counts)[::-1]:
        if counts[i] >= 0.05 * px.shape[0]:
            b, g, r = (int(round(v)) for v in np.clip(centers[i], 0, 255))
            out.append(f"#{r:02X}{g:02X}{b:02X}")
    return out


def learn_palette(mine: np.ndarray, others: np.ndarray, leak: float = BG_LEAK) -> Palette:
    """The color cubes common on `mine` (pixels, N x 3) and rare on `others` (what surrounds it)."""
    if mine.shape[0] < 20:
        return Palette()
    n = SIDE ** 3
    pm = np.bincount(_index(mine), minlength=n) / mine.shape[0]
    po = np.bincount(_index(others), minlength=n) / max(1, others.shape[0]) if others.shape[0] else np.zeros(n)
    seen = pm >= max(1.5 / mine.shape[0], 0.0004)
    near = _dilate(seen.reshape(SIDE, SIDE, SIDE)).ravel()
    keep = (seen & (po < 0.5 * pm)) | (near & ~seen & (po == 0))
    # Still matching too much of the surroundings: drop the cubes that are most theirs.
    while keep.any() and po[keep].sum() > leak:
        cand = np.flatnonzero(keep & (po > 0))
        if cand.size == 0:
            break
        worst = cand[np.argsort(po[cand] / np.maximum(pm[cand], 1e-6))[::-1][:max(1, cand.size // 10)]]
        keep[worst] = False
    bins = np.flatnonzero(keep).astype(np.int32)
    if bins.size > MAX_BINS:
        bins = bins[np.argsort(pm[bins])[::-1][:MAX_BINS]]
    if pm[bins].sum() < 0.15:     # covers too little of the thing to find it by
        return Palette()
    return Palette(np.sort(bins), _main_colors(mine))


SYMBOL_MAX = 96           # px: the biggest symbol picture kept (Castbound's sword is ~72 px wide)


def _edges(img: np.ndarray) -> np.ndarray:
    """How sharply the picture changes at each pixel: the same for a symbol whatever its color."""
    g = cv2.cvtColor(np.ascontiguousarray(img[..., :3]), cv2.COLOR_BGR2GRAY).astype(np.float32)
    return cv2.magnitude(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3))


@dataclass
class Symbol:
    """A small picture that rides along with the bar (a paw, arrows) or the fish (a cat head).
    dx, dy: where its center sits from the bar's center or the fish line (px at 1080p; for the bar,
    dx is a share of the bar's width)."""
    patch: np.ndarray            # h x w x 3 BGR
    dx: float = 0.0
    dy: float = 0.0
    _edge: np.ndarray | None = field(default=None, repr=False, compare=False)

    @property
    def edge(self) -> np.ndarray:
        if self._edge is None:
            self._edge = _edges(self.patch)
        return self._edge

    def to_json(self) -> dict:
        h, w = self.patch.shape[:2]
        return {"w": int(w), "h": int(h), "px": [int(v) for v in self.patch.reshape(-1)],
                "dx": round(float(self.dx), 3), "dy": round(float(self.dy), 2)}

    @classmethod
    def from_json(cls, v) -> Symbol | None:
        if not isinstance(v, dict):
            return None
        w, h, px = v.get("w"), v.get("h"), v.get("px")
        if not (isinstance(w, int) and isinstance(h, int) and 4 <= w <= SYMBOL_MAX and 4 <= h <= SYMBOL_MAX):
            return None
        if not isinstance(px, list) or len(px) != w * h * 3 or \
                not all(isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 255 for c in px):
            return None
        dx, dy = v.get("dx"), v.get("dy")
        ok = all(isinstance(t, (int, float)) and not isinstance(t, bool) and math.isfinite(t) for t in (dx, dy))
        if not ok or abs(dx) > 200 or abs(dy) > 200:
            return None
        return cls(np.array(px, np.uint8).reshape(h, w, 3), float(dx), float(dy))

    def find(self, img: np.ndarray, scale: float, threshold: float = 0.6) -> tuple[float, float] | None:
        """(x, y) of the symbol's center in img, or None if it is not clearly there."""
        p = self.edge
        if scale != 1.0:
            p = cv2.resize(p, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        if img.shape[0] < p.shape[0] or img.shape[1] < p.shape[1] or p.std() < 1e-3:
            return None
        res = cv2.matchTemplate(_edges(img), p, cv2.TM_CCOEFF_NORMED)
        _mn, mx, _l, loc = cv2.minMaxLoc(res)
        if mx < threshold:
            return None
        return loc[0] + p.shape[1] / 2, loc[1] + p.shape[0] / 2


def _stable_symbol(stack: np.ndarray, min_px: int = 25,
                   strip_lines: bool = False) -> tuple[np.ndarray, tuple[int, int, int, int]] | None:
    """The part of a stack of aligned crops (N x h x w x 3) that is the same in every crop and has
    detail in it: what rides along. strip_lines: ignore long straight lines across the crop (a bar's
    border and frame). Returns (picture, its box x0, y0, x1, y1) or None."""
    if stack.shape[0] < 8:
        return None
    med = np.median(stack, axis=0).astype(np.float32)
    spread = np.median(np.abs(stack.astype(np.float32) - med), axis=0).max(axis=-1)
    detail = _edges(med.astype(np.uint8))
    mask = (spread < 14) & (detail > 60)
    if strip_lines:
        mask[mask.mean(axis=1) > 0.5, :] = False
        mask[:, mask.mean(axis=0) > 0.6] = False
    mask = cv2.dilate(mask.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    if mask.sum() < min_px:
        return None
    n, labels, stats, _c = cv2.connectedComponentsWithStats(mask.astype(np.uint8))
    if n <= 1:
        return None
    i = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    x, y, w, h = (int(stats[i, k]) for k in (cv2.CC_STAT_LEFT, cv2.CC_STAT_TOP, cv2.CC_STAT_WIDTH, cv2.CC_STAT_HEIGHT))
    if stats[i, cv2.CC_STAT_AREA] < min_px or w < 5 or h < 5:
        return None
    pad = 2
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(med.shape[1], x + w + pad), min(med.shape[0], y + h + pad)
    return med[y0:y1, x0:x1].astype(np.uint8), (x0, y0, x1, y1)


# ---------------------------------------------------------------------- the look
@dataclass
class ReelLook:
    """What one rod's reel looks like. Positions are at 1920x1080 inside the game window."""
    track: list[int] = field(default_factory=list)     # left, top, right, bottom (bottom/right exclusive)
    solid: bool = False
    widths: list[float] = field(default_factory=list)  # bar widths, as shares of the track width
    bar: Palette = field(default_factory=Palette)
    bar_on: Palette = field(default_factory=Palette)    # the bar's colors while the fish is inside it
    bar_off: Palette = field(default_factory=Palette)   # ... and while it is outside (many rods recolor it)
    fish: Palette = field(default_factory=Palette)
    fish_out: Palette = field(default_factory=Palette)  # where the fish sticks out of the track
    fish_w: float = 8.0
    bar_symbol: Symbol | None = None    # a symbol drawn on the bar (a paw, arrows)
    fish_symbol: Symbol | None = None   # a symbol that moves with the fish (a cat head)
    reels: int = 0         # reels it was learned from
    frames: int = 0        # labeled frames it was learned from
    score: float = 0.0     # share of reel frames the learned reader could read (last check)
    centered: float = 0.0  # how centered the fish sat in the bar (1 = dead center), last check
    updated_at: float = 0.0
    labels: int = LABELS   # the LABELS it was learned with
    expected: float = 0.0  # bar width the rod's combined stats give (30% + control), 0 if unknown

    @property
    def matches_stats(self) -> bool | None:
        """Whether a learned bar width agrees with the rod's stats. None when there's nothing to compare."""
        if not self.expected or not self.widths:
            return None
        return any(abs(w - self.expected) / self.expected <= WIDTH_TOL for w in self.widths)

    def took_track_for_bar(self, designs: tuple) -> bool:
        """Whether an older version learned the track's color as the bar's with the fish outside it. Seen on a
        reel whose screen turned red because the player died: the tinted track read as the bar."""
        if self.labels >= LABELS or not self.bar_off.colors:
            return False
        off = np.array(vision.hex_to_bgr(self.bar_off.colors[0]), np.float32)

        def far(part: str) -> float:
            return min((float(np.abs(np.median(getattr(d, part), axis=0) - off).max()) for d in designs), default=0.0)
        return far("track") <= 30 and far("bar") >= 45

    @property
    def ready(self) -> bool:
        return len(self.track) == 4 and bool(self.widths) and bool(self.bar)

    def to_json(self) -> dict:
        return {"version": VERSION, "track": list(self.track), "solid": self.solid,
                "widths": [round(w, 4) for w in self.widths], "bar": self.bar.to_json(),
                "bar_on": self.bar_on.to_json(), "bar_off": self.bar_off.to_json(),
                "fish": self.fish.to_json(), "fish_out": self.fish_out.to_json(),
                "fish_w": round(self.fish_w, 2), "reels": self.reels, "frames": self.frames,
                "bar_symbol": self.bar_symbol.to_json() if self.bar_symbol else None,
                "fish_symbol": self.fish_symbol.to_json() if self.fish_symbol else None,
                "score": round(self.score, 4), "centered": round(self.centered, 4),
                "updated_at": self.updated_at, "labels": self.labels, "expected": round(self.expected, 4)}

    @classmethod
    def from_json(cls, d) -> ReelLook | None:
        """Reads a saved look, checking every value (learned.json can be edited by hand)."""
        if not isinstance(d, dict) or d.get("version") != VERSION:
            return None

        def num(v, lo, hi, default):
            ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            return max(lo, min(hi, v)) if ok else default

        track = d.get("track")
        if not (isinstance(track, list) and len(track) == 4):
            return None
        tr = [int(num(v, 0, 8000, -1)) for v in track]
        if min(tr) < 0 or tr[2] - tr[0] < 100 or not 8 <= tr[3] - tr[1] <= 120:
            return None
        if not box_in_place(tr):
            log.warning("This rod's learned reel look was learned on something that is not the reel (the "
                        "hotbar?), so it is dropped. Run Calibrate again to learn the reel.")
            return None
        fish_w = float(num(d.get("fish_w"), 2.0, 60.0, 8.0))
        fish = Palette.from_json(d.get("fish"))
        if fish_is_an_edge(fish_w, fish, Palette.from_json(d.get("bar"))):
            log.warning("This rod's learned reel look took the thin border of your bar for the fish, so it is "
                        "dropped. The macro learns the reel again.")
            return None
        widths = d.get("widths") if isinstance(d.get("widths"), list) else []
        # A bar as wide as the whole track was the track itself read as the bar.
        widths = [float(num(w, 0.03, 1.0, 0.0)) for w in widths[:MAX_WIDTHS]]
        widths = [w for w in widths if w < MAX_BAR_SHARE]
        if not widths:
            return None
        expected = float(num(d.get("expected"), 0.0, 1.0, 0.0))
        if len(_believable(widths, expected)) < len(widths):
            # Its colors came from those readings too, so the dark track counts as bar: no use keeping it.
            log.warning("This rod's learned reel look took part of the dark track for your bar, so it is dropped. "
                        "The macro reads the reel without it, and Calibrate learns it again.")
            return None
        return cls(track=tr, solid=d.get("solid") is True, widths=[w for w in widths if w > 0],
                   bar=Palette.from_json(d.get("bar")), fish=fish,
                   bar_on=Palette.from_json(d.get("bar_on")), bar_off=Palette.from_json(d.get("bar_off")),
                   fish_out=Palette.from_json(d.get("fish_out")),
                   fish_w=fish_w,
                   bar_symbol=Symbol.from_json(d.get("bar_symbol")),
                   fish_symbol=Symbol.from_json(d.get("fish_symbol")),
                   reels=int(num(d.get("reels"), 0, 1e6, 0)), frames=int(num(d.get("frames"), 0, 1e9, 0)),
                   score=float(num(d.get("score"), 0.0, 1.0, 0.0)),
                   centered=float(num(d.get("centered"), 0.0, 1.0, 0.0)),
                   updated_at=float(num(d.get("updated_at"), 0.0, 1e11, 0.0)),
                   labels=int(num(d.get("labels"), 1, 1000, 1)), expected=expected)

    def summary(self) -> str:
        w = ", ".join(f"{v * 100:.0f}%" for v in self.widths)
        extra = "".join(f", {n} symbol" for n, v in (("bar", self.bar_symbol), ("fish", self.fish_symbol)) if v)
        if self.expected:
            w += f" (stats say {self.expected * 100:.0f}%)"
        split = ""
        if self.bar_on or self.bar_off:
            split = (f" (on the fish {', '.join(self.bar_on.colors[:3]) or 'not seen'}, "
                     f"off it {', '.join(self.bar_off.colors[:3]) or 'not seen'})")
        return (f"bar {w} of the track, main colors {', '.join(self.bar.colors[:4]) or 'none'}{split}, "
                f"fish {self.fish_w:.0f} px wide{extra}")

    # ---------------------------------------------------------------- reading
    def track_at(self, scale: float, origin: tuple[int, int] = (0, 0)) -> Track:
        """The learned track, in a picture whose top-left is `origin` inside the game window."""
        left, top, right, bottom = (int(round(v * scale)) for v in self.track)
        return Track(top - origin[1], bottom - origin[1], left - origin[0], right - origin[0], self.solid)

    def read(self, img: np.ndarray, track: Track, scale: float = 1.0,
             last_fish: float | None = None, last_bar: float | None = None) -> ReelReading | None:
        """The reel in `img` at `track` (from track_at, or the last reading). None if this rod's fish
        is not there. A reel still sliding into place is found a few pixels off."""
        best = None
        h = track.bottom - track.top
        if max(vision.track_edges(img, Track(track.top + dy, track.top + dy + h, track.left, track.right), scale)
               for dy in (0, -3, 3, -6, 6)) < vision.EDGE_POOR:
            # No straight track edges there: no reel (or a band of the scene learned by mistake).
            # Reading colors there anyway is how a reel "is seen" when nothing is on screen.
            return None
        for dy in (0, -2, 2, -4, 4, -6, 6):
            t = Track(track.top + dy, track.top + dy + h, track.left, track.right, track.solid)
            r = self._read_at(img, t, scale, last_fish, last_bar)
            if r is not None and r.bar_found:
                return r
            if best is None and r is not None:
                best = r
        return best

    def _read_at(self, img, t: Track, scale, last_fish, last_bar) -> ReelReading | None:
        H, W = img.shape[:2]
        if t.top < 0 or t.bottom > H or t.left < 0 or t.right > W or t.width < 50:
            return None
        if t.solid:
            # Nate's Blade is read by its own fixed colors: its bar grows with every slash, through more
            # sizes than a look keeps.
            blade = vision.find_blade_reel(img, t, scale)
            if blade is not None and blade.bar_found:
                return blade
        q = max(1, (t.bottom - t.top) // 4)
        band = img[t.top + q: t.bottom - q, t.left:t.right, :3]
        fish_x = self._fish(img, t, band, scale, last_fish)
        if fish_x is None:
            fish_x = self._fish_by_symbol(img, t, scale)
        if fish_x is None:
            return None
        bar = self._bar(band, t, scale, fish_x, last_bar)
        if bar is None:
            bar = self._bar_by_symbol(img, t, scale)
        return ReelReading(t, fish_x, bar[0] if bar else None, bar[1] if bar else None,
                           vision.find_progress(img, t, scale))

    def _fish(self, img, t: Track, band, scale, last) -> float | None:
        if not self.fish and not self.fish_out:
            return None
        share = self.fish.match(band).mean(axis=0) if self.fish else None
        out = None
        if self.fish_out:
            a, b = (max(1, int(v * scale)) for v in OUT_ROWS)
            out = np.zeros(band.shape[1])
            for y0, y1 in ((t.top - b, t.top - a), (t.bottom + a, t.bottom + b)):
                if y0 >= 0 and y1 <= img.shape[0]:
                    out = np.maximum(out, self.fish_out.match(img[y0:y1, t.left:t.right]).mean(axis=0))
        if share is not None and out is not None:
            score = np.maximum(share, out) + 0.5 * np.minimum(share, out)
        else:
            score = share if share is not None else out
        fw = self.fish_w * scale
        runs = [r for r in _runs(score >= 0.6, max_gap=1) if max(1.0, 0.3 * fw) <= r[1] - r[0] <= 2.5 * fw + 3]
        if not runs:
            return None

        def rank(r):
            s = float(score[r[0]:r[1]].mean())
            if last is not None:
                s -= abs(t.left + (r[0] + r[1]) / 2 - last) / max(1, t.width)
            return s
        a, z = max(runs, key=rank)
        return t.left + (a + z) / 2

    def _fish_by_symbol(self, img, t: Track, scale) -> float | None:
        """The fish from its symbol, when its colors are hard to see."""
        s = self.fish_symbol
        if s is None:
            return None
        cy = t.top + s.dy * scale
        half = s.patch.shape[0] * scale / 2 + 4
        y0, y1 = int(max(0, cy - half)), int(min(img.shape[0], cy + half))
        x0, x1 = max(0, t.left - int(20 * scale)), min(img.shape[1], t.right + int(20 * scale))
        hit = s.find(img[y0:y1, x0:x1], scale)
        if hit is None:
            return None
        x = x0 + hit[0] - s.dx * scale
        return x if t.left <= x <= t.right else None

    def _bar_by_symbol(self, img, t: Track, scale) -> tuple[int, int] | None:
        """The bar from its symbol (with its first learned width), when its colors are hard to see."""
        s = self.bar_symbol
        if s is None or not self.widths:
            return None
        pad = int(10 * scale)
        y0, y1 = max(0, t.top - pad), min(img.shape[0], t.bottom + pad)
        hit = s.find(img[y0:y1, t.left:t.right], scale)
        if hit is None:
            return None
        w = self.widths[0] * t.width
        cx = t.left + hit[0] - s.dx * w
        a, z = int(round(cx - w / 2)), int(round(cx + w / 2))
        if a < t.left - 4 or z > t.right + 4:
            return None
        return max(t.left, a), min(t.right, z)

    def _bar(self, band, t: Track, scale, fish_x, last) -> tuple[int, int] | None:
        share = self.bar.match(band).mean(axis=0)
        cols = share >= 0.4
        gap = int(max(6, 14 * scale))      # arrows and symbols drawn on the bar
        if fish_x is not None:             # the fish line crosses the bar
            gap = max(gap, int(self.fish_w * scale * 1.6) + 4)
        runs = _runs(cols, max_gap=gap)
        tw = max(1, t.width)
        # A bar can show wider gaps (gradient shades the scene has too, a big symbol): runs next to
        # each other that together make a learned width, mostly filled, count as one bar.
        spans = list(runs)
        longest = max(self.widths) * (1 + WIDTH_TOL) * tw
        for i in range(len(runs)):
            for j in range(i + 1, len(runs)):
                a, z = runs[i][0], runs[j][1]
                if z - a > longest:
                    break
                if cols[a:z].mean() >= 0.6:
                    spans.append((a, z))
        best, best_s = None, None
        for a, z in spans:
            frac = (z - a) / tw
            off = min(abs(frac - w) / w for w in self.widths)
            if off > WIDTH_TOL:
                continue
            s = off - 0.3 * float(share[a:z].mean())
            if last is not None:
                s += 0.5 * abs(t.left + (a + z) / 2 - last) / tw
            if best_s is None or s < best_s:
                best, best_s = (t.left + a, t.left + z), s
        if best is not None:
            best = self._snap(band, t, best)
        return best

    def _snap(self, band, t: Track, bar: tuple[int, int]) -> tuple[int, int]:
        """A bar found shorter than its learned width lost an end to shades the scene has too (a
        gradient's last colors): grow it on the side where a sharp edge sits at the learned width."""
        a, z = bar[0] - t.left, bar[1] - t.left
        W = band.shape[1]
        w = min((v * t.width for v in self.widths), key=lambda v: abs(v - (z - a)))
        short = int(round(w - (z - a)))
        if short < 5:
            return bar
        prof = np.median(band, axis=0).astype(np.int16)
        edge = np.zeros(W)
        edge[2:-2] = np.abs(prof[4:] - prof[:-4]).max(axis=-1)

        def peak(x: int) -> tuple[float, int]:
            lo, hi = max(0, x - 4), min(W, x + 5)
            if hi <= lo:
                return 0.0, x
            i = lo + int(np.argmax(edge[lo:hi]))
            return float(edge[i]), i
        right, left = peak(z + short), peak(a - short)
        if max(right[0], left[0]) < 40:
            return bar
        if right[0] >= left[0]:
            return t.left + a, t.left + right[1]
        return t.left + left[1], t.left + z


# ---------------------------------------------------------------------- learning
@dataclass
class Frame:
    """One recorded frame of a reel. origin: where the picture's top-left sits in the game window.
    track / bar / fish come from a reader (in the picture's own coordinates) and may be missing."""
    img: np.ndarray
    origin: tuple[int, int] = (0, 0)
    track: Track | None = None
    bar: tuple[int, int] | None = None
    fish: float | None = None
    reel: int = 0          # which reel it is from (the scene behind can change between reels)
    known: Track | None = None   # where the macro saw the track while reeling (picture coordinates)
    exact: bool = False    # read by the rod's own fixed colors (vision.find_blade_reel): trusted as it is
    effect: bool = False   # an effect covers part of the bar or fish: not used to learn colors from

    def __post_init__(self):
        self.img = vision.without_pointer(self.img)     # the mouse is no part of a rod's look


def label(img: np.ndarray, origin: tuple[int, int], scale: float, fish_color: str = "#454958",
          tolerance: int = 25, style: str = "", known: Track | None = None, designs: tuple = (),
          expected: float | None = None) -> Frame:
    """A frame labeled by the general reader (whatever it can read of it). `known`: where the track
    was seen while reeling; the track search alone can miss it in a small cut-out over a busy scene.
    `designs`: how this rod draws its reel, when known (core/reeldesign.py): that goes first.
    `expected`: the share of the track the rod's stats give the bar."""
    f = Frame(img, origin)
    img = f.img
    try:
        r = reeldesign.read(img, designs, scale, origin, known,
                            hint=expected * reeldesign.TRACK_W * scale if expected else None) if designs else None
        if r is None:
            r = vision.find_reel(img, fish_color, tolerance, scale, known, style=style)
    except (ValueError, IndexError):
        r = None
    if r is not None and not box_in_place(_base_box(r.track, origin, scale)):
        r = None            # the hotbar or another strip read as a track: not the reel
    if r is not None:
        f.track, f.fish, f.exact, f.effect = r.track, r.fish_x, r.exact, r.effect
        if r.bar_found:
            f.bar = (int(r.bar_left), int(r.bar_right))
            if designs and r.exact and _swapped(img, r, designs, scale):
                f.bar = None
    return f


def _swapped(img: np.ndarray, r: ReelReading, designs: tuple, scale: float) -> bool:
    """Whether the track beside the bar was read as a bar that lost the fish. When a red or dark screen tints
    the reel (the player died), neither has the design's colors any more, but what is around the fish still
    differs from the rest the way the bar differs from the track."""
    if r.bar_left <= r.fish_x <= r.bar_right:
        return False
    t = r.track
    q = (t.bottom - t.top) // 4
    row = np.median(img[t.top + q:t.bottom - q, :, :3], axis=0).astype(np.float32)
    x, near, far = int(r.fish_x), int(12 * scale), int(34 * scale)
    around = np.concatenate([row[max(t.left, x - far):max(t.left, x - near)], row[x + near:min(t.right, x + far)]])
    bar = row[int(r.bar_left) + near // 2:int(r.bar_right) - near // 2]
    if not len(around) or not len(bar):
        return False
    step = np.median(bar, axis=0) - np.median(around, axis=0)
    ways = [np.median(d.bar, axis=0) - np.median(d.track, axis=0) for d in designs]
    return all(float(way @ way) >= 30 ** 2 and float(step @ way) < -0.2 * float(way @ way) for way in ways)


def _base_box(t: Track, origin: tuple[int, int], scale: float) -> list[float]:
    """A track in a picture at `origin`, as [left, top, right, bottom] at 1920x1080 in the window."""
    s = max(scale, 1e-6)
    return [(t.left + origin[0]) / s, (t.top + origin[1]) / s, (t.right + origin[0]) / s, (t.bottom + origin[1]) / s]


def box_in_place(box) -> bool:
    """Whether a track box (at 1920x1080) has a single reel's length and height on screen. A look
    learned on the hotbar (it happened) read the hotbar as the reel on every cast after."""
    w = box[2] - box[0]
    cy = (box[1] + box[3]) / 2
    return vision.REEL_W_RANGE[0] * REEL_TRACK_W <= w <= vision.REEL_W_RANGE[1] * REEL_TRACK_W \
        and vision.REEL_REST_Y[0] * 1080 <= cy <= vision.REEL_REST_Y[1] * 1080


def _sample(px: np.ndarray, n: int, rng: np.random.Generator) -> np.ndarray:
    px = px.reshape(-1, 3)
    if px.shape[0] > n:
        px = px[rng.choice(px.shape[0], n, replace=False)]
    return px


def _width_modes(widths: list[float], expected: float | None = None) -> list[float]:
    """The bar widths a rod uses: the peaks of the readings' widths with real support. `expected` (the
    width the rod's stats give) keeps a peak at that width even when it is smaller than the 35% a second
    width needs otherwise: the stats say the bar really takes that size."""
    widths = [v for v in widths if v < MAX_BAR_SHARE]
    if not widths:
        return []
    w = np.sort(np.array(widths))
    modes: list[list[float]] = []
    for v in w:
        if modes and v <= np.median(modes[-1]) * (1 + WIDTH_TOL * 0.7):
            modes[-1].append(float(v))
        else:
            modes.append([float(v)])
    need = max(3, int(0.1 * len(w)))
    out = _believable([float(np.median(m)) for m in modes if len(m) >= need], expected)
    support = {m: sum(1 for v in w if abs(v - m) / m <= WIDTH_TOL) for m in out}
    out.sort(key=lambda m: -support[m])
    # A second width only with real backing: misreads of one kind can pile up a small peak too.
    keep = [m for m in out if support[m] >= 0.35 * support[out[0]]] if out else []
    if expected and not any(_near(m, expected) for m in keep):
        keep += [m for m in out if _near(m, expected)][:1]
    return keep[:MAX_WIDTHS]


def _believable(widths: list[float], expected: float | None) -> list[float]:
    """Without the widths far over what the rod's stats give, when another one fits the stats. The Requiem's
    bar turns as dark as the track with the fish outside it, and a calibration took both together for a second
    size of the bar, 75% beside the real 42%: from then on the bar was steered around the wrong middle."""
    if not expected or not any(_near(w, expected) for w in widths):
        return widths
    return [w for w in widths if w <= MAX_GROWTH * expected]


def _near(width: float, expected: float) -> bool:
    return abs(width - expected) / expected <= WIDTH_TOL


def _median_width(frames: list[Frame]) -> float:
    return float(np.median([(f.bar[1] - f.bar[0]) / max(1, f.track.width) for f in frames]))


def _consensus_track(frames: list[Frame], scale: float) -> tuple[list[int], bool] | None:
    boxes = [(f.track.left + f.origin[0], f.track.top + f.origin[1], f.track.right + f.origin[0],
              f.track.bottom + f.origin[1], f.track.solid) for f in frames if f.track is not None]
    if len(boxes) < max(3, len(frames) // 5):
        return None
    arr = np.array([b[:4] for b in boxes], np.float64)
    med = np.median(arr, axis=0)
    # Only boxes near the usual spot: a reel still sliding into place sits lower.
    near = np.abs(arr[:, 1] - med[1]) <= 6 * scale
    if near.any():
        med = np.median(arr[near], axis=0)
    solid = sum(b[4] for b in boxes) > len(boxes) / 2
    return [int(round(v / scale)) for v in med], solid


def locate_track(frames: list[Frame], scale: float, screen_h: int | None = None) -> list[int] | None:
    """Where the track is, with no colors at all: the rows where things keep moving sideways (the
    bar and the fish) in the usual spot of a reel. Returns [left, top, right, bottom] at 1080p."""
    imgs = [f for f in frames if f.img is not None]
    if len(imgs) < 8 or any(f.origin != imgs[0].origin for f in imgs):
        return None
    h0 = min(f.img.shape[0] for f in imgs)
    w0 = min(f.img.shape[1] for f in imgs)
    ox, oy = imgs[0].origin
    # How much each pixel changes during each reel (the scene behind can differ between reels),
    # and the average picture of each reel (where the track's top and bottom edges stay put).
    moving = np.zeros((h0, w0), np.float32)
    edges = np.zeros(h0, np.float32)
    full_w = REEL_TRACK_W * scale
    cx = w0 / 2                    # a single reel is centered in the game window
    x0, x1 = int(max(0, cx - full_w / 2)), int(min(w0, cx + full_w / 2))
    reels = sorted({f.reel for f in imgs})
    for reel in reels:
        mine = [f for f in imgs if f.reel == reel]
        step = max(1, len(mine) // 40)
        gray = np.stack([cv2.cvtColor(np.ascontiguousarray(f.img[:h0, :w0, :3]), cv2.COLOR_BGR2GRAY)
                         for f in mine[::step]]).astype(np.float32)
        moving += gray.std(axis=0) / len(reels)
        mean = gray.mean(axis=0)[:, x0:x1]
        e = np.zeros(h0, np.float32)
        e[1:] = np.median(np.abs(np.diff(mean, axis=0)), axis=1)    # an edge all along the track
        edges += e / len(reels)
    rows = moving[:, x0:x1].mean(axis=1)
    sh = screen_h or h0 + oy
    lo = max(1, int(REEL_TRACK_Y[0] * sh) - oy - int(30 * scale))
    hi = min(h0, int(REEL_TRACK_Y[1] * sh) - oy)
    if hi - lo < 10 or rows[lo:hi].max() < 4:
        return None
    # The track: a band where things keep moving, between a top and a bottom edge that do not.
    peaks = [y for y in range(lo, hi) if edges[y] >= 3 and edges[y] >= edges[y - 1] and
             (y + 1 >= h0 or edges[y] >= edges[y + 1])]
    best, best_s = None, 0.0
    for a in peaks:
        for b in peaks:
            if not 20 * scale <= b - a <= 50 * scale:
                continue
            inner = rows[a + 2: b - 1].mean()
            outer = max(rows[max(0, a - 6): a - 1].mean(), rows[b + 1: b + 6].mean())
            sc = (inner - outer) * min(edges[a], edges[b])
            if sc > best_s:
                best, best_s = (a, b), sc
    if best is None:
        return None
    top, bottom = best
    return [int(round((x0 + ox) / scale)), int(round((top + oy) / scale)),
            int(round((x1 + ox) / scale)), int(round((bottom + oy) / scale))]


def structure_labels(frames: list[Frame], look: ReelLook, scale: float) -> list[Frame]:
    """Structure labels for each reel's frames on their own (see _structure_labels)."""
    out: list[Frame] = []
    for reel in sorted({f.reel for f in frames}):
        out += _structure_labels([f for f in frames if f.reel == reel], look, scale)
    return out


def _structure_labels(frames: list[Frame], look: ReelLook, scale: float) -> list[Frame]:
    """Labels frames with no colors known: the fish is the thin thing that moves where it sticks out
    above or below the track, the bar is the block around the fish that looks unlike that stretch of
    the track does when the bar is elsewhere."""
    a_out, b_out = (max(1, int(v * scale)) for v in OUT_ROWS)
    ts = [look.track_at(scale, f.origin) for f in frames]
    ok = [i for i, t in enumerate(ts) if t.top - b_out >= 0 and t.bottom + b_out <= frames[i].img.shape[0]
          and t.left >= 0 and t.right <= frames[i].img.shape[1]]
    if len(ok) < MIN_LABELS:
        return []
    W = min(ts[i].width for i in ok)
    q = max(1, (ts[ok[0]].bottom - ts[ok[0]].top) // 4)

    def strips(i):
        f, t = frames[i], ts[i]
        img = f.img[:, t.left:t.left + W, :3].astype(np.int16)
        band = np.median(img[t.top + q: t.bottom - q], axis=0)          # W x 3
        return band, img[t.top - b_out: t.top - a_out], img[t.bottom + a_out: t.bottom + b_out]

    data = [strips(i) for i in ok]
    bands = np.stack([d[0] for d in data]).astype(np.float32)   # N x W x 3
    above = np.stack([d[1] for d in data])                       # N x rows x W x 3
    below = np.stack([d[2] for d in data])
    # The fish: where it sticks out, the screen differs from the usual (median) picture of that spot.
    out_bg = [np.median(s, axis=0) for s in (above, below)]
    fish_xs: list[float | None] = []
    fw_max = 45 * scale
    for n in range(len(ok)):
        diff = np.zeros(W)
        for s, bg in zip((above, below), out_bg):
            diff = np.maximum(diff, (np.abs(s[n] - bg).max(axis=-1) > 40).mean(axis=0))
        runs = [r for r in _runs(diff >= 0.6, max_gap=1) if 2 * scale <= r[1] - r[0] <= fw_max]
        fish_xs.append((sum(max(runs, key=lambda r: diff[r[0]:r[1]].sum())) / 2) if runs else None)
    # The bar: its two ends are sharp color changes along the track that move (an edge that stays
    # put belongs to the scene behind a see-through track). Arrows and symbols on the bar make
    # moving edges too, so of all the pairs of moving edges around the fish, the one is taken whose
    # width turns up in the most frames: the bar's width.
    d = max(2, int(2 * scale))
    edge = np.zeros(bands.shape[:2], np.float32)
    edge[:, d:-d] = np.abs(bands[:, 2 * d:] - bands[:, :-2 * d]).max(axis=-1)
    moving = edge - np.median(edge, axis=0)
    fw_half = int(fw_max / 2)
    cands: list[list[tuple[int, int]]] = []
    for n in range(len(ok)):
        fx = fish_xs[n]
        if fx is None:
            cands.append([])
            continue
        e = moving[n]
        peak = (e > 25) & (e >= np.roll(e, 1)) & (e >= np.roll(e, -1))
        c = int(fx)
        xs = [x for x in np.flatnonzero(peak) if abs(x - c) > fw_half]
        lefts = [0] + [x for x in xs if x < c]
        rights = [x for x in xs if x > c] + [W]
        cands.append([(l, r) for l in lefts for r in rights if r - l >= 0.08 * W])
    grid = np.arange(0.08, 0.98, 0.01)
    support = np.zeros(grid.size)
    for pairs in cands:
        hit = np.zeros(grid.size, bool)
        for l, r in pairs:
            hit |= np.abs((r - l) / W - grid) <= 0.012
        support += hit
    labels: list[tuple[int, int] | None] = [None] * len(ok)
    if support.max() >= MIN_LABELS:
        # Symbols and arrows on the bar split it into parts that fit around the fish as often as
        # the whole bar does: of the widths that fit about as often as the best, take the widest.
        best = float(grid[np.flatnonzero(support >= 0.85 * support.max()).max()])
        for n, pairs in enumerate(cands):
            fits = [p for p in pairs if abs((p[1] - p[0]) / W - best) <= 0.02]
            if fits:
                labels[n] = min(fits, key=lambda p: abs((p[1] - p[0]) / W - best))
    out = []
    for n, i in enumerate(ok):
        if labels[n] is None or fish_xs[n] is None:
            continue
        t = ts[i]
        out.append(Frame(frames[i].img, frames[i].origin, t, (t.left + labels[n][0], t.left + labels[n][1]),
                         t.left + fish_xs[n], frames[i].reel))
    return out


def learn(frames: list[Frame], scale: float = 1.0, old: ReelLook | None = None,
          seed: int = 7, screen_h: int | None = None, expected: float | None = None) -> ReelLook | None:
    """Learns a rod's reel look from recorded frames (see the module's notes). `old` adds its reads
    of frames nobody else could read. `expected` is the bar width (share of the track) the rod's combined
    stats give: a reference point when the readers disagree about the bar's size. Returns None if there
    is too little to go on."""
    rng = np.random.default_rng(seed)
    found = _consensus_track(frames, scale)
    moved = locate_track(frames, scale, screen_h)
    if found is not None:
        box, solid = found
        if moved is not None and abs(moved[1] - box[1]) > 6:
            # The general reader and the movement disagree on where the track is: keep the spot
            # where the shape reader finds the bar and fish in more frames.
            n_found = len(structure_labels(frames, ReelLook(track=list(box), solid=solid), scale))
            if len(structure_labels(frames, ReelLook(track=list(moved)), scale)) > max(MIN_LABELS, n_found):
                box, solid = moved, False
    elif old is not None and old.ready:
        box, solid = old.track, old.solid
    elif moved is not None:
        box, solid = moved, False
    else:
        return None
    if not box_in_place(box):
        if moved is not None and box_in_place(moved):
            box, solid = moved, False
        else:
            return None
    base = ReelLook(track=list(box), solid=solid)

    def at(f: Frame) -> Track:
        return base.track_at(scale, f.origin)

    labeled = [Frame(f.img, f.origin, at(f), f.bar, f.fish, f.reel, exact=f.exact, effect=f.effect) for f in frames
               if f.bar is not None and f.fish is not None]
    if old is not None and old.ready:
        for f in frames:
            if f.bar is None:
                r = old.read(f.img, at(f), scale)
                if r is not None and r.bar_found:
                    labeled.append(Frame(f.img, f.origin, r.track, (r.bar_left, r.bar_right), r.fish_x, f.reel))
    # Exact readings need no second opinion: the shape reader would take the spiked wheel that turns
    # around Nate's Blade's bar for a part of it.
    exact = bool(labeled) and sum(f.exact for f in labeled) >= 0.5 * len(labeled)
    if exact:
        labeled = [f for f in labeled if f.exact]
    by_shape = [] if exact else structure_labels(frames, base, scale)
    labeled = _pick_labels(labeled, by_shape, scale, expected)
    look = _learn_from(base, labeled, frames, scale, rng, expected)
    # Poor readings: also try the shape readings alone and with the others, and keep whichever
    # look reads the recorded reels better.
    if look is None or look.score < 0.97:
        have = {id(f.img) for f in labeled}
        for extra in (by_shape, labeled + [f for f in by_shape if id(f.img) not in have]):
            alt = _learn_from(base, extra, frames, scale, rng, expected)
            if alt is not None and (look is None or alt.score > look.score + 0.01):
                look = alt
    if look is not None:
        look.reels = old.reels if old else 0
        look.expected = float(expected or 0.0)
    return look


def _pick_labels(general: list[Frame], shape: list[Frame], scale: float,
                 expected: float | None = None) -> list[Frame]:
    """The general reader's labels, unless the shape reader keeps finding a bigger bar around them:
    then the general reader only saw part of the bar (a pastel end that blends into a pale track),
    and the shape reader's labels are used."""
    if not general or not shape:
        return general or shape
    by_img = {id(f.img): f for f in shape}
    both = [(g, by_img[id(g.img)]) for g in general if id(g.img) in by_img]
    if len(both) < MIN_LABELS or len(shape) < 0.5 * len(general):
        return general
    tol = 6 * scale
    agree = sum(abs(g.bar[0] - s.bar[0]) <= tol and abs(g.bar[1] - s.bar[1]) <= tol for g, s in both)
    if agree >= 0.7 * len(both):
        return general
    if expected:
        # The readers disagree: if only one of them sees a bar the size the rod's stats give, trust it.
        g_ok, s_ok = _near(_median_width(general), expected), _near(_median_width(shape), expected)
        if g_ok != s_ok:
            return general if g_ok else shape
    inside = sum(s.bar[0] - tol <= g.bar[0] and g.bar[1] <= s.bar[1] + tol for g, s in both)
    return shape if inside >= 0.6 * len(both) else general


def _learn_from(base: ReelLook, labeled: list[Frame], frames: list[Frame], scale: float,
                rng: np.random.Generator, expected: float | None = None) -> ReelLook | None:
    look = ReelLook(track=list(base.track), solid=base.solid)
    tw = max(1.0, (base.track[2] - base.track[0]) * scale)
    widths = _width_modes([(f.bar[1] - f.bar[0]) / tw for f in labeled], expected)
    if not widths:
        return None
    good = [f for f in labeled if min(abs((f.bar[1] - f.bar[0]) / tw - w) / w for w in widths) <= WIDTH_TOL]
    if len(good) < MIN_LABELS:
        return None
    look.widths = widths
    _palettes(look, good, scale, rng)
    if not look.bar or fish_is_an_edge(look.fish_w, look.fish, look.bar):
        return None
    # Second pass: the learned reader labels the frames that were not labeled yet, and the palettes
    # are learned again from everything. This is how it catches shades the first readers missed.
    have = {id(f.img) for f in good}
    exact = all(f.exact for f in good)
    more = []
    for f in frames:
        if id(f.img) not in have:
            r = look.read(f.img, look.track_at(scale, f.origin), scale)
            if r is not None and r.bar_found:
                more.append(Frame(f.img, f.origin, r.track, (r.bar_left, r.bar_right), r.fish_x, f.reel,
                                  exact=r.exact, effect=r.effect))
    if more:
        _palettes(look, good + more, scale, rng)
    look.frames = len(good) + len(more)
    if not exact:             # nothing to find by a symbol, and the wheel would be taken for one
        _symbols(look, good + more, scale)
    look.score, look.centered = check(look, frames, scale)
    return look


def _symbols(look: ReelLook, good: list[Frame], scale: float) -> None:
    """The symbol on the bar and the one that moves with the fish: whatever stays put relative to
    them in every frame while the scene behind changes."""
    look.bar_symbol = look.fish_symbol = None
    if len(good) < 8:
        return
    # On the bar: crops lined up on the bar's center, as wide as the narrowest bar.
    main = look.widths[0]
    on_main = [f for f in good if abs((f.bar[1] - f.bar[0]) / max(1, f.track.width) - main) / main <= WIDTH_TOL]
    if len(on_main) >= 8:
        w = min(f.bar[1] - f.bar[0] for f in on_main) - int(4 * scale)
        pad = int(10 * scale)
        crops = []
        for f in on_main[:80]:
            c = int(round((f.bar[0] + f.bar[1]) / 2))
            x0, y0 = c - w // 2, f.track.top - pad
            if x0 < 0 or y0 < 0 or x0 + w > f.img.shape[1] or f.track.bottom + pad > f.img.shape[0]:
                continue
            crop = f.img[y0: f.track.bottom + pad, x0: x0 + w, :3].copy()
            fc = int(round(f.fish)) - x0           # the fish line is not part of the bar
            if -20 < fc < w + 20:
                crop[:, max(0, fc - int(look.fish_w * scale)): max(0, fc + int(look.fish_w * scale) + 1)] = 0
            crops.append(crop)
        found = _stable_symbol(np.stack(crops), strip_lines=True) if len(crops) >= 8 else None
        if found is not None:
            pic, (x0, y0, x1, y1) = found
            if pic.shape[1] <= SYMBOL_MAX * scale and pic.shape[0] <= SYMBOL_MAX * scale:
                pic = _to_1080(pic, scale)
                look.bar_symbol = Symbol(pic, ((x0 + x1) / 2 - w / 2) / max(1, w),
                                         ((y0 + y1) / 2 - pad) / scale)
    # With the fish: crops lined up on the fish line, above and below the track.
    half, up, down = int(36 * scale), int(80 * scale), int(50 * scale)
    crops = []
    for f in good[:80]:
        c = int(round(f.fish))
        y0, y1 = f.track.top - up, f.track.bottom + down
        if c - half < 0 or y0 < 0 or c + half > f.img.shape[1] or y1 > f.img.shape[0]:
            continue
        crop = f.img[y0:y1, c - half: c + half, :3].copy()
        crop[up - 1: up + (f.track.bottom - f.track.top) + 1] = 0     # the track itself (and the bar on it)
        crops.append(crop)
    found = _stable_symbol(np.stack(crops), min_px=int(40 * scale * scale)) if len(crops) >= 8 else None
    if found is not None:
        pic, (x0, y0, x1, y1) = found
        th = good[0].track.bottom - good[0].track.top
        # A plain line through the track is no symbol, but a shape much wider than the fish line
        # that crosses it is one (Castbound's sword sticks out far above and a little below).
        crosses = y0 < up and y1 > up + th
        wide = pic.shape[1] >= max(24 * scale, 2.2 * look.fish_w * scale)
        if pic.shape[1] <= SYMBOL_MAX * scale and pic.shape[0] <= SYMBOL_MAX * scale \
                and (wide or not crosses):
            look.fish_symbol = Symbol(_to_1080(pic, scale), ((x0 + x1) / 2 - half) / scale,
                                      ((y0 + y1) / 2 - up) / scale)


def _to_1080(pic: np.ndarray, scale: float) -> np.ndarray:
    if scale == 1.0:
        return pic
    h, w = pic.shape[:2]
    return cv2.resize(pic, (max(4, int(round(w / scale))), max(4, int(round(h / scale)))), interpolation=cv2.INTER_AREA)


def _palettes(look: ReelLook, good: list[Frame], scale: float, rng: np.random.Generator) -> None:
    bar_px, bg_px, fish_px, out_px, scene_px = [], [], [], [], []
    on_px, off_px = [], []      # the bar with the fish inside it / outside it
    a_out, b_out = (max(1, int(v * scale)) for v in OUT_ROWS)
    good = [f for f in good if not f.effect] or good      # a slash's red is no color of the bar or fish
    per = max(40, 12000 // max(1, len(good)))
    for f in good:
        t = f.track
        q = max(1, (t.bottom - t.top) // 4)
        band = f.img[t.top + q: t.bottom - q, t.left:t.right, :3]
        if band.size == 0:
            continue
        a, z = int(f.bar[0] - t.left), int(f.bar[1] - t.left)
        fc = int(round(f.fish - t.left))
        pad = max(2, int(3 * scale))
        fhalf = max(2, int(look.fish_w * scale * 0.8))
        fish_cols = np.zeros(band.shape[1], bool)
        fish_cols[max(0, fc - fhalf - pad): fc + fhalf + pad + 1] = True
        inside = np.zeros(band.shape[1], bool)
        inside[max(0, a + pad): max(0, z - pad)] = True
        outside = np.ones(band.shape[1], bool)
        outside[max(0, a - pad): z + pad] = False
        mine = _sample(band[:, inside & ~fish_cols], per, rng)
        bar_px.append(mine)
        margin = max(2, int(4 * scale))
        (on_px if a + margin <= fc <= z - margin else off_px if (fc < a or fc > z) else []).append(mine)
        bg_px.append(_sample(band[:, outside & ~fish_cols], per, rng))
        core = slice(max(0, fc - 1), fc + 2)
        fish_px.append(_sample(band[:, core], 30, rng))
        for y0, y1 in ((t.top - b_out, t.top - a_out), (t.bottom + a_out, t.bottom + b_out)):
            if y0 >= 0 and y1 <= f.img.shape[0]:
                strip = f.img[y0:y1, t.left:t.right, :3]
                out_px.append(_sample(strip[:, core], 20, rng))
                scene_px.append(_sample(strip[:, ~fish_cols], per // 3, rng))

    def cat(parts):
        parts = [p for p in parts if p.size]
        return np.concatenate(parts) if parts else np.zeros((0, 3), np.uint8)
    bar, bg, fish, out, scene = (cat(p) for p in (bar_px, bg_px, fish_px, out_px, scene_px))
    # A bar color must not show in the track around the bar (a see-through track shows the scene).
    look.bar = learn_palette(bar, bg)
    # The same apart for the fish inside and outside the bar: many rods recolor the bar when the fish
    # leaves it (white -> brown, Castbound's rainbow -> dark grey). Shown in the calibration notes.
    look.bar_on = learn_palette(cat(on_px), bg)
    look.bar_off = learn_palette(cat(off_px), bg)
    look.fish = learn_palette(fish, cat([bg, bar]), 0.01)
    look.fish_out = learn_palette(out, scene, 0.01)
    # The fish's width: the run of fish colored columns around its center.
    widths = []
    if look.fish:
        for f in good[:80]:
            t = f.track
            q = max(1, (t.bottom - t.top) // 4)
            m = look.fish.match(f.img[t.top + q: t.bottom - q, t.left:t.right]).mean(axis=0) >= 0.6
            fc = int(round(f.fish - t.left))
            for a, z in _runs(m, max_gap=1):
                if a <= fc + 1 and z >= fc - 1:
                    widths.append(z - a)
                    break
    if widths:
        look.fish_w = float(np.clip(np.median(widths) / scale, 2.0, 60.0))


def check(look: ReelLook, frames: list[Frame], scale: float = 1.0) -> tuple[float, float]:
    """(share of the frames that the look reads in full, how centered the fish was in the bar on
    those: 1 at the bar's middle, 0 at or past its edge)."""
    seen = read = 0
    cent = []
    for f in frames:
        seen += 1
        r = look.read(f.img, look.track_at(scale, f.origin), scale)
        if r is not None and r.bar_found:
            read += 1
            cent.append(centered_share(r.fish_x, r.bar_left, r.bar_right))
    if not seen:
        return 0.0, 0.0
    return read / seen, float(np.mean(cent)) if cent else 0.0


def centered_share(fish_x: float, bar_left: float, bar_right: float) -> float:
    """1 with the fish at the bar's middle, 0 at its edge or outside."""
    half = max(1e-6, (bar_right - bar_left) / 2)
    return max(0.0, 1 - abs(fish_x - (bar_left + bar_right) / 2) / half)

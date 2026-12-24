"""Learns how the cast power bar and the shake button look while calibrating, and reads them with it.

Power bar: calibration measures the bar's length, how tall its green Perfect zone is, and how bright
its empty and filled parts are. While casting, the general finder (vision.find_power_bar) still
places the bar; the learned look then reads the white fill right where the zone ends. That keeps
seeing the moment the fill touches the zone when something is drawn over the bar (the dark smear
behind the text over your head) or the scene swallows the green zone (snow, glowing stripes, green
ground), which the general finder misses. It only ever adds a "touching" reading: it never stops
the general finder from seeing one.

Shake button: calibration keeps the light parts of the button (its ring and SHAKE writing) as a small
picture. When the general finder sees no button, the screen is matched against that picture, which
still finds a button whose ring is cut by the mouse pointer or a bright effect.

Both are learned only from what the general finders saw, never from their own finds, and are saved
in the rod's learned values (learned.json), next to its reel look.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import cv2
import numpy as np

from fisch_macro.core import vision

log = logging.getLogger("fisch_macro")

POWER_SAMPLES = 4          # power bar frames needed to learn the bar
POWER_SAMPLES_MAX = 24
SHAKE_SAMPLES = 3          # shake buttons needed to learn the button
SHAKE_SAMPLES_MAX = 12
SHAKE_MATCH = 0.8          # a match must be this close to how well the learned buttons matched


# ------------------------------------------------------------------ power bar
@dataclass
class PowerLook:
    length: float          # top of the zone to the bottom of the bar, px at 1080p
    zone_h: float          # height of the green Perfect zone, px at 1080p
    empty: float           # brightness of the empty part of the bar
    fill: float            # brightness of the white fill
    samples: int = 0

    def to_json(self) -> dict:
        return {"length": round(self.length, 1), "zone_h": round(self.zone_h, 1), "empty": round(self.empty, 1),
                "fill": round(self.fill, 1), "samples": int(self.samples)}

    @classmethod
    def from_json(cls, d) -> PowerLook | None:
        if not isinstance(d, dict):
            return None
        try:
            look = cls(float(d["length"]), float(d["zone_h"]), float(d["empty"]), float(d["fill"]),
                       int(d.get("samples", 0)))
        except (KeyError, TypeError, ValueError):
            return None
        if not (120 <= look.length <= 450 and 2 <= look.zone_h <= 60 and 0 <= look.empty <= 255
                and 0 <= look.fill <= 255 and look.fill - look.empty >= 30):
            return None
        return look


def _bar_column(img: np.ndarray, x: int, y0: int, y1: int, half: int) -> np.ndarray:
    h, w = img.shape[:2]
    y0, y1 = max(0, y0), min(h, y1)
    return img[y0:y1, max(0, x - half):min(w, x + half + 1), :3].astype(np.int16)


def _outline_cols(img: np.ndarray, x: int, top: int, bottom: int, scale: float) -> tuple[int, int] | None:
    """The x of the bar's thin dark outline on its left and right: the darkest column a few pixels
    out from its middle on each side, over the lower part of the bar (below its zone)."""
    h, w = img.shape[:2]
    y0, y1 = max(0, top + int((bottom - top) * 0.3)), min(h, bottom)
    if y1 - y0 < 10:
        return None
    lo, hi = max(2, int(round(3 * scale))), int(round(9 * scale)) + 1
    out = []
    for sign in (-1, 1):
        best, best_v = None, 1e9
        for d in range(lo, hi):
            c = x + sign * d
            if not 0 <= c < w:
                continue
            v = float(np.median(img[y0:y1, c, :3].max(axis=1)))
            if v < best_v:
                best, best_v = c, v
        if best is None or best_v > 70:
            return None
        out.append(best)
    return out[0], out[1]


def _greenish(px: np.ndarray, lift: int) -> np.ndarray:
    """px: (..., 3) BGR int16. Green-tinted pixels (g clearly above r and b)."""
    return (px[..., 1] >= px[..., 2] + lift) & (px[..., 1] >= px[..., 0] + lift)


def measure_zone(img: np.ndarray, x: int, top: int, bottom: int, scale: float) -> int | None:
    """Height of the green Perfect zone at the top of the bar, in rows, or None when there is no
    clear green at the top.

    Some rods draw the zone as green fading to almost black (Toxinburst Rod: ~19 rows at 1080p, only
    the top ~6 of them clearly green), with the bar's outline green along the zone and black below
    it. Counting only the clearly green rows put the zone's end 13 rows too high, so the fill, which
    stops right under the dark part, never looked as if it touched the zone. The zone runs while the
    inside is green or the outline beside it is still green-tinted."""
    h = img.shape[0]
    s = scale
    reach = int(round(32 * s))
    y1 = min(h, top + reach, bottom)
    if top < 0 or y1 - top < 4:
        return None
    half = max(1, int(round(2 * s)))
    col = _bar_column(img, x, top, y1, half)
    green = (((col[..., 1] >= 100) & _greenish(col, 35)).mean(axis=1) >= 0.4)
    head = int(round(4 * s)) + 1
    if not green[:head].any():
        return None
    z = int(np.argmax(green))
    while z < len(green) and green[z]:
        z += 1
    cols = _outline_cols(img, x, top, bottom, s)
    if cols is not None:
        rows = img[top:y1, list(cols), :3].astype(np.int16)          # (rows, 2, 3)
        tinted = (_greenish(rows, 3) & (rows[..., 1] >= 10)).any(axis=1)
        inside_dark = col.max(axis=2).mean(axis=1) < 100
        # Over snow (Fischmas, Dec 19) the see-through zone fades to light grey, not dark: it
        # stopped at 6 rows where it runs 13, and the fill resting under it was never seen, so casts
        # held 4 s. The outline still says where the zone ends (green-tinted, black below); only
        # the white fill itself is never zone.
        fill_white = col.min(axis=2).mean(axis=1) >= 185
        while z < len(tinted) and tinted[z] and (green[z] or inside_dark[z] or not fill_white[z]):
            z += 1
    return max(int(round(3 * s)), z)


def learn_power(samples: list[tuple[np.ndarray, vision.PowerBar]], scale: float) -> PowerLook | None:
    """samples: (image, power bar the general finder read in it, in that image's coordinates), with
    the fill part of the way up. None when they do not agree on a clear bar."""
    lengths, zones, empties, fills = [], [], [], []
    for img, p in samples:
        if p is None or p.green or not 0.08 <= p.fill <= 0.92:
            continue
        col = _bar_column(img, p.x, p.top, p.bottom, max(1, int(2 * scale)))
        if col.shape[0] != p.bottom - p.top or col.shape[1] == 0:
            continue
        z = measure_zone(img, p.x, p.top, p.bottom, scale)
        if z is None:
            b, g, r = col[..., 0], col[..., 1], col[..., 2]
            green = ((g >= 110) & (g >= r + 45) & (g >= b + 40)).mean(axis=1) >= 0.4
            z = 0
            while z < len(green) and (green[z] or z < 2):
                z += 1
        if z >= 0.3 * len(col):
            continue
        v = col.max(axis=2).mean(axis=1)
        ftop = p.bottom - p.top - int(round(p.fill * (p.bottom - p.top)))
        pad = max(2, int(2 * scale))
        if ftop - z <= 4 * pad or len(v) - ftop <= 4 * pad:
            continue
        lengths.append((p.bottom - p.top) / scale)
        zones.append(z / scale)
        empties.append(float(np.median(v[z + pad:ftop - pad])))
        fills.append(float(np.median(v[ftop + pad:-pad])))
    if len(lengths) < POWER_SAMPLES:
        return None
    look = PowerLook(float(np.median(lengths)), float(np.median(zones)), float(np.median(empties)),
                     float(np.median(fills)), len(lengths))
    if np.ptp(lengths) > 0.08 * look.length:
        return None                                  # the readings do not agree on the bar
    return PowerLook.from_json(look.to_json())


ZONE_CASTS = 3             # casts whose Perfect zone colors must agree before the color is used
ZONE_AGREE = 24            # most a cast's zone color may differ from the others (per channel)


def zone_color(img: np.ndarray, bar: vision.PowerBar, offset: tuple[int, int] = (0, 0),
               scale: float = 1.0) -> tuple[int, int, int] | None:
    """(r, g, b) of the power bar's green Perfect zone, measured only inside the bar's outline, or
    None when it cannot be told apart from the scene: the zone must be a small, even green patch at
    the very top of the bar, with an edge around it, and the scene right beside the bar must not be
    a similar green (green ground or glowing stripes would otherwise be learned as the zone)."""
    s = scale
    x, top = bar.x - offset[0], bar.top - offset[1]
    h, w = img.shape[:2]
    inner = max(1, int(round(2 * s)))
    if top < 0 or x - int(16 * s) < 0 or x + int(16 * s) >= w:
        return None
    rows = int(round(24 * s))
    patch = img[top:min(h, top + rows), x - inner:x + inner + 1, :3].astype(np.int16)
    b, g, r = patch[..., 0], patch[..., 1], patch[..., 2]
    green = (g >= 90) & (g >= r + 25) & (g >= b + 25)
    row_green = green.mean(axis=1) >= 0.8
    start = int(np.argmax(row_green)) if row_green.any() else -1
    if start < 0 or start > 3 * s:
        return None                                       # the zone is the very top of the bar
    end = start
    while end < len(row_green) and row_green[end]:
        end += 1
    if end - start < 2 or end - start > 18 * s:
        return None
    core = patch[start + 1:end - 1] if end - start >= 5 else patch[start:end]   # without its darker edge
    zone = core.reshape(-1, 3)
    med = np.median(zone, axis=0)
    if np.median(np.abs(zone - med), axis=0).max() > 16:
        return None                                       # not an even color
    # The scene beside the bar, past its outline, on the zone's rows.
    y0, y1 = top + start, top + end
    near, far = int(round(8 * s)), int(round(16 * s)) + 1
    for a, c in ((x - far, x - near), (x + near, x + far)):
        side = img[y0:y1, a:c, :3].astype(np.int16).reshape(-1, 3)
        sb, sg, sr = side[:, 0], side[:, 1], side[:, 2]
        if ((sg >= 90) & (sg >= sr + 25) & (sg >= sb + 25)).mean() > 0.2:
            return None                                   # green beside the bar
        if np.abs(np.median(side, axis=0) - med).max() < 50:
            return None                                   # the zone does not stand out
    # An edge between the zone and the scene: the bar's outline.
    ring = img[y0:y1, x - near + 1:x + near, :3].astype(np.int16)
    edge = np.abs(ring - med).max(axis=2) > 45
    if not (edge[:, :near - inner - 1].any(axis=1).mean() >= 0.6 and edge[:, -(near - inner - 1):].any(axis=1).mean() >= 0.6):
        return None
    return int(med[2]), int(med[1]), int(med[0])


def agreed_color(colors: list[tuple[int, int, int]]) -> tuple[int, int, int] | None:
    """The color most casts agree on (median of those close to it), or None."""
    if len(colors) < ZONE_CASTS:
        return None
    arr = np.array(colors, np.float32)
    med = np.median(arr, axis=0)
    close = arr[np.abs(arr - med).max(axis=1) <= ZONE_AGREE]
    if len(close) < ZONE_CASTS or len(close) < 0.6 * len(arr):
        return None
    out = np.median(close, axis=0)
    return int(out[0]), int(out[1]), int(out[2])


def to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


class PowerReader:
    """Watches one cast's power bar. Call read() every frame with the general finder's reading (or
    None); it returns True once the top of the white fill touches the green zone.

    It does not look for a fixed white: the fill is found as the rows of the bar that turned light
    and grey since the cast began (each row against the darkest it has been this cast). The dark
    shadow behind the text over your head dims the top of the fill to grey (Gabriel's recordings:
    ~150 where the rest is ~240), which a fixed white test reads as the fill stopping short of the
    zone, so the macro held on until it gave up. A row counts as filled if it is clearly white, or
    clearly lighter than it was and grey. The fill must run up from the bottom of the bar (short
    gaps allowed where something is drawn over it) to within a few pixels of the zone.

    The zone's height is measured from the bar on every frame (green inside, or the bar's outline
    still green-tinted beside it: some rods' zones fade from green to almost black). A learned look
    (calibration) is the fallback when the zone cannot be measured.

    Words over your head (the catch shout such as "Need a bigger tree!", fish names) often sit right
    beside the bar without touching it. Only rows where writing actually crosses the bar, which
    breaks its thin dark outline, are set aside; writing that merely sits next to it no longer hides
    the top of the fill (Gabriel's Toxinburst Rod picture, Dec 19)."""

    LENGTH_SLACK = 0.25    # the bar's size changes with how far the camera is (249 vs 279 px seen)
    SHORT_OK = 0.55        # ... and catch messages over its lower part cut it short (204 of 279 seen)

    def __init__(self, look: PowerLook | None = None, scale: float = 1.0):
        self.look = look
        self.scale = scale
        self.anchor: list[int] | None = None          # [x, top of the zone, bottom] in region coordinates
        self.base: np.ndarray | None = None           # darkest each row has been this cast
        self.base_q: np.ndarray | None = None         # ... and darkest against the scene beside it
        self.zone_h: int | None = int(round(look.zone_h * scale)) if look is not None else None
        self.fill_top: int | None = None              # last fill top, rows below the zone's top
        self._zones: list[int] = []                   # zone heights measured on this bar

    def _anchor(self, bar: vision.PowerBar | None) -> None:
        s = self.scale
        if bar is None or bar.bottom - bar.top < 100 * s:
            return
        if self.look is not None:
            want, got = self.look.length * s, bar.bottom - bar.top
            # Shorter is fine down to SHORT_OK: the stacked catch messages (Propagation's extra
            # catches, a dozen lines) cover the lower part of the bar, and the finder stops there.
            if got > want * (1 + self.LENGTH_SLACK) or got < want * min(1 - self.LENGTH_SLACK, self.SHORT_OK):
                return
        if self.anchor is None:
            self.anchor = [bar.x, bar.top, bar.bottom]
            return
        ax, at, ab = self.anchor
        # Only the top says the bar moved: the bottom the finder sees comes and goes with the catch
        # messages scrolling over it, and starting over each time would forget the rows' darkest.
        if abs(bar.top - at) > 3 * s or abs(bar.x - ax) > 4 * s:
            self.anchor = [bar.x, bar.top, bar.bottom]    # the bar moved: start the rows over
            self.base = None
            self._zones = []
        else:
            self.anchor[0] = bar.x

    def _zone(self, col: np.ndarray) -> int:
        s = self.scale
        b, g, r = col[..., 0], col[..., 1], col[..., 2]
        green = ((g >= 100) & (g >= r + 40) & (g >= b + 35)).mean(axis=1) >= 0.4
        reach = int(20 * s)
        if not green[:reach].any():
            return int(round(6 * s))
        z = int(np.argmax(green[:reach]))
        while z < len(green) and z < reach and green[z]:
            z += 1
        return max(int(round(3 * s)), z)

    def _side(self, img: np.ndarray, x: int, top: int, bottom: int) -> np.ndarray:
        s = self.scale
        near, far = int(round(8 * s)), int(round(12 * s)) + 1
        w = img.shape[1]
        parts = [img[top:bottom, a:b, :3].max(axis=2) for a, b in
                 ((max(0, x - far), max(0, x - near)), (min(w, x + near), min(w, x + far)))]
        parts = [p for p in parts if p.shape[1]]
        if not parts:
            return np.full(bottom - top, 255.0, np.float32)
        return np.median(np.hstack(parts), axis=1).astype(np.float32)

    def read(self, img: np.ndarray, bar: vision.PowerBar | None, offset: tuple[int, int] = (0, 0)) -> bool:
        """img: the captured picture; offset: where it starts in region coordinates (bar is in
        region coordinates)."""
        s = self.scale
        self._anchor(bar)
        if self.anchor is None:
            return False
        x, top, bottom = self.anchor[0] - offset[0], self.anchor[1] - offset[1], self.anchor[2] - offset[1]
        if top < 0 or bottom > img.shape[0]:
            return False
        col = _bar_column(img, x, top, bottom, max(1, int(3 * s)))
        if col.shape[0] != bottom - top or col.shape[1] < 3:
            return False
        z = measure_zone(img, x, top, bottom, s)
        if z is not None:
            self._zones = (self._zones + [z])[-15:]
        if self._zones:
            self.zone_h = int(np.median(self._zones))
            if self.look is not None:
                # The learned zone, sized to this bar, when it is taller than what is seen now
                # (the shadow behind the text over your head can hide the zone's dark end).
                learned = self.look.zone_h * (bottom - top) / self.look.length
                if learned > self.zone_h and learned <= 0.15 * (bottom - top):
                    self.zone_h = int(round(learned))
        elif self.zone_h is None:
            self.zone_h = self._zone(col)
        bright, dark = col.max(axis=2), col.min(axis=2)
        v = np.median(bright, axis=1).astype(np.float32)
        sat = np.median(bright - dark, axis=1)
        # The scene just outside the bar's outline, row by row. Shadows and text drawn over the
        # bar darken the scene beside it too, so brightness against it only changes with the fill.
        side = self._side(img, x, top, bottom)
        q = v / np.maximum(side, 40.0)
        # Rows with white writing beside the bar: the text over your head crosses the bar there
        # too, and white letters on the bar look like fill. Those rows say nothing either way,
        # and are not used for how dark each row has been.
        hidden = self._writing(img, x, top, bottom, self.zone_h)
        if self.base is None or self.base.shape != v.shape:
            self.base = np.full(v.shape, np.inf, np.float32)
            self.base_q = np.full(v.shape, np.inf, np.float32)
        self.base = np.where(hidden, self.base, np.minimum(self.base, v))
        self.base_q = np.where(hidden, self.base_q, np.minimum(self.base_q, q))
        white = (np.median(dark, axis=1) >= 185) & (sat <= 40)
        risen = np.isfinite(self.base) & (v - self.base >= 30) & (q >= 1.2 * self.base_q) & (sat <= 45)
        lit = (white | risen) & ~hidden
        n, zb = len(lit), self.zone_h
        gap_max, gap, ftop = max(3, int(6 * s)), 0, n
        for i in range(n - 1, zb - 1, -1):       # up from the bottom of the bar
            if hidden[i]:
                continue
            if lit[i]:
                ftop, gap = i, 0
            else:
                gap += 1
                if gap > gap_max:
                    break
        self.fill_top = ftop
        if ftop >= n:
            return False
        seen = ~hidden[ftop:n - max(1, int(2 * s))]
        below = lit[ftop:n - max(1, int(2 * s))][seen]
        near_rows = slice(zb, zb + max(3, int(6 * s)))
        near = lit[near_rows][~hidden[near_rows]]
        return bool(ftop <= zb + 2 * s and below.size and below.mean() >= 0.75
                    and near.size >= 2 and near.mean() >= 0.5)

    def _writing(self, img: np.ndarray, x: int, top: int, bottom: int, zone_h: int = 0) -> np.ndarray:
        s = self.scale
        near, far = int(round(8 * s)), int(round(40 * s))
        w = img.shape[1]
        hits = np.zeros(bottom - top, bool)
        for a, b in ((max(0, x - far), max(0, x - near)), (min(w, x + near), min(w, x + far))):
            if b > a:
                band = img[top:bottom, a:b, :3]
                lo, hi = band.min(axis=2), band.max(axis=2)
                hits |= ((lo >= 200) & (hi.astype(np.int16) - lo <= 30)).sum(axis=1) >= 2
        if hits.any():                            # and the letters' outline just above and below
            k = max(1, int(round(2 * s)))
            hits = np.convolve(hits.astype(np.float32), np.ones(2 * k + 1), "same") > 0
            hits = self._crossing(img, x, top, bottom, hits, zone_h)
        return hits

    def _crossing(self, img: np.ndarray, x: int, top: int, bottom: int, hits: np.ndarray,
                  zone_h: int) -> np.ndarray:
        """Keeps only the stretches of writing that cross the bar. Where writing crosses, its light
        letters break the bar's thin dark outline on at least one row of the stretch; writing that
        stops short of the bar leaves the outline whole all the way down, and says nothing about
        the fill. Without a clear outline, every stretch is kept (as before)."""
        cols = _outline_cols(img, x, top, bottom, self.scale)
        if cols is None:
            return hits
        px = img[top:bottom, list(cols), :3].astype(np.int16)         # (rows, 2, 3)
        light = px.max(axis=2) >= 120
        zone = np.zeros(len(hits), bool)
        zone[:max(0, zone_h)] = True
        broken = (light & ~(zone[:, None] & _greenish(px, 25))).any(axis=1)
        out = hits.copy()
        i, n = 0, len(hits)
        while i < n:
            if not hits[i]:
                i += 1
                continue
            j = i
            while j < n and hits[j]:
                j += 1
            if not broken[i:j].any():
                out[i:j] = False
            i = j
        return out


# ------------------------------------------------------------------ when to let go
FILL_RANGE = (0.06, 0.72)  # fills used to time it: higher up, the shadow behind text over your head hides the top
FILL_RATES = (0.5, 6.0)    # bars per second it can move at (1.2 to 2.0 on Gabriel's recordings)
FILL_POINTS = 4            # readings one way needed to know its speed ...
FILL_SPAN_S = 0.09         # ... over at least this long
FILL_OFF = 0.025           # ... and this close to a straight line on average


class FillTimer:
    """Works out when the power bar's fill is at the very top.

    The fill moves at one steady speed: up to the top, straight back down to the bottom, and up again
    (Gabriel's recordings, frame by frame). The speed differs from cast to cast. At 1.7 bars a second it is
    in the Perfect zone for only about 0.07 s, and a release reaches the game about as long after the picture
    it was decided on, so letting go on seeing it there comes too late for most casts (Dec 20-24: 12% Perfect
    of 10,000). A few readings on the way up say when it will be at the top, and the button can be let go
    ahead of that."""

    def __init__(self):
        self._run: list[tuple[float, float]] = []       # (time, fill) of the stretch being read
        self._way = 0                                   # 1: up, -1: down
        self.rate: float | None = None                  # bars per second
        self.peak: float | None = None                  # a time the fill is at the top
        self.off = 1.0                                  # how far the readings were from a straight line

    def add(self, now: float, fill: float) -> None:
        """A frame's reading. now: when the frame was taken."""
        lo, hi = FILL_RANGE
        if not lo <= fill <= hi:
            self._run, self._way = [], 0
            return
        if self._run:
            t, f = self._run[-1]
            way = 1 if fill > f else -1
            if now <= t or abs(fill - f) < 0.002:
                return                                  # the same picture again
            if now - t > 0.15 or (self._way and way != self._way):
                self._run, self._way = [], 0            # turned round, or not seen for too long
            else:
                self._way = way
        self._run.append((now, fill))
        self._fit()

    def _fit(self) -> None:
        run = self._run
        if len(run) < FILL_POINTS or run[-1][0] - run[0][0] < FILL_SPAN_S:
            return
        t0 = run[-1][0]
        ts, fs = np.array([t - t0 for t, _ in run]), np.array([f for _, f in run])
        slope, level = np.polyfit(ts, fs, 1)
        off = float(np.sqrt(np.mean((fs - level - slope * ts) ** 2)))
        rate = abs(float(slope))
        if off > FILL_OFF or not FILL_RATES[0] <= rate <= FILL_RATES[1]:
            return
        self.rate, self.off = rate, off
        if slope > 0:
            self.peak = t0 + (1 - float(level)) / rate
        else:                                           # down to the bottom and all the way up again
            self.peak = t0 + (float(level) + 1) / rate

    def next_top(self, after: float) -> float | None:
        """The first time from `after` on that the fill is at the top, or None while its speed isn't known."""
        if self.peak is None or not self.rate:
            return None
        lap = 2 / self.rate
        return self.peak + max(0, int(np.ceil((after - self.peak) / lap))) * lap


def late_by(fills: list[float], rate: float) -> float | None:
    """How late (early: below 0) a cast was let go, in seconds, from the fills read after letting go, in order.
    The fill still moves on screen for a moment and then stands still where the cast ended. None: can't tell."""
    if len(fills) < 3 or not rate:
        return None
    end = fills[-1]
    if not 0.6 <= end < 0.99 or any(abs(f - end) > 0.02 for f in fills[-3:]):
        return None                                     # it never stood still, or something hid it
    seen_higher = max(fills) > end + 0.03               # it had been at the top and was on its way down
    late = (1 - end) / rate
    if late > 0.12:
        return None
    return late if seen_higher else -late


# ------------------------------------------------------------------ shake button
def _light(img: np.ndarray) -> np.ndarray:
    """The thin light parts of a picture (rings, writing), as 0/1 floats."""
    b, g, r = cv2.split(np.ascontiguousarray(img[:, :, :3]))
    v = cv2.max(cv2.max(b, g), r)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    return (cv2.morphologyEx(v, cv2.MORPH_TOPHAT, k) > 35).astype(np.float32)


@dataclass
class ShakeLook:
    side: int              # size of the button, px at 1080p
    mask: np.ndarray       # side x side, 1 where the ring and writing are
    score: float           # how well the learned buttons matched the mask (half size)
    samples: int = 0

    def to_json(self) -> dict:
        bits = np.packbits(self.mask.astype(bool).reshape(-1))
        return {"side": int(self.side), "bits": bits.tobytes().hex(), "score": round(float(self.score), 4),
                "samples": int(self.samples)}

    @classmethod
    def from_json(cls, d) -> ShakeLook | None:
        if not isinstance(d, dict):
            return None
        try:
            side = int(d["side"])
            score = float(d["score"])
            if not (vision.SHAKE_MIN_SIDE - 30 <= side <= vision.SHAKE_MAX_SIDE + 20 and 0.2 <= score <= 1.0):
                return None
            raw = bytes.fromhex(str(d["bits"]))
            if len(raw) != (side * side + 7) // 8:
                return None
            mask = np.unpackbits(np.frombuffer(raw, np.uint8))[:side * side].reshape(side, side).astype(np.float32)
        except (KeyError, TypeError, ValueError):
            return None
        if not 0.02 <= mask.mean() <= 0.4:
            return None
        if not vision.shake_writing(mask > 0):
            return None     # learned from something else, such as the level and money in the corner
        return cls(side, mask, score, int(d.get("samples", 0)))

    def _small(self, scale: float) -> np.ndarray:
        side = max(8, int(round(self.side * scale / 2)))
        return cv2.resize(self.mask, (side, side), interpolation=cv2.INTER_AREA)

    def find(self, img: np.ndarray, scale: float = 1.0) -> list[vision.Box]:
        """A shake button matched against the learned look, or [] (at most one)."""
        tmpl = self._small(scale)
        small = cv2.resize(_light(img), None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        if small.shape[0] <= tmpl.shape[0] or small.shape[1] <= tmpl.shape[1]:
            return []
        res = cv2.matchTemplate(small, tmpl, cv2.TM_CCOEFF_NORMED)
        _, best, _, loc = cv2.minMaxLoc(res)
        if not np.isfinite(best) or best < SHAKE_MATCH * self.score:
            return []
        side = tmpl.shape[0] * 2
        return [vision.Box(loc[0] * 2, loc[1] * 2, side, side)]


def learn_shake(samples: list[tuple[np.ndarray, vision.Box]], scale: float) -> ShakeLook | None:
    """samples: (picture around a button, the button in it) from the general finder."""
    if len(samples) < SHAKE_SAMPLES:
        return None
    side = int(np.median([max(b.w, b.h) for _, b in samples]))
    half = side // 2
    masks = []
    for img, b in samples:
        cx, cy = b.center
        crop = img[cy - half:cy - half + 2 * half, cx - half:cx - half + 2 * half]
        if crop.shape[:2] == (2 * half, 2 * half):
            masks.append(_light(crop))
    if len(masks) < SHAKE_SAMPLES:
        return None
    mask = (np.mean(masks, axis=0) >= 0.5).astype(np.float32)
    side_1080 = int(round(2 * half / scale))
    mask = cv2.resize(mask, (side_1080, side_1080), interpolation=cv2.INTER_NEAREST)
    look = ShakeLook(side_1080, mask, 1.0, len(masks))
    tmpl = look._small(scale)
    scores = []
    for img, _b in samples:
        small = cv2.resize(_light(img), None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        if small.shape[0] > tmpl.shape[0] and small.shape[1] > tmpl.shape[1]:
            scores.append(float(cv2.matchTemplate(small, tmpl, cv2.TM_CCOEFF_NORMED).max()))
    if not scores:
        return None
    look.score = float(np.median(scores))
    return ShakeLook.from_json(look.to_json())


# ------------------------------------------------------------------ learning while calibrating
ZONE_KEY = "casting.perfect_color"


class CastLearner:
    """Collects power bar and shake button sightings while calibrating and learns their looks.
    The looks are used as soon as they are learned (and saved through the tuner)."""

    def __init__(self, tuner=None):
        self.tuner = tuner
        self.power: PowerLook | None = None
        self.shake: ShakeLook | None = None
        if tuner is not None:
            st = tuner.state
            self.power = PowerLook.from_json(getattr(st, "power_look", None) or {})
            self.shake = ShakeLook.from_json(getattr(st, "shake_look", None) or {})
        self.zone: str = ""                      # the Perfect zone's color, once casts agree
        if tuner is not None:
            c = getattr(tuner.state, "zone_color", "")
            self.zone = c if isinstance(c, str) and len(c) == 7 else ""
        self._zones: list[tuple[int, int, int]] = []   # one per cast
        self._cast_zone: tuple[int, int, int] | None = None
        self._power: list[tuple[np.ndarray, vision.PowerBar]] = []
        self._shake: list[tuple[np.ndarray, vision.Box]] = []
        self._cast_samples = 0

    @property
    def calibrating(self) -> bool:
        return bool(self.tuner is not None and self.tuner.calibrating)

    def info(self) -> dict:
        return {"power_learned": self.power is not None, "shake_learned": self.shake is not None,
                "zone_learned": bool(self.zone)}

    def start_cast(self) -> None:
        self._cast_samples = 0
        self._cast_zone = None

    def record_zone(self, img: np.ndarray, bar: vision.PowerBar, offset: tuple[int, int], scale: float) -> None:
        """While holding the cast: the Perfect zone's color in this frame, if it can be measured
        cleanly. Each cast keeps its brightest clean reading (the shadow behind the text over your
        head only ever darkens it)."""
        if not self.calibrating or bar.green or bar.fill >= 0.9:
            return
        c = zone_color(img, bar, offset, scale)
        if c is not None and (self._cast_zone is None or sum(c) > sum(self._cast_zone)):
            self._cast_zone = c

    def record_power(self, img: np.ndarray, bar: vision.PowerBar, offset: tuple[int, int] = (0, 0)) -> None:
        """A power bar the general finder read (bar in region coordinates, img starting at offset)."""
        if not self.calibrating or bar.green or not 0.1 <= bar.fill <= 0.9 or self._cast_samples >= 6:
            return
        if len(self._power) >= POWER_SAMPLES_MAX:
            return
        pad = 12
        x, top, bottom = bar.x - offset[0], bar.top - offset[1], bar.bottom - offset[1]
        h, w = img.shape[:2]
        x0, x1, y0, y1 = max(0, x - pad), min(w, x + pad), max(0, top - pad), min(h, bottom + pad)
        crop = np.ascontiguousarray(img[y0:y1, x0:x1, :3]).copy()
        local = vision.PowerBar(x - x0, top - y0, bottom - y0, bar.fill, bar.green, bar.zone_color)
        self._power.append((crop, local))
        self._cast_samples += 1

    def end_cast(self, scale: float) -> bool:
        """After a cast: learns the power bar once enough of it was seen, and the Perfect zone's
        color once enough casts agree on it. True if something was newly learned."""
        if not self.calibrating:
            return False
        new_zone = self._end_zone()
        if len(self._power) < POWER_SAMPLES:
            return new_zone
        look = learn_power(self._power, scale)
        if look is None:
            return new_zone
        first = self.power is None
        self.power = look
        if self.tuner is not None:
            self.tuner.save_cast_looks(power=look.to_json())
        if first:
            log.info("Calibration: learned the power bar (zone %.0f px, empty %.0f, fill %.0f)",
                     look.zone_h, look.empty, look.fill)
        return first or new_zone

    def _end_zone(self) -> bool:
        c, self._cast_zone = self._cast_zone, None
        if c is None:
            return False
        self._zones.append(c)
        if self.tuner is not None:
            self.tuner.sample(ZONE_KEY, c)            # saved to the profile when calibration ends
        agreed = agreed_color(self._zones[-12:])
        if agreed is None:
            return False
        first, self.zone = not self.zone, to_hex(agreed)
        if self.tuner is not None:
            self.tuner.save_zone_color(self.zone)
        if first:
            log.info("Calibration: learned the Perfect cast color %s from %d casts", self.zone, len(self._zones))
        return first

    def record_shake(self, img: np.ndarray, box: vision.Box, scale: float) -> bool:
        """A shake button the general finder saw. True if the button's look was newly learned."""
        if not self.calibrating or len(self._shake) >= SHAKE_SAMPLES_MAX:
            return False
        h, w = img.shape[:2]
        pad = int(30 * scale)
        x0, y0 = max(0, box.x - pad), max(0, box.y - pad)
        x1, y1 = min(w, box.x + box.w + pad), min(h, box.y + box.h + pad)
        crop = np.ascontiguousarray(img[y0:y1, x0:x1, :3]).copy()
        self._shake.append((crop, vision.Box(box.x - x0, box.y - y0, box.w, box.h)))
        if len(self._shake) not in (SHAKE_SAMPLES, 6, SHAKE_SAMPLES_MAX):
            return False
        look = learn_shake(self._shake, scale)
        if look is None:
            return False
        first = self.shake is None
        self.shake = look
        if self.tuner is not None:
            self.tuner.save_cast_looks(shake=look.to_json())
        if first:
            log.info("Calibration: learned the shake button (%d px)", look.side)
        return first

    def power_reader(self, scale: float) -> PowerReader:
        return PowerReader(self.power, scale)

    def find_shake(self, img: np.ndarray, scale: float) -> list[vision.Box]:
        return self.shake.find(img, scale) if self.shake is not None else []

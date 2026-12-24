"""Finds the shake buttons and the reel minigame in a screenshot.

Everything here is plain image math on a numpy array (OpenCV's BGR order),
with no screen capture or input, so it can be tested on saved screenshots.
Sizes are measured on 1920 x 1080 game footage and scaled with `scale`
(screen height / 1080).

What the game shows (measured from recordings at 1920 x 1080):
- Shake button: a dark blue-gray see-through circle about 125 px across with
  a thin white ring and the word SHAKE. It can appear anywhere on screen.
- Reel minigame: a near-black track about 780 x 32 px near the bottom middle.
  Your bar is a lighter block on the track (white, or tinted brown, green,
  red or purple by fish and rod effects, so its color is not used). The fish
  is a thin dark blue-gray line that sticks out above and below the track.
  A thin progress bar under the track fills as you reel.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

import cv2
import numpy as np

# Shake button: ~125 px across when fully shown.
SHAKE_MIN_SIDE = 105
SHAKE_MAX_SIDE = 150
# Real buttons in the Dec 13 recordings: 0.83-1.0 of the writing is in the middle, and the ring shows
# 0.6-1.0 of the way round on 99% of them. The level and money corner: up to 0.87, but only 0.51.
SHAKE_WORD_SHARE = 0.7
SHAKE_RING_SHARE = 0.55
# Reel track: ~778 px long and ~32 px tall.
TRACK_MIN_LEN = 400
TRACK_MAX_LEN = 1100
TRACK_MIN_H = 24
TRACK_MAX_H = 44
DARK = 70             # brightest channel of a dark pixel (progress bar)
TRACK_DARK = 70       # brightest channel of a track pixel
TRACK_DARK_BRIGHT = 105   # second try for bright scenes (snow): the see-through track is ~70 there
TRACK_FLAT_STEP = 3    # most a solid track's color changes from one row to the next
FRAME_STEP = 18        # how much brighter a framed track's edge line is than what is next to it
TRACK_K = 0.28        # the track shows the scene behind it at about this brightness
TRACK_K_MIN, TRACK_K_MAX = 0.15, 0.45
BAR_MIN_WIDTH = 40
SOLID_BAR_DIFF = 6      # how much a column must differ from a solid track's color to be your bar
FISH_NOTCH = 25         # how much darker the fish line is than its outline, on a solid track
HINT_TOLERANCE = 28     # how close a pixel must be to a scanned bar color
FLAT_STEP = 5           # most a solid bar's color changes from one column to the next
FLAT_LIT = 22           # how much lighter than the see-through track a solid bar is, at least
OVERHANG_SAME = 45      # most a bar's frame differs between just above and just below the track
FLAT_MIN = 14           # shortest flat piece counted (the fish line and arrows cut a bar up)


def is_hex(color: str) -> bool:
    """True for a color written as #RRGGBB."""
    return isinstance(color, str) and len(color) == 7 and color[0] == "#" \
        and all(ch in "0123456789abcdefABCDEF" for ch in color[1:])


def hex_to_bgr(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[4:6], 16), int(c[2:4], 16), int(c[0:2], 16)


def color_mask(img: np.ndarray, color: str, tolerance: int) -> np.ndarray:
    """255 where every channel (0-255) is within `tolerance` (0-100) of `color`."""
    tol = max(0, min(100, int(tolerance)))
    target = np.array(hex_to_bgr(color), dtype=np.int16)
    lo = np.clip(target - tol, 0, 255).astype(np.uint8)
    hi = np.clip(target + tol, 0, 255).astype(np.uint8)
    return cv2.inRange(np.ascontiguousarray(img[:, :, :3]), lo, hi)


def _dark(img: np.ndarray) -> np.ndarray:
    """True where the brightest channel is below DARK (fast OpenCV version of img.max(axis=2) < DARK)."""
    b, g, r = cv2.split(np.ascontiguousarray(img[:, :, :3]))
    return cv2.max(cv2.max(b, g), r) < DARK


def _track_dark(img: np.ndarray, scale: float = 1.0, limit: int = TRACK_DARK) -> np.ndarray:
    """True where a pixel is dark AND clearly darker than the screen a track-height above or below it.
    The track is see-through, so over a dark scene (a cave at night) it is only darker than what is
    around it, never "black" by a fixed number."""
    b, g, r = cv2.split(np.ascontiguousarray(img[:, :, :3]))
    v = cv2.max(cv2.max(b, g), r)
    off = max(2, int(round(34 * scale)))
    h = v.shape[0]
    up = np.empty_like(v)
    down = np.empty_like(v)
    up[off:] = v[:-off]
    up[:off] = 0
    down[:h - off] = v[off:]
    down[h - off:] = 0
    around = cv2.max(up, down).astype(np.int16)
    return (v < limit) & (v.astype(np.int16) * 4 + 12 <= around * 3)


def _track_flat(img: np.ndarray, scale: float = 1.0, limit: int = TRACK_DARK_BRIGHT) -> np.ndarray:
    """True where a pixel is darkish and the same as the one above it. Some rods draw a solid track
    with a thin light frame instead of a see-through one: inside it every column is flat from frame
    to frame, which the shape checks in _find_track (height, length, centered) then pick out."""
    b, g, r = cv2.split(np.ascontiguousarray(img[:, :, :3]))
    v = cv2.max(cv2.max(b, g), r)
    step = np.zeros(v.shape, np.uint8)
    step[1:] = cv2.absdiff(v[1:], v[:-1])
    # Also flat from side to side, so where the track ends against a plain patch of screen of
    # another shade it is cut off from it instead of running on into it.
    side = np.zeros(v.shape, np.uint8)
    side[:, 1:] = cv2.absdiff(v[:, 1:], v[:, :-1])
    return (step <= TRACK_FLAT_STEP) & (side <= TRACK_FLAT_STEP) & (v < limit)


def _runs(flags: np.ndarray, max_gap: int = 0) -> list[tuple[int, int]]:
    """[start, end) runs of True, joining runs separated by gaps of up to max_gap."""
    idx = np.flatnonzero(flags)
    if idx.size == 0:
        return []
    runs: list[tuple[int, int]] = []
    start = prev = int(idx[0])
    for i in idx[1:]:
        i = int(i)
        if i - prev > max_gap + 1:
            runs.append((start, prev + 1))
            start = i
        prev = i
    runs.append((start, prev + 1))
    return runs


# ----------------------------------------------------------------- shake
@dataclass
class Box:
    x: int
    y: int
    w: int
    h: int

    @property
    def center(self) -> tuple[int, int]:
        return self.x + self.w // 2, self.y + self.h // 2


def shake_writing(lit: np.ndarray) -> bool:
    """Whether the thin light strokes in a button-sized picture are laid out like SHAKE: one word
    across the middle, nothing above or below it. The weather icons, level and money in the bottom
    right corner are several lines, and passed for a button on the dark silhouette behind them."""
    h, w = lit.shape
    rad = (w + h) / 4
    yy, xx = np.ogrid[:h, :w]
    up = np.abs(yy + 0.5 - h / 2)
    inside = lit & (np.hypot(xx + 0.5 - w / 2, up) < 0.72 * rad)          # not the ring
    total = int(inside.sum())
    return total > 0 and int((inside & (up < 0.3 * rad)).sum()) >= SHAKE_WORD_SHARE * total


def _light_ring(lit: np.ndarray) -> bool:
    """Whether a thin light ring runs round a button-sized picture, all at one distance from its
    middle. Writing that crosses the edge of a dark blob touches it in places, never all round."""
    h, w = lit.shape
    near = cv2.dilate(lit.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    ang = np.linspace(0, 2 * np.pi, 72, endpoint=False)
    for k in np.arange(0.72, 1.0, 0.02):
        x = np.clip(w / 2 * (1 + k * np.cos(ang)), 0, w - 1).astype(int)
        y = np.clip(h / 2 * (1 + k * np.sin(ang)), 0, h - 1).astype(int)
        if near[y, x].mean() >= SHAKE_RING_SHARE:
            return True
    return False


def _strokes(patch: np.ndarray, scale: float) -> np.ndarray:
    """The thin light strokes (writing, a button's ring) in a picture."""
    k = max(3, int(5 * scale)) | 1
    v = np.ascontiguousarray(patch[:, :, :3]).max(axis=2)
    return cv2.morphologyEx(v, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) > 35


def _filled_disks(img: np.ndarray, color: str, tolerance: int, scale: float) -> list[Box]:
    """Disks of the button color (the look measured from the game over water)."""
    mask = color_mask(img, color, tolerance)
    k = max(3, int(9 * scale)) | 1
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    lo, hi = SHAKE_MIN_SIDE * scale, SHAKE_MAX_SIDE * scale
    found: list[Box] = []
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if not (lo <= w <= hi and lo <= h <= hi and 0.85 <= w / h <= 1.18):
            continue
        hull_area = cv2.contourArea(cv2.convexHull(c))
        if not 0.8 <= hull_area / (np.pi * w * h / 4) <= 1.15:     # round
            continue
        if cv2.contourArea(c) < 0.85 * hull_area:                   # filled, not a ring
            continue
        white = (img[y:y + h, x:x + w, :3].min(axis=2) > 200).mean()
        if not 0.01 <= white <= 0.25:                               # has the white ring and SHAKE text
            continue
        lit = _strokes(img[y:y + h, x:x + w], scale)
        if not (shake_writing(lit) and _light_ring(lit)):           # ... and not just any writing
            continue
        found.append(Box(x, y, w, h))
    return found


def _ringed_disks(img: np.ndarray, scale: float) -> list[Box]:
    """Buttons found by their thin light ring around a darker middle. The button is see-through, so
    over a dark scene its color is not the measured one, but the ring and SHAKE text always show."""
    b, g, r = cv2.split(np.ascontiguousarray(img[:, :, :3]))
    v = cv2.max(cv2.max(b, g), r)
    k = max(3, int(5 * scale)) | 1
    light = cv2.morphologyEx(v, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) > 35
    light = cv2.dilate(light.astype(np.uint8), np.ones((3, 3), np.uint8))
    ring_lo, ring_hi = (SHAKE_MIN_SIDE - 16) * scale, (SHAKE_MAX_SIDE - 10) * scale
    found: list[Box] = []
    contours, _ = cv2.findContours(light, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if not (ring_lo <= w <= ring_hi and ring_lo <= h <= ring_hi and 0.88 <= w / h <= 1.14):
            continue
        pts = c.reshape(-1, 2).astype(np.float32)
        cx, cy = x + w / 2, y + h / 2
        dist = np.hypot(pts[:, 0] - cx, pts[:, 1] - cy)
        rad = (w + h) / 4
        if np.abs(dist - rad).max() > 0.12 * rad:                  # the outline is a circle
            continue
        yy, xx = np.ogrid[:h, :w]
        dd = np.hypot(xx + 0.5 - w / 2, yy + 0.5 - h / 2)
        patch = img[y:y + h, x:x + w, :3]
        inner = dd < rad * 0.85
        lit = light[y:y + h, x:x + w] > 0
        if not 0.03 <= lit[inner].mean() <= 0.35:                  # the SHAKE writing, not a filled light blob
            continue
        middle = v[y:y + h, x:x + w][inner & ~lit]
        if middle.size == 0 or np.percentile(middle, 75) > 150:     # a dark middle
            continue
        spread = patch[inner & ~lit].std(axis=0).max()
        if spread > 28:                                             # an even color, not a busy picture
            continue
        pad = int(round(6 * scale))
        found.append(Box(x - pad, y - pad, w + 2 * pad, h + 2 * pad))
    return found


def _hough_disks(img: np.ndarray, scale: float) -> list[Box]:
    """Last try: round outlines found with a Hough circle search (works when the ring is broken by
    the mouse pointer or touches other bright things), checked for an even middle with writing."""
    b, g, r = cv2.split(np.ascontiguousarray(img[:, :, :3]))
    v = cv2.max(cv2.max(b, g), r)
    small = cv2.resize(v, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    rmin, rmax = int(SHAKE_MIN_SIDE * scale / 4), int(SHAKE_MAX_SIDE * scale / 4) + 1
    circles = cv2.HoughCircles(cv2.GaussianBlur(small, (3, 3), 0), cv2.HOUGH_GRADIENT, dp=1,
                               minDist=rmin * 2, param1=80, param2=28, minRadius=rmin, maxRadius=rmax)
    found: list[Box] = []
    if circles is None:
        return found
    h, w = v.shape
    for cx, cy, rad in circles[0][:12]:
        cx, cy, rad = cx * 2, cy * 2, rad * 2
        x0, y0, x1, y1 = int(cx - rad), int(cy - rad), int(cx + rad), int(cy + rad)
        if x0 < 0 or y0 < 0 or x1 > w or y1 > h:
            continue
        patch = img[y0:y1, x0:x1, :3]
        pv = v[y0:y1, x0:x1]
        yy, xx = np.ogrid[:y1 - y0, :x1 - x0]
        dd = np.hypot(xx + 0.5 - rad, yy + 0.5 - rad)
        inner = dd < rad * 0.78
        lit = pv > np.median(pv[inner]) + 60
        if not 0.03 <= lit[inner].mean() <= 0.3:                   # the SHAKE writing
            continue
        body = inner & ~cv2.dilate(lit.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
        if body.sum() < 50:
            continue
        edge = (dd > rad * 1.08) & (dd < rad * 1.25)
        if patch[body].std(axis=0).max() > 22:
            # A busy scene shows through the see-through button. Still a button if it is clearly
            # dimmed: darker than the screen just outside its ring.
            outside = float(np.median(pv[edge])) if edge.any() else 0.0
            if outside < 60 or float(np.median(pv[body])) > 0.75 * outside:
                continue
        if np.percentile(pv[body], 75) > 150:                       # a dark middle
            continue
        ys, xs = np.nonzero(lit & inner)
        band = (np.abs(ys + 0.5 - rad) < rad * 0.25) & (np.abs(xs + 0.5 - rad) < rad * 0.75)
        if band.mean() < 0.7 or (xs < rad).mean() < 0.25 or (xs > rad).mean() < 0.25:
            continue                                                # writing across the middle
        ring_lit = (dd > rad * 0.8) & (dd < rad * 1.0) & (pv > np.median(pv[body]) + 35)
        ang = np.arctan2(*np.nonzero(ring_lit)[::-1] - rad + 0.5)
        if np.unique((ang / (2 * np.pi) * 36).astype(int)).size < 24:
            continue                                                # a thin light ring most of the way round
        if edge.any() and abs(float(np.median(pv[edge])) - float(np.median(pv[body]))) < 12 and \
                patch[edge].std(axis=0).max() <= 22:
            continue                                                # no edge: not a disk, just a flat area
        found.append(Box(x0, y0, x1 - x0, y1 - y0))
    return found


def find_shake_buttons(img: np.ndarray, color: str, tolerance: int, scale: float = 1.0) -> list[Box]:
    """Fully shown shake buttons (round, with a white ring and SHAKE writing), biggest first."""
    found = _filled_disks(img, color, tolerance, scale)
    extra = _ringed_disks(img, scale)
    if not found and not extra:
        extra = _hough_disks(img, scale)
    for box in extra:
        cx, cy = box.center
        if all(abs(cx - f.center[0]) > f.w / 2 or abs(cy - f.center[1]) > f.h / 2 for f in found):
            found.append(box)
    found.sort(key=lambda b: b.w * b.h, reverse=True)
    return found


# ------------------------------------------------------------------ reel
@dataclass
class Track:
    top: int
    bottom: int     # exclusive
    left: int
    right: int      # exclusive
    solid: bool = False   # a solid, framed track (not see-through), like the Astraeus Serenade's

    @property
    def width(self) -> int:
        return self.right - self.left


def find_track(img: np.ndarray, scale: float = 1.0, known: Track | None = None) -> Track | None:
    """The reel track (see _find_track), with a second try made for very bright scenes and a third
    for rods with a solid, framed track (Astraeus Serenade) that is not see-through."""
    tracks = _track_candidates(img, scale, known)
    return tracks[0] if tracks else None


def _track_candidates(img: np.ndarray, scale: float, known: Track | None) -> list[Track]:
    """Every reading of where the track is, most likely first (see find_track). find_reel takes the
    first one on which it also finds the fish."""
    out = _track_candidates_all(img, scale, known)
    if known is None:
        # The hotbar along the bottom of the screen (a row of dark slots) can pass for a solid
        # track; a solid reel there is only ever one still sliding up into place (y ~909 of 1080).
        out = [t for t in out if not t.solid or t.top < HOTBAR_TOP * img.shape[0]]
    out = by_edges(img, out, scale)
    if known is not None and out and track_edges(img, out[0], scale) < EDGE_POOR \
            and track_edges(img, known, scale) >= EDGE_GOOD:
        # Near the reel the search found only a band of the scene (a dark plank above a pale
        # track), while the reel is still right where it was: it doesn't move once in place.
        out = [known] + out
    return out


EDGE_GOOD = 0.35     # share of a track's length with a clear edge along its top and bottom
EDGE_POOR = 0.15     # below this it is a band of the scene (a dark plank), not a track


def track_edges(img: np.ndarray, track: Track, scale: float = 1.0) -> float:
    """How much of the track's length has a straight edge right above AND right below it, both
    stepping the same way (inside lighter or darker than outside). Every reel track has them,
    see-through, pale or solid; a dark band of the scene (a plank, a shadow) has soft or no edges.
    0..1."""
    h, w = img.shape[:2]
    d = max(2, int(round(3 * scale)))
    if track.top - 1 - d < 0 or track.bottom + 1 + d > h or track.bottom - track.top < 2 * d + 4:
        return 0.0
    x0, x1 = max(0, track.left + int(10 * scale)), min(w, track.right - int(10 * scale))
    if x1 - x0 < 10:
        return 0.0
    g = img[track.top - 1 - d: track.bottom + 1 + d, x0:x1:2, :3].max(axis=2).astype(np.float32)
    t0, b0 = 1 + d, 1 + d + (track.bottom - track.top)     # the track's rows inside g
    top = g[t0 + 2: t0 + 2 + d].mean(axis=0) - g[0: d].mean(axis=0)
    bot = g[b0 - 2 - d: b0 - 2].mean(axis=0) - g[b0 + 1: b0 + 1 + d].mean(axis=0)
    thr = np.maximum(10.0, 0.12 * g[t0:b0].mean(axis=0))
    ok = (np.abs(top) > thr) & (np.abs(bot) > thr) & (np.sign(top) == np.sign(bot))
    return float(ok.mean())


def by_edges(img: np.ndarray, tracks: list[Track], scale: float = 1.0) -> list[Track]:
    """The candidates with clear track edges first (in their order), and bands with almost none
    dropped, when at least one candidate has clear edges. Otherwise unchanged."""
    if len(tracks) < 2:
        return tracks
    scores = [track_edges(img, t, scale) for t in tracks]
    if max(scores) < EDGE_GOOD:
        return tracks
    good = [t for t, s in zip(tracks, scores) if s >= EDGE_GOOD]
    middling = [t for t, s in zip(tracks, scores) if EDGE_POOR <= s < EDGE_GOOD]
    return good + middling


HOTBAR_TOP = 0.9     # share of the screen height where the hotbar starts


def _track_candidates_all(img: np.ndarray, scale: float, known: Track | None) -> list[Track]:
    solid = _find_track(img, scale, known, TRACK_DARK_BRIGHT, _track_flat)
    if solid is not None and _framed(img, solid, scale):
        # A thin light line along both edges: this rod draws its own framed track, and the scene
        # around it can fool the see-through search (a dark patch under its glow looks like a track).
        return [solid]
    others: list[Track] = []
    out = [t for t in (_find_track(img, scale, known, TRACK_DARK, None, others),
                       _find_track(img, scale, known, TRACK_DARK_BRIGHT)) if t is not None]
    if solid is not None:
        out.append(solid)
    # The runners-up only count at the usual track length: a busy scene has other dark bands.
    others = [t for t in others if abs(t.width - REEL_TRACK_W * scale) <= 60 * scale]
    out += [t for t in others if all(abs(t.top - o.top) > 3 for o in out)]
    # Over a bright scene a solid track's frame line does not stand out, and it passes for a
    # see-through one; reading it as solid too lets its fish and bar be found.
    out += [replace(t, solid=True) for t in out if not t.solid]
    if known is None:
        edge = _track_by_edges(img, scale)
        # Found from its edges, it must have them clearly along most of its length (grass and
        # writing over it make a band with ragged ones).
        if edge is not None and track_edges(img, edge, scale) >= EDGE_GOOD \
                and all(abs(edge.top - o.top) > 3 for o in out):
            out.append(edge)
    return out


def _track_by_edges(img: np.ndarray, scale: float) -> Track | None:
    """The track found from its two long straight edges: a row where the screen turns darker going
    down and, a track's height lower, a row where it turns lighter again, over the same columns.
    This needs no brightness rule, so it also finds a lightly tinted track that lets most of a
    bright scene through (one rod draws a pale purple-grey track at ~70% of the scene)."""
    h, w = img.shape[:2]
    half = int((REEL_TRACK_W / 2 + 30) * scale)          # the track sits in the middle
    cx = w // 2
    xa, xb = max(0, cx - half), min(w, cx + half)
    y_lo, y_hi = int(0.6 * h), int(HOTBAR_TOP * h)
    ya = max(0, y_lo - 4)
    step = 3                                              # every 3rd column is plenty to find it
    v = img[ya: min(h, y_hi + int(TRACK_MAX_H * scale) + 4), xa:xb:step, :3].max(axis=2).astype(np.float32)
    up = np.zeros_like(v)
    dn = np.zeros_like(v)
    up[3:-3] = (v[:-6] + v[1:-5] + v[2:-4]) / 3       # mean of the 3 rows above (offset 1..3)
    dn[3:-3] = (v[4:-2] + v[5:-1] + v[6:]) / 3        # mean of the 3 rows below
    thr = np.maximum(10.0, 0.12 * np.maximum(up, dn))
    darker = (up - dn) > thr                     # the screen turns darker going down
    lighter = (dn - up) > thr
    best, best_n = None, 0
    # A dark tinted band (darker inside), or a pale one that lightens the scene (Nico's Yarncaster).
    for top_edge, bot_edge in ((darker, lighter), (lighter, darker)):
        if top_edge.sum(axis=1).max() * step < 120 * scale:
            continue
        for th in range(int(TRACK_MIN_H * scale), int(TRACK_MAX_H * scale) + 1):
            both = top_edge[:-th] & bot_edge[th:]
            counts = both.sum(axis=1)
            y = int(np.argmax(counts))
            if counts[y] > best_n:
                best, best_n = (y, th, both[y]), int(counts[y])
    if best is None or best_n * step < 120 * scale:
        return None
    y, th, cols = best
    runs = [r for r in _runs(cols, max_gap=max(1, int(16 * scale) // step)) if (r[1] - r[0]) * step >= 30 * scale]
    if not runs:
        return None
    x0, x1 = xa + min(r[0] for r in runs) * step, xa + max(r[1] for r in runs) * step
    cover = sum(r[1] - r[0] for r in runs) * step
    x0, x1 = int(min(x0, 2 * cx - x1)), int(max(x1, 2 * cx - x0))
    if abs((x1 - x0) - REEL_TRACK_W * scale) > 40 * scale or cover < 0.25 * (x1 - x0) or x0 < 0 or x1 > w:
        return None             # only trusted at the usual track length
    # Its ends are only found to a column step or two: it is always the usual length, centered.
    full = int(round(REEL_TRACK_W * scale))
    x0 = int(round(cx - full / 2))
    # The edge rows are good to a row or two: put each on its sharpest step (the first row inside
    # the track, and the first row below it).
    xs = xa + np.flatnonzero(cols) * step
    prof = img[ya: ya + v.shape[0], xs, :3].astype(np.float32).sum(axis=2).mean(axis=1)

    def sharpest(r: int) -> int:
        lo, hi = max(1, r - 5), min(len(prof) - 1, r + 5)
        return max(range(lo, hi + 1), key=lambda i: abs(float(prof[i]) - float(prof[i - 1])))
    t_row, b_row = sharpest(y), sharpest(y + th)
    # A thin light border line along an edge (Nico's Yarncaster) is a row of its own: start
    # inside it, where the other track finders do and the bar readers expect.
    if 0 < t_row < len(prof) - 2 and abs(float(prof[t_row + 1]) - float(prof[t_row])) > \
            0.15 * abs(float(prof[t_row]) - float(prof[t_row - 1])):
        t_row += 1
    if 2 < b_row < len(prof) and abs(float(prof[b_row - 1]) - float(prof[b_row - 2])) > \
            0.15 * abs(float(prof[b_row]) - float(prof[b_row - 1])):
        b_row -= 1
    if not TRACK_MIN_H * scale <= b_row - t_row <= TRACK_MAX_H * scale:
        t_row, b_row = y, y + th
    return Track(t_row + ya, b_row + ya, x0, x0 + full)


def _framed(img: np.ndarray, track: Track, scale: float = 1.0) -> bool:
    """True if a thin light line runs along the top and bottom edges of the track: brighter than
    the track inside it and than the screen a few pixels further out."""
    b, g, r = cv2.split(np.ascontiguousarray(img[:, track.left:track.right, :3]))
    v = cv2.max(cv2.max(b, g), r).astype(np.int16)
    h = v.shape[0]
    reach, gap = max(2, int(3 * scale)), max(2, int(2 * scale))
    inside = v[(track.top + track.bottom) // 2]
    for edge, sign in ((track.top, -1), (track.bottom - 1, 1)):
        thin = np.zeros(v.shape[1], bool)
        for d in range(0, reach + 1):
            row, beyond = edge + sign * d, edge + sign * (d + gap)
            if not (0 <= row < h and 0 <= beyond < h):
                return False
            thin |= (v[row] >= inside + FRAME_STEP) & (v[row] >= v[beyond] + FRAME_STEP)
        if thin.mean() < 0.6:
            return False
    return True


def _find_track(img: np.ndarray, scale: float, known: Track | None, limit: int,
                mask=None, others: list[Track] | None = None) -> Track | None:
    """The reel track: a long dark see-through band. Your bar can hide a big part of it, so it is
    found as one or two dark pieces on the same rows. `known` is the track found earlier in the
    same reel, which keeps it found while your bar covers one end of it."""
    y_off = 0
    if known:   # it only slides a little up or down once shown
        y_off = max(0, known.top - int(40 * scale))
        img = img[y_off: known.bottom + int(40 * scale)]
    solid = mask is _track_flat
    dark = (mask or _track_dark)(img, scale, limit).astype(np.uint8)
    min_h = max(3, int(TRACK_MIN_H * scale * 0.7)) | 1   # odd kernels keep edges in place
    dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(30 * scale)) | 1, 1)))
    dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, min_h)))
    n, _, stats, _ = cv2.connectedComponentsWithStats(dark, connectivity=4)
    pieces = []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        if TRACK_MIN_H * scale <= h <= TRACK_MAX_H * scale and w >= 30 * scale and area >= 0.6 * w * h:
            pieces.append((x, y, w, h, area))
    best: Track | None = None
    best_cover = 0
    found: list[tuple[Track, int]] = []
    tol = max(3, int(6 * scale))
    for x, y, w, h, area in pieces:
        group = [p for p in pieces if abs(p[1] - y) <= tol and abs(p[1] + p[3] - (y + h)) <= tol]
        if solid:
            # A solid track's glow can join a piece to the screen just above or below it, so
            # there pieces that cover the same rows count too.
            group = [p for p in pieces
                     if min(p[1] + p[3], y + h) - max(p[1], y) >= 0.8 * h and p[3] <= h + 2 * tol]
        x0 = min(p[0] for p in group)
        x1 = max(p[0] + p[2] for p in group)
        cover = sum(p[2] for p in group)
        top = int(np.median([p[1] for p in group]))
        bottom = int(np.median([p[1] + p[3] for p in group]))
        if known:
            if cover < 0.15 * known.width or x1 < known.left or x0 > known.right:
                continue
            # Keep the known ends (your bar can hide one), but let the track grow past them: a
            # Reel bar area drawn by hand, or a first look, can be shorter than the real track.
            left, right = min(known.left, x0), max(known.right, x1)
            if right - left > TRACK_MAX_LEN * scale:
                left, right = known.left, known.right
            cand = Track(top + y_off, bottom + y_off, left, right, known.solid or solid)
        else:
            # The track sits in the middle of the game window, so a bar hiding one end of it
            # does not hide how long it is.
            cx = img.shape[1] / 2
            x0, x1 = int(min(x0, 2 * cx - x1)), int(max(x1, 2 * cx - x0))
            if not TRACK_MIN_LEN * scale <= x1 - x0 <= TRACK_MAX_LEN * scale or cover < 0.25 * (x1 - x0):
                continue
            if len(group) > 10 or x0 < 0 or x1 > img.shape[1] or (top + bottom) / 2 < 0.6 * img.shape[0]:
                continue
            cand = Track(top, bottom, x0, x1, solid)
        if cover > best_cover:
            best, best_cover = cand, cover
        if all(abs(c.top - cand.top) > tol for c, _ in found):
            found.append((cand, cover))
    if others is not None:
        # The runners-up on other rows, best first: a dark band next to the track (rock under
        # lava glow) can cover more than the track itself, but it has no fish on it.
        others += [c for c, _ in sorted(found, key=lambda f: -f[1]) if c is not best][:3]
        if not known:
            others += _tracks_by_row_fill(dark, pieces, scale, solid, [c for c, _ in found])
    return best


def _tracks_by_row_fill(dark: np.ndarray, pieces: list, scale: float, solid: bool,
                        have: list[Track]) -> list[Track]:
    """More readings for a busy scene: a dark patch touching the track can join a piece of it to
    the screen above or below, and that piece then fails the height check. Here every column dark
    over the rows of a good piece counts, whatever it joined."""
    out: list[Track] = []
    w = dark.shape[1]
    for x, y, pw, h, _area in sorted(pieces, key=lambda p: -p[2])[:6]:
        if any(abs(t.top - y) <= 3 for t in have + out):
            continue
        fill = dark[y:y + h].mean(axis=0) >= 0.8
        runs = [r for r in _runs(fill, max_gap=int(12 * scale)) if r[1] - r[0] >= 30 * scale]
        if not runs:
            continue
        x0, x1 = min(r[0] for r in runs), max(r[1] for r in runs)
        cover = sum(r[1] - r[0] for r in runs)
        x0, x1 = int(min(x0, w - x1)), int(max(x1, w - x0))
        if TRACK_MIN_LEN * scale <= x1 - x0 <= TRACK_MAX_LEN * scale and cover >= 0.25 * (x1 - x0) \
                and (2 * y + h) / 2 >= 0.6 * dark.shape[0]:
            out.append(Track(y, y + h, x0, x1, solid))
    return out


def find_fish(img: np.ndarray, track: Track, color: str | Sequence[str], tolerance: int,
              scale: float = 1.0) -> float | None:
    """x of the fish line: thin, fish colored, and sticking out above or below the track.
    `color` can be a list of colors to try in turn (the profile's, then the rod's learned one): a
    profile left with another rod's fish color found no fish once the bar slid off it."""
    if not isinstance(color, str):
        for c in dict.fromkeys(color):
            x = find_fish(img, track, c, tolerance, scale)
            if x is not None:
                return x
        return None
    off, depth = max(1, int(3 * scale)), max(2, int(8 * scale))
    y0 = max(0, track.top - off - depth)
    x0, x1 = track.left, track.right
    m = color_mask(img[y0: track.bottom + off + depth, x0:x1], color, tolerance) > 0
    t, b, x0, x1 = track.top - y0, track.bottom - y0, 0, x1 - x0
    above = m[max(0, t - off - depth): max(0, t - off), x0:x1]
    below = m[b + off: b + off + depth, x0:x1]
    inside = m[t + 2: max(t + 3, b - 2), x0:x1].mean(axis=0)
    zero = np.zeros(x1 - x0)
    sticks_out = np.maximum(above.mean(axis=0) if above.shape[0] else zero,
                            below.mean(axis=0) if below.shape[0] else zero)
    score = sticks_out * (inside > 0.6)      # the fish line runs all the way across the track
    runs = [r for r in _runs(score >= 0.6, max_gap=1) if 2 * scale <= r[1] - r[0] <= 20 * scale]
    if not runs:
        return None
    a, z = max(runs, key=lambda r: score[r[0]:r[1]].sum())
    return track.left + (a + z) / 2


REEL_TRACK_W = 776            # px at 1920x1080: every single reel's track seen so far is this long
REEL_TRACK_Y = (0.78, 0.9)    # and its middle sits in this share of the screen height


REEL_REST_Y = (0.78, 0.88)   # where a single reel's middle sits once it has slid into place
REEL_W_RANGE = (0.65, 1.08)  # its length, as a share of REEL_TRACK_W (Castbound's is ~555 px, 0.72)
REEL_CENTER_TOL = 16         # px at 1080p: how far off the window's middle it may be


def reel_in_place(track: Track, origin: tuple[int, int], window: tuple[int, int], scale: float = 1.0,
                  placed: bool = True) -> bool:
    """Whether a track read as a single reel is where and how big a reel really is: centered in
    the game window, REEL_TRACK_W long and in the lower middle. The hotbar, the bait line and the
    progress bar can look like a track, and a reel locked onto one of them was played for the
    whole reel timeout. `origin` is the picture's top-left inside the window; `placed` False (a
    watched region picked by hand, not the whole window) only checks the length."""
    if not REEL_W_RANGE[0] * REEL_TRACK_W * scale <= track.width <= REEL_W_RANGE[1] * REEL_TRACK_W * scale:
        return False
    if not placed:
        return True
    cx = origin[0] + (track.left + track.right) / 2
    cy = origin[1] + (track.top + track.bottom) / 2
    return abs(cx - window[0] / 2) <= REEL_CENTER_TOL * scale \
        and REEL_REST_Y[0] * window[1] <= cy <= REEL_REST_Y[1] * window[1]


# The hotbar, measured on Gabriel's 1920x1080 pictures (2026-12): square slots side by side, centered along the
# bottom of the window. The game hides it for as long as a reel is on and brings it back in the very frame the
# reel is decided, while the caught (or lost) reel itself stays on screen for up to a second more.
HOTBAR_SLOT = 68.9           # px at 1080p from one slot to the next
HOTBAR_ROWS = (68, 10)       # px at 1080p above the bottom of the window: the slots' rows, without their edges
HOTBAR_SLOTS = range(9, 3, -1)
HOTBAR_EDGES = 0.6           # this share of the slots' side edges must show (the closing reel slides across some)


def hotbar_shown(img: np.ndarray, origin: tuple[int, int], window: tuple[int, int], scale: float = 1.0) -> bool:
    """Whether the hotbar is on screen, told by the sides of its slots: upright lines at the same distance
    from each other. `img` starts at `origin` inside the game window, which is `window` (width, height) big."""
    y0, y1 = (window[1] - int(v * scale) - origin[1] for v in HOTBAR_ROWS)
    y0, y1 = max(0, y0), min(img.shape[0], y1)
    cx, reach = window[0] / 2 - 0.4 * scale - origin[0], int((4.5 * HOTBAR_SLOT + 6) * scale)
    x0, x1 = max(0, int(cx) - reach), min(img.shape[1], int(cx) + reach + 1)
    if y1 - y0 < 30 * scale or x1 - x0 < 4 * HOTBAR_SLOT * scale:
        return False
    gray = cv2.cvtColor(np.ascontiguousarray(img[y0:y1, x0:x1, :3]), cv2.COLOR_BGR2GRAY).astype(np.int16)
    step = np.diff(gray, axis=1)
    edge = np.maximum((step >= 8).mean(axis=0), (step <= -8).mean(axis=0)) >= 0.7
    near = max(1, int(round(4 * scale)))
    for n in HOTBAR_SLOTS:
        at = [int(round(cx - x0 + (k - n / 2) * HOTBAR_SLOT * scale)) for k in range(n + 1)]
        if sum(bool(edge[max(0, x - near): max(0, x + near + 1)].any()) for x in at) >= max(4, HOTBAR_EDGES * (n + 1)):
            return True
    return False


def _standard_spot(img: np.ndarray, track: Track, scale: float) -> bool:
    """True for a see-through track of the usual size in the usual place. The color-free fish
    finder is only trusted there, as a busy scene has plenty of thin upright things in it."""
    mid = (track.top + track.bottom) / 2 / img.shape[0]
    return not track.solid and abs(track.width - REEL_TRACK_W * scale) <= 40 * scale \
        and REEL_TRACK_Y[0] <= mid <= REEL_TRACK_Y[1]


def _fish_by_shape(img: np.ndarray, track: Track, scale: float = 1.0) -> float | None:
    """x of the fish line whatever its color: a thin upright strip that differs from the screen on
    both sides of it all the way across the track, and sticks out above and below it."""
    pad, depth = max(4, int(6 * scale)), max(4, int(8 * scale))
    y0, y1 = max(0, track.top - pad - depth), min(img.shape[0], track.bottom + pad + depth)
    patch = img[y0:y1, track.left:track.right, :3].astype(np.int16)
    if patch.shape[1] < 40:
        return None
    side = max(5, int(12 * scale))
    n = patch.shape[1]
    padded = np.pad(patch, ((0, 0), (side, side), (0, 0)), mode="edge")
    left = padded[:, :n]
    right = padded[:, 2 * side:2 * side + n]
    # Unlike the screen at both sides (a step, like the bar's edge, differs from one side only).
    odd = (np.abs(patch - left).max(axis=2) > 30) & (np.abs(patch - right).max(axis=2) > 30)
    t, b = track.top - y0, track.bottom - y0
    inside = odd[t + 2: max(t + 3, b - 2)].mean(axis=0)
    above = odd[max(0, t - pad - depth): max(1, t - pad)].mean(axis=0)
    below = odd[b + pad: b + pad + depth].mean(axis=0)
    score = inside * (np.maximum(above, below) >= 0.6) * (np.minimum(above, below) >= 0.3)
    runs = [r for r in _runs(score >= 0.7, max_gap=1) if 3 * scale <= r[1] - r[0] <= 20 * scale]
    if len(runs) != 1:
        return None                 # nothing, or several: not sure which one is the fish
    a, z = runs[0]
    return track.left + (a + z - 1) / 2


def _fish_on_solid_track(img: np.ndarray, track: Track, scale: float = 1.0) -> float | None:
    """x of the fish on a solid, framed track (Astraeus Serenade): a dark line with a thin light
    outline on each side, running from above the track to below it. The bar's own sparkle sticks
    out too, but it is one bright spike, not a dark line between two light ones."""
    y0, y1 = max(0, track.top - int(12 * scale)), min(img.shape[0], track.bottom + int(8 * scale))
    b, g, r = cv2.split(np.ascontiguousarray(img[y0:y1, track.left:track.right, :3]))
    val = cv2.max(cv2.max(b, g), r).astype(np.int16)
    n = val.shape[1]
    near, far = max(2, int(4 * scale)), max(3, int(8 * scale))
    pad = np.pad(val, ((0, 0), (far, far)), mode="edge")
    # Light on both sides at (nearly) the same distance: the outline of a line, not two things
    # that happen to sit either side of a dark gap.
    notch = np.zeros(val.shape, bool)
    for d in range(near, far + 1):
        for e in (d - 1, d, d + 1):
            if near <= e <= far:
                lit = np.minimum(pad[:, far - d: far - d + n], pad[:, far + e: far + e + n])
                notch |= (lit - val) >= FISH_NOTCH
    score = notch.mean(axis=0)
    runs = [z for z in _runs(score >= 0.7, max_gap=1) if z[1] - z[0] <= 12 * scale]
    if not runs:
        return None
    a, z = max(runs, key=lambda z: score[z[0]:z[1]].sum())
    return track.left + (a + z - 1) / 2


def _bar_runs(bar: np.ndarray, scale: float, fish_col: float | None) -> list[tuple[int, int]]:
    """Stretches of bar columns long enough to be your bar. The fish line is drawn over the bar and
    splits it; where there is bar on both sides of the fish, the fish's columns count as bar."""
    if fish_col is not None:
        c, half, near = int(round(fish_col)), int(7 * scale), int(12 * scale)
        a, z = max(0, c - half), min(bar.size, c + half + 1)
        if a < z and bar[max(0, a - near):a].any() and bar[z:z + near].any():
            bar = bar.copy()
            bar[a:z] = True
    return [r for r in _runs(bar, max_gap=int(6 * scale)) if r[1] - r[0] >= BAR_MIN_WIDTH * scale]


def _bar_by_background(img: np.ndarray, background: np.ndarray, track: Track,
                       scale: float, fish_col: float | None = None) -> tuple[int, int] | None:
    """Your bar, using a picture of the same spot from just before the reel showed. There the
    see-through track is exactly that picture darkened, pixel by pixel, so snow, lava or a busy
    effect behind it no longer looks like the bar. Pixels that changed anyway (moving water, an
    effect) only count when most of a column disagrees."""
    th = track.bottom - track.top
    q = max(1, th // 4)
    sl = (slice(track.top + q, track.bottom - q), slice(track.left, track.right))
    band = img[sl][:, :, :3].astype(np.float32)
    bg = background[sl][:, :, :3].astype(np.float32)
    if band.shape != bg.shape or band.shape[0] == 0 or band.shape[1] < BAR_MIN_WIDTH * scale:
        return None
    ratio = (band.sum(axis=2) + 6) / (bg.sum(axis=2) + 6)
    sane = ratio[(ratio >= TRACK_K_MIN) & (ratio <= TRACK_K_MAX)]
    if sane.size < 0.2 * ratio.size:
        return None                                   # the picture does not match this spot
    k = float(np.median(sane))
    expected = bg * k + 4
    off = np.abs(band - expected).max(axis=2) > 16 + 0.15 * expected.max(axis=2)
    bar = off.mean(axis=0) >= 0.6
    runs = _bar_runs(bar, scale, fish_col)
    if not runs:
        return None
    a, z = max(runs, key=lambda r: r[1] - r[0])
    if z - a >= 0.97 * band.shape[1]:
        return None
    return track.left + a, track.left + z


def find_bar(img: np.ndarray, track: Track, scale: float = 1.0,
             hint: list[str] | None = None, background: np.ndarray | None = None,
             fish_x: float | None = None) -> tuple[int, int] | None:
    """(left, right) of your bar, whatever its color or style.

    The track is see-through: each column of it is the scene just above or below it, darkened by
    the same amount. Your bar is drawn on top, so its columns stop following that rule. Columns
    are marked as bar where they break it, and where that cannot tell (a bar about as dark as the
    track), the bar's two upright edges are used instead."""
    fish_col = None if fish_x is None else fish_x - track.left
    if background is not None and not track.solid:
        found = _bar_by_background(img, background, track, scale, fish_col)
        if found is not None:
            return found
    h = img.shape[0]
    th = track.bottom - track.top
    q = max(1, th // 4)
    band = img[track.top + q: track.bottom - q, track.left:track.right, :3].astype(np.float32)
    if band.shape[0] == 0 or band.shape[1] < BAR_MIN_WIDTH * scale:
        return None
    off, depth = max(2, int(4 * scale)), max(3, int(10 * scale))
    above = img[max(0, track.top - off - depth): max(0, track.top - off), track.left:track.right, :3]
    below = img[min(h, track.bottom + off): min(h, track.bottom + off + depth), track.left:track.right, :3]
    ref_rows = np.concatenate([above, below], axis=0).astype(np.float32)
    if ref_rows.shape[0] == 0:
        return None
    ref = np.median(ref_rows, axis=0)                      # scene around each column
    col = np.median(band, axis=0)                          # what the track shows in each column
    if track.solid:
        return _bar_on_solid_track(col, track, scale, fish_col)
    # How much the track darkens the scene: the game's constant, re-measured on the columns that
    # follow it best (the darkest relative to their surroundings), and kept in a sane range.
    ratio = (col.sum(axis=1) + 6) / (ref.sum(axis=1) + 6)
    sane = ratio[(ratio >= TRACK_K_MIN) & (ratio <= TRACK_K_MAX)]
    k = float(np.median(sane)) if sane.size >= 0.1 * ratio.size else TRACK_K
    expected = ref * k + 4
    brighter = (col - expected).max(axis=1)
    # Your bar casts a soft shadow on the track, so a little darker than expected is not the bar;
    # only much darker is (a black bar over a bright scene).
    darker = (expected - col).max(axis=1) - 0.3 * expected.max(axis=1)
    res = np.maximum(brighter, darker)
    # Where the scene above and below the track differ, what is behind the track is less certain.
    unsure = np.zeros(col.shape[0], np.float32)
    if above.shape[0] and below.shape[0]:
        unsure = np.abs(np.median(above.astype(np.float32), axis=0)
                        - np.median(below.astype(np.float32), axis=0)).max(axis=1) * k * 0.5
    tol = 14 + 0.12 * expected.max(axis=1) + unsure
    # Over a darkish scene the track is near-black, so anything clearly lit on it is the bar too.
    bar = (res > tol) | ((col.max(axis=1) >= DARK) & (expected.max(axis=1) < DARK - 25))
    # A stretch of one flat color, clearly lighter than the track would be there, is a solid bar
    # (a tinted bar over a busy scene: the scene makes `tol` too careful to see it otherwise).
    bar |= _flat_lit(col, expected, scale)
    if hint:
        # This rod's bar colors, from a scan: columns mostly in those colors are bar too.
        near = np.zeros(band.shape[:2], bool)
        for c in hint:
            near |= np.abs(band - np.array(hex_to_bgr(c), np.float32)).max(axis=2) <= HINT_TOLERANCE
        bar |= near.mean(axis=0) >= 0.5
    runs = _bar_runs(bar, scale, fish_col)
    if runs:
        a, z = max(runs, key=lambda r: r[1] - r[0])
        if z - a < 0.97 * band.shape[1]:
            return track.left + a, track.left + z
    return _bar_by_edges(band, ref_rows, track, scale)


def _flat_lit(col: np.ndarray, expected: np.ndarray, scale: float) -> np.ndarray:
    """Columns in stretches of nearly one color (a solid bar) that are clearly lighter than the
    see-through track would be there. The scene behind a see-through track is never that flat
    and that bright at once once darkened."""
    w = col.shape[0]
    out = np.zeros(w, bool)
    if w < 2:
        return out
    step = np.abs(np.diff(col, axis=0)).max(axis=1) > FLAT_STEP
    cuts = np.flatnonzero(step) + 1
    lit = (col - expected).max(axis=1) >= FLAT_LIT
    for a, z in zip(np.concatenate([[0], cuts]), np.concatenate([cuts, [w]])):
        if z - a >= FLAT_MIN * scale and lit[a:z].mean() >= 0.9 \
                and np.abs(col[a:z] - np.median(col[a:z], axis=0)).max() <= 2 * FLAT_STEP:
            out[a:z] = True
    return out


def _bar_on_solid_track(col: np.ndarray, track: Track, scale: float,
                        fish_col: float | None = None) -> tuple[int, int] | None:
    """On a solid track there is no scene to compare with: the track is one flat color, the
    darkest that covers a good part of it, and your bar is the longest stretch that is not it."""
    level = col.max(axis=1)
    base = np.median(col[level <= np.percentile(level, 15) + 4], axis=0)
    bar = np.abs(col - base).max(axis=1) > SOLID_BAR_DIFF
    runs = _bar_runs(bar, scale, fish_col)
    if not runs:
        return None
    a, z = max(runs, key=lambda r: r[1] - r[0])
    if z - a >= 0.97 * col.shape[0]:
        return None
    return track.left + a, track.left + z


def _bar_by_edges(band: np.ndarray, ref_rows: np.ndarray, track: Track, scale: float) -> tuple[int, int] | None:
    """A bar about as dark as the track: find its two upright edges (a sharp change all the way
    down the track that the scene around it does not have) and take the pair that encloses the
    most different stretch."""
    w = band.shape[1]
    step = np.abs(np.diff(band, axis=1)).max(axis=2)        # rows x (w - 1)
    tall = np.percentile(step, 30, axis=0)                  # strong in most rows: a real upright edge
    scene = np.abs(np.diff(np.median(ref_rows, axis=0), axis=0)).max(axis=1) * 0.5
    edge = tall - scene
    pad = int(4 * scale)
    edge[:pad] = 0
    edge[-pad:] = 0
    cand = [int(i) + 1 for i in np.argsort(edge)[::-1][:10] if edge[i] > 12]
    cand = sorted(set(cand) | {0, w})
    col = np.median(band, axis=0)
    best, best_score = None, 0.0
    for i, a in enumerate(cand):
        for z in cand[i + 1:]:
            if not BAR_MIN_WIDTH * scale <= z - a <= 0.9 * w:
                continue
            inside = col[a:z].mean(axis=0)
            outside = np.concatenate([col[:a], col[z:]]).mean(axis=0)
            score = float(np.abs(inside - outside).max())
            if score > best_score:
                best, best_score = (a, z), score
    if best is None or best_score < 8:
        return None
    return track.left + best[0], track.left + best[1]


def find_progress(img: np.ndarray, track: Track, scale: float = 1.0) -> float | None:
    """How full the progress bar under the track is, 0 to 1, or None if it cannot be read."""
    h = img.shape[0]
    region = img[track.bottom + int(25 * scale): min(h, track.bottom + int(70 * scale)), track.left:track.right, :3]
    if region.size == 0:
        return None
    # The usual bar first, read from where it always sits (any fill color, effects over the fill).
    centered = _centered_progress(region, scale)
    if centered is not None:
        return centered
    # The outline next: a long white fill under a faint outline also looks like a light frame.
    framed = _outlined_progress(region, scale)
    if framed is None:
        framed = _framed_progress(region, scale)
    if framed is not None:
        return framed
    if _full_framed(region, scale):
        # A full framed bar (Astraeus Serenade) is one light block: the frame's lines and the fill
        # between them. It used to be read as an empty pastel bar or, over a dark scene, an empty
        # dark one (0.0), so the macro never saw the catch finish and kept pressing as the reel
        # closed. Full bars read as None, like the others that turn solid when done.
        return None
    pastel = _pastel_progress(region, scale)
    if pastel is not None:
        return pastel
    dark = _dark(region)
    ys = np.flatnonzero(dark.sum(axis=1) >= 40 * scale)
    if ys.size == 0:
        return None
    y = int(ys[len(ys) // 2])
    bright = region[y].max(axis=1) > 150
    dcols, bcols = np.flatnonzero(dark[y]), np.flatnonzero(bright)
    left = int(min(dcols.min(), bcols.min())) if bcols.size else int(dcols.min())
    right = int(dcols.max()) + 1
    return float(bright[left:right].sum() / max(1, right - left))


def _full_framed(region: np.ndarray, scale: float) -> bool:
    """A full framed progress bar (Astraeus Serenade): a light block the progress bar's length and a
    few px tall, whose top and bottom rows are the frame (one even color end to end) and whose inside
    is the fill (another color, shading from gold to purple)."""
    img = np.ascontiguousarray(region[:, :, :3]).astype(np.int16)
    light = img.max(axis=2) >= 180
    want = PROGRESS_W * scale
    spans: list[tuple[int, int] | None] = []
    for y in range(light.shape[0]):
        runs = [r for r in _runs(light[y], max_gap=2) if abs((r[1] - r[0]) - want) <= 0.12 * want]
        spans.append(max(runs, key=lambda r: r[1] - r[0]) if runs else None)
    y = 0
    while y < len(spans):
        if spans[y] is None:
            y += 1
            continue
        top = y
        while y < len(spans) and spans[y] is not None:
            y += 1
        bottom = y - 1
        if not 6 * scale <= bottom - top + 1 <= 18 * scale:
            continue
        a = max(spans[top][0], spans[bottom][0]) + 3
        z = min(spans[top][1], spans[bottom][1]) - 3
        if z - a < 0.8 * want:
            continue
        edge_t, edge_b, mid = img[top, a:z], img[bottom, a:z], img[(top + bottom) // 2, a:z]
        even = lambda row: float(row.std(axis=0).max()) <= 12          # noqa: E731
        apart = lambda row: float(np.abs(row - mid).mean()) >= 15      # noqa: E731
        if even(edge_t) and even(edge_b) and apart(edge_t) and apart(edge_b):
            return True
    return False


REQUIEM_PROGRESS = (420, 38, 44)   # px at 1080p: its length, and the rows (below the track) of its fill


def requiem_progress(img: np.ndarray, track: Track, scale: float) -> float | None:
    """The Requiem's progress bar: a dim green fill (too dark for the other readers, which see an empty
    bar) with a sharp right end, over a near-black bar with a thin green outline. None when there is
    no green at its left end: nearly empty, or a skin with other colors."""
    length, y0, y1 = (int(round(v * scale)) for v in REQUIEM_PROGRESS)
    left = int(round((track.left + track.right) / 2 - length / 2))
    rows = img[track.bottom + y0:track.bottom + y1 + 1, max(0, left):left + length, :3].astype(np.int16)
    if left < 0 or rows.shape[0] < 2 or rows.shape[1] < length:
        return None
    b, g, r = rows[:, :, 0], rows[:, :, 1], rows[:, :, 2]
    # The passive's orange slash runs along the fill once a reel, with a yellow mark at the fill's end: part of
    # the fill (it read as 0% there, Dec 24).
    slash = (r >= 140) & (r - b >= 40)
    # More rows than the outline and a sliver of green scene could make up.
    green = (((g - r >= 25) & (g > b)) | slash).mean(axis=0) >= 0.55
    first = _runs(green, max_gap=max(2, int(4 * scale)))[:1]
    if not first or first[0][0] > 6 * scale:
        return None
    return min(1.0, first[0][1] / length)


def _centered_progress(region: np.ndarray, scale: float) -> float | None:
    """The usual progress bar read from where it always is: PROGRESS_W long, centered under the
    track, its unfilled part near black. The fill is everything left of the near-black stretch that
    runs to the bar's right end, whatever its color.

    Fischmas reels broke the other readers (Gabriel's Toxinburst session, Dec 19): boss fish turn
    the fill pink and purple and add a red bar under it, which over snow read as an empty pastel bar
    (0%), and a purple sparkle on the left end of a white fill read as 14%. Either way the progress
    seemed to drop from ~70% to nothing, the reel was called over ("a new one is on screen") and the
    fish counted as escaped, five times in a row, which stopped the session. Things drawn over the
    fill no longer matter: only the dark stretch is measured, from the right.

    None when no such bar is seen (full bars, other rods' bars, dark scenes): the others judge."""
    v = np.ascontiguousarray(region).max(axis=2)
    h, w = v.shape
    want = PROGRESS_W * scale
    a = int(round(w / 2 - want / 2))
    z = int(round(w / 2 + want / 2))
    if a < 0 or z > w:
        return None
    unlit = v < 150         # the unfilled part: near black, or tinted by a glow under it (a boss's red bar)
    tail = int(12 * scale)
    end_slack = int(6 * scale)
    gap_max = max(2, int(4 * scale))
    reads: list[tuple[int, float]] = []
    for y in range(h):
        # The right end of the bar is unfilled: dark (see-through, so over snow only ~80), and
        # clearly darker than the scene just past it (allowing a few px for the bar's rounded end
        # and the small slack in where it sits).
        end = float(np.median(v[y, z - tail - end_slack:z - end_slack]))
        past = v[y, z + int(3 * scale):z + int(14 * scale)]
        if end > 110 or past.size == 0 or float(np.median(past)) - end < 40:
            continue
        row = unlit[y, a:z]
        i, gap, start = len(row) - end_slack - 1, 0, None
        while i >= 0:
            if row[i]:
                start, gap = i, 0
            else:
                gap += 1
                if gap > gap_max:
                    break
            i -= 1
        if start is None:
            continue
        # The stretch must really be the bar's unfilled part: unlit all the way along it.
        if row[start:len(row) - end_slack].mean() < 0.85:
            continue
        # Left of it, the fill: mostly lit (a dark scene would be dark here too).
        if start > 4 * scale and row[:start].mean() > 0.4:
            continue
        reads.append((y, start / max(1.0, want)))
    if not reads:
        return None
    # The bar is a band a few rows tall; take the topmost band (a boss's red bar sits under it).
    bands: list[list[tuple[int, float]]] = []
    for y, f in reads:
        if bands and y - bands[-1][-1][0] <= 2 and abs(f - bands[-1][-1][1]) <= 0.03:
            bands[-1].append((y, f))
        else:
            bands.append([(y, f)])
    for band in bands:
        if not 3 <= len(band) <= 16 * scale:
            continue
        fill = float(np.median([f for _, f in band]))
        return 0.0 if fill < 0.01 else min(1.0, fill)
    return None


def _pastel_progress(region: np.ndarray, scale: float) -> float | None:
    """A progress bar with no dark part (Nico's Yarncaster): pure white fill over a light pastel
    gradient. The fill is the white run from the left end of the long light band."""
    lo = region.min(axis=2)
    hi = region.max(axis=2)
    light = hi >= 180
    rows = np.flatnonzero(light.mean(axis=1) >= 0.45)
    if rows.size < 3:
        return None
    y = int(rows[len(rows) // 2])
    runs = [r for r in _runs(light[y], max_gap=2) if abs((r[1] - r[0]) - PROGRESS_W * scale) <= 0.12 * PROGRESS_W * scale]
    if not runs:
        return None                 # not the progress bar's length: snow or a glow, not a bar
    a, z = max(runs, key=lambda r: r[1] - r[0])
    white = lo[y, a:z] >= 245
    n = 0
    while n < white.size and white[n:n + 3].any():
        n += 1
    if n >= 0.98 * (z - a):
        return None                 # all white: a full bar turns solid, read as None like the others
    return float(n / max(1, z - a))


def _framed_progress(region: np.ndarray, scale: float) -> float | None:
    """A progress bar drawn as a thin light frame (Astraeus Serenade): two long light lines a few
    pixels apart, with the fill rising from the left between them. None if there is no such frame."""
    b, g, r = cv2.split(np.ascontiguousarray(region))
    v = cv2.max(cv2.max(b, g), r)
    light = v >= 180
    min_len = 0.3 * v.shape[1]
    lines = [y for y in range(v.shape[0]) if light[y].sum() >= min_len]
    for top in lines:
        for bottom in lines:
            gap = bottom - top
            if not max(3, 4 * scale) <= gap <= 22 * scale:
                continue
            cols = np.flatnonzero(light[top] & light[bottom])
            if cols.size < min_len:
                continue
            left, right = int(cols.min()), int(cols.max()) + 1
            # A drawn frame: both lines unbroken, and thin (the rows just outside them are not light).
            # A bright scene or the fill itself makes light rows too, but patchy or thick ones.
            if cols.size < 0.95 * (right - left):
                continue
            if top == 0 or bottom + 1 >= v.shape[0]:
                continue
            if light[top - 1, left:right].mean() > 0.1 or light[bottom + 1, left:right].mean() > 0.1:
                continue
            # Light all the way through is a solid block (another rod's fill), not a frame.
            if light[(top + bottom) // 2, left:right].mean() >= 0.95:
                continue
            mid = v[(top + bottom) // 2, left:right]
            # The fill grows from the left: count up to the first long unfilled stretch.
            runs = _runs(mid >= 150, max_gap=int(3 * scale))
            if not runs or runs[0][0] > 4 * scale:
                return 0.0
            return float(min(1.0, runs[0][1] / max(1, mid.size)))
    return None


def _outlined_progress(region: np.ndarray, scale: float) -> float | None:
    """A progress bar drawn as a thin grey outline (it fades towards the middle) around a near-black
    inside that fills with white from the left (Bellona's Waraxe). Over any background the inside is
    only white or near black, and each outline row stands out from the inside row next to it.
    None if there is no such bar."""
    v = np.ascontiguousarray(region).max(axis=2).astype(np.int16)
    h, w = v.shape
    min_len = 0.3 * w
    step = np.abs(np.diff(v, axis=0)) >= 30            # step[y]: row y and row y + 1 differ a lot
    rows = np.flatnonzero(step.sum(axis=1) >= min_len)
    candidates = set(int(y) for y in rows)
    for top in rows:
        top = int(top)
        for gap in range(max(3, int(4 * scale)), int(22 * scale) + 1):
            bottom = top + gap
            if bottom >= h or bottom - 1 not in candidates:
                continue
            inner = v[top + 1:bottom]
            cols = ((inner >= 150) | (inner <= 40)).all(axis=0) & step[top] & step[bottom - 1]
            runs = _runs(cols, max_gap=int(3 * scale))
            if not runs:
                continue
            left, right = max(runs, key=lambda r: r[1] - r[0])
            if right - left < min_len:
                continue
            mid = v[(top + bottom) // 2, left:right]
            fill = _runs(mid >= 150, max_gap=int(3 * scale))
            if not fill or fill[0][0] > 4 * scale:
                return 0.0
            if fill[0][1] >= 0.97 * mid.size:
                continue                         # all white: could be any light block, let the others judge
            if (mid[fill[0][1]:] >= 150).mean() > 0.1:
                continue                         # white again further on: not one fill from the left
            return float(min(1.0, fill[0][1] / max(1, mid.size)))
    return None


@dataclass
class ReelReading:
    track: Track
    fish_x: float | None
    bar_left: int | None
    bar_right: int | None
    progress: float | None = None
    exact: bool = False       # read by the rod's own fixed colors: nothing to second-guess
    effect: bool = False      # an effect (a slash) covers part of the bar or fish: no colors to learn from

    @property
    def fish_y(self) -> int:
        return (self.track.top + self.track.bottom) // 2

    @property
    def bar_found(self) -> bool:
        return self.bar_left is not None and self.fish_x is not None

    @property
    def bar_center(self) -> float | None:
        return None if self.bar_left is None else (self.bar_left + self.bar_right) / 2

    @property
    def bar_width(self) -> int | None:
        return None if self.bar_left is None else self.bar_right - self.bar_left

    @property
    def fish_inside(self) -> bool:
        return self.bar_found and self.bar_left <= self.fish_x <= self.bar_right

    def error(self) -> float:
        """How far the fish is right of the bar's center (negative: to the left)."""
        if self.bar_center is None or self.fish_x is None:
            return 0.0
        return self.fish_x - self.bar_center


# ------------------------------------------------------------------ Nate's Blade
# Measured from Gabriel's 1920x1080 pictures (2026-12-23) and the wiki's animation. The track is solid
# near-black red (#280000 to #3B0000) and glows red (up to #840404) next to your bar, the bar is flat red
# (#AF2727, arrows #942121) in a thin dark frame (#5C1919), and the fish is a yellow fish picture
# (#FFDF3E, ~24 px wide) with a glow. A spiked wheel moves with the bar, and swords and gems decorate the
# ends. Slashes cut across the bar in bright red and make it grow, from 30% to nearly 80% of the track.
# The usual solid track readers took the bar's dark frame for the fish line and the glow for the bar.
# It is told by its colors, not by the rod picked in the settings, so it also works before one is picked.
BLADE_FISH_W = (8, 40)       # px at 1080p: how wide the yellow fish may read
BLADE_GAP = 46               # px at 1080p: a slash or the fish across the bar hides at most this much
BLADE_PROGRESS = (420, 36, 44)   # px at 1080p: the progress bar's length and rows below the track


def _blade_masks(rows: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(bar, fish, track and its glow) pixels of a band of Nate's Blade's reel."""
    px = rows[..., :3].astype(np.int16)
    b, g, r = px[..., 0], px[..., 1], px[..., 2]
    bar = (r >= 80) & (r <= 215) & (np.minimum(g, b) >= 16) & (np.maximum(g, b) <= 62) & (r >= 2.4 * np.maximum(g, b))
    fish = (r >= 215) & (g >= 140) & (b <= 120) & (g - b >= 70)
    track = (r >= 20) & (r <= 145) & (np.maximum(g, b) <= 14)
    return bar, fish, track


def _blade_ends(img: np.ndarray, track: Track, scale: float) -> Track:
    """The track's real ends. Its glow and the swords behind it can make the usual search stop ~35 px short,
    and a bar resting at an end was then cut off. The track (or your bar on it) runs on in its own colors up
    to its thin light frame."""
    q = max(2, (track.bottom - track.top) // 4)
    reach = int(60 * scale)
    x0, x1 = max(0, track.left - reach), min(img.shape[1], track.right + reach)
    bar, fish, base = _blade_masks(img[track.top + q: track.bottom - q, x0:x1])
    own = (bar | fish | base).mean(axis=0) >= 0.9
    a, z = track.left - x0, track.right - x0
    runs = [r for r in _runs(own, max_gap=int(3 * scale)) if r[0] < z and r[1] > a]
    if not runs:
        return track
    frame = max(1, int(round(2 * scale)))
    left, right = x0 + min(r[0] for r in runs) - frame, x0 + max(r[1] for r in runs) + frame
    # Only as far as a reel's track goes: beside it, a dark red scene could carry on.
    if abs((right - left) - REEL_TRACK_W * scale) > 12 * scale:
        return track
    return replace(track, left=max(0, left), right=min(img.shape[1], right))


def find_blade_reel(img: np.ndarray, track: Track, scale: float = 1.0) -> ReelReading | None:
    """Nate's Blade's reel at `track`, or None when what is there is not that reel."""
    th = track.bottom - track.top
    q = max(2, th // 4)
    if track.top < 0 or track.bottom > img.shape[0] or track.left < 0 or track.right > img.shape[1] \
            or track.width < 2 * BAR_MIN_WIDTH * scale:
        return None
    track = _blade_ends(img, track, scale)
    bar, fish, base = _blade_masks(img[track.top + q: track.bottom - q, track.left:track.right])
    # The fish picture stands ~20 px above the track. Looked at in full, enough of it still shows while a
    # slash runs across it.
    whole = _blade_masks(img[max(0, track.top - int(20 * scale)): track.bottom, track.left:track.right])[1]
    fish_cols = (whole.mean(axis=0) >= 0.2) & (fish.mean(axis=0) >= 0.1)
    bar_cols = bar.mean(axis=0) >= 0.5
    pad = max(2, int(4 * scale))          # the track's own light frame at its ends
    # Nearly every column must be one of this reel's own colors (a slash can hide a few).
    if (bar_cols | fish_cols | (base.mean(axis=0) >= 0.6))[pad:-pad].mean() < 0.85:
        return None
    fishes = [r for r in _runs(fish_cols, max_gap=int(10 * scale))
              if BLADE_FISH_W[0] * scale <= r[1] - r[0] <= BLADE_FISH_W[1] * scale]
    if not fishes:
        return None
    a, z = max(fishes, key=lambda r: r[1] - r[0])
    fish_x = track.left + (a + z - 1) / 2
    c = int(round((a + z - 1) / 2))
    slash = float(fish[:, max(0, c - 1): c + 2].mean()) < 0.9
    # The slash and the fish are drawn over the bar: bar on both sides of a short gap is one bar. A
    # sliver is not a part of it: the track's own end frame can read as the bar's color.
    for u, w in _runs(bar_cols, max_gap=2):
        if w - u < 6 * scale:
            bar_cols[u:w] = False
    bars = [r for r in _runs(bar_cols, max_gap=int(BLADE_GAP * scale)) if r[1] - r[0] >= BAR_MIN_WIDTH * scale]
    if not bars:
        return ReelReading(track, fish_x, None, None, blade_progress(img, track, scale), True, slash)
    a, z = max(bars, key=lambda r: r[1] - r[0])
    return ReelReading(track, fish_x, track.left + a, track.left + z, blade_progress(img, track, scale), True, slash)


def blade_progress(img: np.ndarray, track: Track, scale: float = 1.0) -> float | None:
    """Nate's Blade's progress bar: a red fill (#9F0808) over near-black red (#2B0A0A), too dark for the
    other readers, which jumped between the real fill and empty. The unfilled part is one flat color, so its
    start is the end of the fill, whatever gold sparks the fill has on it. None when it is full or not there."""
    length, y0, y1 = (int(round(v * scale)) for v in BLADE_PROGRESS)
    left = int(round((track.left + track.right) / 2 - length / 2))
    rows = img[track.bottom + y0: track.bottom + y1, max(0, left): left + length, :3]
    if left < 0 or rows.shape[0] < 3 or rows.shape[1] < length:
        return None
    px = np.median(rows, axis=0).astype(np.int16)
    b, g, r = px[:, 0], px[:, 1], px[:, 2]
    empty = (r >= 25) & (r <= 70) & (np.maximum(g, b) <= 26)
    lit = r >= 110
    slack = int(8 * scale)
    # The unfilled part starts at the first real stretch of it; a slash can cross it further on.
    runs = [z for z in _runs(empty, max_gap=1) if z[1] - z[0] >= slack]
    if not runs:
        return None
    start = runs[0][0]
    if empty[start:].mean() < 0.6:
        return None
    if start <= slack:
        return 0.0
    if lit[:start].mean() < 0.8:
        return None                 # something else is drawn there
    return min(1.0, start / length)


POINTER_W, POINTER_H = (7, 34), (11, 40)     # px: Roblox's hand, arrow and aiming ring on any screen size


def without_pointer(img: np.ndarray) -> np.ndarray:
    """The picture with the mouse pointer wiped off: over the reel it hides a bar's end or passes for
    a mark on the bar. Roblox draws it plain white with a black outline all around, which nothing on a
    reel has at that size. Each of its columns takes the colors just above and below it, because a reel
    looks the same all the way down. Returns `img` itself when there is no pointer."""
    white = cv2.inRange(img, (200,) * img.shape[2], (255,) * img.shape[2])
    n, labels, stats, _mid = cv2.connectedComponentsWithStats(white, connectivity=8)
    out = None
    fits = np.flatnonzero((stats[:, 2] >= POINTER_W[0]) & (stats[:, 2] <= POINTER_W[1])
                          & (stats[:, 3] >= POINTER_H[0]) & (stats[:, 3] <= POINTER_H[1]) & (stats[:, 4] >= 30))
    for i in fits:
        if i == 0:
            continue
        x, y, w, h = (int(v) for v in stats[i, :4])
        m = 4
        y0, y1, x0, x1 = max(0, y - m), min(img.shape[0], y + h + m), max(0, x - m), min(img.shape[1], x + w + m)
        mine = (labels[y0:y1, x0:x1] == i).astype(np.uint8)
        # The pixel next to the white may be half white, half black: the darker of the two around it counts.
        dark = cv2.erode(img[y0:y1, x0:x1, :3].max(axis=2), np.ones((3, 3), np.uint8))
        ring = (cv2.dilate(mine, np.ones((3, 3), np.uint8)) - mine).astype(bool)
        if (dark[ring] < 70).mean() < 0.85:
            continue
        if out is None:
            out = img.copy()
        gone = cv2.dilate(mine, np.ones((5, 5), np.uint8)).astype(bool)
        patch = out[y0:y1, x0:x1]
        for c in np.flatnonzero(gone.any(axis=0)):
            keep = np.flatnonzero(~gone[:, c])
            if keep.size:
                rows = np.flatnonzero(gone[:, c])
                near = keep[np.abs(rows[:, None] - keep[None]).argmin(axis=1)]
                patch[rows, c] = patch[near, c]
    return img if out is None else out


def find_reel(img: np.ndarray, fish_color: str, tolerance: int, scale: float = 1.0,
              known: Track | None = None, bar_hint: list[str] | None = None,
              style: str = "", background: np.ndarray | None = None) -> ReelReading | None:
    """The reel minigame (track and fish line), or None if it is not on screen.
    Pass the track from the previous reading as `known` while a reel is under way, and a picture
    of the same spot from just before the reel showed as `background` (see _bar_by_background).
    style: "castbound" for the Castbound rod's reel (a sword for the fish, a rainbow bar), "solid"
    for a rod known to draw a solid track (Astraeus Serenade), "requiem" for the Requiem's progress bar."""
    if style == "castbound":
        # Castbound has its own track finder: the usual one can lock onto the hotbar (it did live).
        track = find_castbound_track(img, scale, known)
        return find_castbound(img, track, scale) if track else None
    tracks = _track_candidates(img, scale, known)
    if not tracks and known is not None and track_edges(img, known, scale) >= EDGE_POOR:
        # Mid-reel the track search can come up empty on a busy scene (grass) where the first
        # find needed the whole screen. The reel doesn't move once in place: read it where it was.
        # The fish must still be found on it, so a reel that has gone is still seen as gone.
        tracks = [known]
    # Nate's Blade first: the general readers take its bar's border for the fish. Also looked for where the
    # track was last seen: its bar grows until too little of the track is left for the search above.
    for track in [t for t in tracks if t.solid] + ([known] if known is not None and known.solid else []):
        blade = find_blade_reel(img, track, scale)
        if blade is not None:
            return blade
    if not tracks:
        return None
    if style == "solid":
        # A rod known to draw a solid track: read every candidate that way, whatever the scene.
        solid_tracks: list[Track] = []
        for t in tracks:
            t = replace(t, solid=True)
            if t not in solid_tracks:
                solid_tracks.append(t)
        tracks = solid_tracks
    for track in tracks:
        fish = _fish_on_solid_track(img, track, scale) if track.solid else None
        if fish is None and not (track.solid and any(not t.solid and t.top == track.top for t in tracks)):
            fish = find_fish(img, track, fish_color, tolerance, scale)
        if fish is not None:
            break
    else:
        # No fish of the usual color: some rods draw it another color (a pale pink capsule).
        # Look for any thin upright line running across the track instead, on the see-through
        # readings only (a solid track has its own fish finder above).
        for track in tracks:
            fish = _fish_by_shape(img, track, scale) if _standard_spot(img, track, scale) else None
            if fish is not None:
                break
        else:
            return None
    if background is not None and known is None and not track.solid:
        track = _track_ends_by_background(img, background, track, scale)
    track = _snap_to_reel_width(img, track, scale)
    bar = None if track.solid else _bar_by_overhang(img, track, scale, fish)
    general = find_bar(img, track, scale, bar_hint, background, fish)
    if bar is None or (general is not None and _covers(general, bar)):
        # The overhang can be cut short where the scene just above or below is busy; the general
        # reading is taken when it holds the overhang reading and more.
        bar = general
    progress = requiem_progress(img, track, scale) if style == "requiem" else None
    if progress is None:
        progress = find_progress(img, track, scale)
    return ReelReading(track, fish, bar[0] if bar else None, bar[1] if bar else None, progress)


def _covers(big: tuple[int, int], small: tuple[int, int]) -> bool:
    """big is wider than small and holds most of it."""
    overlap = min(big[1], small[1]) - max(big[0], small[0])
    return big[1] - big[0] > small[1] - small[0] and overlap >= 0.8 * (small[1] - small[0])


def _snap_to_reel_width(img: np.ndarray, track: Track, scale: float) -> Track:
    """A single reel's track is always REEL_TRACK_W long and centered. When snow or a glow under
    its ends makes it read a little short, a bar at an end gets cut off: widen it to the real
    length. Only a near miss is widened; anything else is left as read."""
    full = REEL_TRACK_W * scale
    cx = (track.left + track.right) / 2
    if track.solid or not 0 < full - track.width <= 90 * scale or abs(cx - img.shape[1] / 2) > 6 * scale:
        return track
    left = int(round(cx - full / 2))
    return replace(track, left=max(0, left), right=min(img.shape[1], left + int(round(full))))


def _bar_by_overhang(img: np.ndarray, track: Track, scale: float = 1.0,
                     fish_x: float | None = None) -> tuple[int, int] | None:
    """Your bar on rods that draw it taller than the track (Nico's Yarncaster: a framed bar that
    sticks out ~8 px above and below a pale track). Its columns differ from the scene just above
    and just below the track, both at once; on other rods the bar is the track's height."""
    near_a, far_a = track.top - max(3, int(4 * scale)), track.top - int(14 * scale)
    near_b, far_b = track.bottom + max(2, int(3 * scale)), track.bottom + int(13 * scale)
    if far_a < 0 or far_b >= img.shape[0]:
        return None
    seg = img[:, track.left:track.right, :3].astype(np.int16)

    def odd(near: int, far: int) -> np.ndarray:
        rows = range(near - 1, near + 2)
        return np.sum([np.abs(seg[r] - seg[far]).max(axis=1) > 40 for r in rows], axis=0) >= 2

    both = odd(near_a, far_a) & odd(near_b, far_b)
    fish_col = None if fish_x is None else fish_x - track.left
    runs = _bar_runs(both, scale, fish_col)
    runs = [r for r in runs if r[1] - r[0] >= 0.12 * track.width]
    if not runs:
        return None
    a, z = max(runs, key=lambda r: r[1] - r[0])
    # The bar's own frame is what sticks out, so it looks the same just above and just below the
    # track. Scene clutter there (a stripe above, the track's shadow below) does not.
    same = np.abs(seg[near_a, a:z] - seg[near_b, a:z]).max(axis=1) <= OVERHANG_SAME
    if same.mean() < 0.6:
        return None
    return track.left + a, track.left + z


def _track_ends_by_background(img: np.ndarray, background: np.ndarray, track: Track, scale: float) -> Track:
    """The track's ends, from where the screen got darker by the track's amount since the picture
    from before the reel. A bright, busy scene can break the track into pieces for the usual search."""
    th = track.bottom - track.top
    q = max(1, th // 4)
    band = img[track.top + q: track.bottom - q, :, :3].astype(np.float32).sum(axis=2)
    bg = background[track.top + q: track.bottom - q, :, :3].astype(np.float32).sum(axis=2)
    if band.shape != bg.shape or band.size == 0:
        return track
    ratio = (band + 6) / (bg + 6)
    dimmed = ((ratio >= TRACK_K_MIN) & (ratio <= TRACK_K_MAX) & (bg >= 60)).mean(axis=0) >= 0.7
    runs = [r for r in _runs(dimmed, max_gap=int(12 * scale)) if r[1] - r[0] >= 30 * scale]
    if not runs:
        return track
    x0, x1 = min(r[0] for r in runs), max(r[1] for r in runs)
    cx = img.shape[1] / 2                      # the track sits in the middle; your bar may hide one end
    x0, x1 = int(min(x0, 2 * cx - x1)), int(max(x1, 2 * cx - x0))
    if not TRACK_MIN_LEN * scale <= x1 - x0 <= TRACK_MAX_LEN * scale or x0 < 0 or x1 > img.shape[1]:
        return track
    # Only widen or confirm; a dark scene (where nothing dims much) keeps what the search found.
    return replace(track, left=min(track.left, x0), right=max(track.right, x1))


# ------------------------------------------------------------------ Castbound
# Measured from Gabriel's 1920x1080 pictures (2026-12-14). The track is a light purple-grey band
# (about #5E4363), the fish is a big violet sword (#5A16AA) that sticks far out above the track,
# your bar is a rainbow gradient (or dark grey with a pink diamond while the fish is outside it)
# in a light frame, and the progress bar fills with a bright gradient over a darker one.
# Floating decoration rods circle the reel; only the track's own rows are looked at.

def _hsv(img: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(np.ascontiguousarray(img[:, :, :3]), cv2.COLOR_BGR2HSV)


def _castbound_rows(track: Track, scale: float) -> tuple[int, int]:
    pad = max(2, int(4 * scale))
    return track.top + pad, max(track.top + pad + 1, track.bottom - pad)


def _sword(hsv: np.ndarray) -> np.ndarray:
    """Violet sword pixels."""
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return (h >= 118) & (h <= 142) & (s >= 150) & (v >= 80)


def _castbound_plain(hsv: np.ndarray) -> np.ndarray:
    """The track's own purple-grey. It is see-through, so its hue shifts with the scene behind it:
    #5E4363 over dark water (hue ~148), #56456B over blue (~134), bluer still over cyan (~110).
    The sword is far more saturated, your bar either grey (off the fish) or bright (on it)."""
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return (h >= 100) & (h <= 170) & (s >= 30) & (s <= 128) & (v >= 50) & (v <= 150)


def castbound_track_color(hex_color: str) -> bool:
    """Whether a #RRGGBB color is Castbound's track purple-grey (see _castbound_plain)."""
    try:
        r, g, b = (int(hex_color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return False
    return bool(_castbound_plain(_hsv(np.array([[[b, g, r]]], np.uint8)))[0, 0])


CASTBOUND_TRACK_W = 776   # px at 1920x1080
PROGRESS_W = 428          # px at 1920x1080: the progress bar under a single reel (x 745-1173)


def find_castbound_track(img: np.ndarray, scale: float = 1.0, known: Track | None = None) -> Track | None:
    """Castbound's track: a band of purple-grey rows in the lower middle of the screen. The usual
    track finder looks for a dark band and can lock onto the hotbar instead (it did live).
    The track is always CASTBOUND_TRACK_W long and centered in the game window (or, with `known`,
    the track found earlier in this picture's coordinates, centered where that one was), so only
    its rows are searched for. Its ends are not: your bar, the sword and a see-through stretch
    tinted by bright scenery (yellow, cyan) can cover half of it (Gabriel's Dec 18 pictures)."""
    h, w = img.shape[:2]
    expected = CASTBOUND_TRACK_W * scale
    cx = (known.left + known.right) / 2 if known is not None else w / 2
    x0, x1 = int(round(cx - expected / 2)), int(round(cx + expected / 2))
    if x0 < 0 or x1 > w:
        return None
    if known is not None:
        y0, y1 = max(0, known.top - int(40 * scale)), min(h, known.bottom + int(40 * scale))
    elif h < 500 * scale:
        y0, y1 = 0, h                      # a cut-out around the reel (calibration's reference shots)
    else:
        y0, y1 = int(h * 0.70), int(h * 0.96)
    plain = _castbound_plain(_hsv(img[y0:y1, x0:x1]))
    frac = plain.mean(axis=1)
    best = None
    for a, b in _runs(frac >= 0.2, max_gap=max(1, int(2 * scale))):
        if not 18 * scale <= b - a <= 46 * scale:
            continue
        score = float(frac[a:b].mean())
        if best is None or score > best[0]:
            best = (score, a, b)
    if best is None:
        return None
    _, a, b = best
    track = Track(y0 + a, y0 + b, x0, x1)
    # A purple band of the scene has no straight edges along it; the track has its light frame.
    if track_edges(img, track, scale) < EDGE_POOR:
        return None
    return track


def find_castbound_fish(img: np.ndarray, track: Track, scale: float = 1.0) -> float | None:
    """x of the sword's middle: violet columns inside the track that carry on above it."""
    y0, y1 = _castbound_rows(track, scale)
    above = max(0, track.top - int(40 * scale)), max(1, track.top - int(6 * scale))
    hsv = _hsv(img[:, track.left:track.right])
    inside = _sword(hsv[y0:y1]).mean(axis=0) >= 0.3
    up = _sword(hsv[above[0]:above[1]]).mean(axis=0) >= 0.3
    cols = np.flatnonzero(inside & up)
    if cols.size < max(3, int(5 * scale)):
        return None
    runs = _runs(inside & up, max_gap=int(4 * scale))
    a, b = max(runs, key=lambda r: r[1] - r[0])
    return track.left + (a + b - 1) / 2


def _castbound_frame_lines(img: np.ndarray, track: Track, scale: float = 1.0) -> list[tuple[int, int]]:
    """Columns (in the track's own coordinates) of the light vertical lines of your bar's frame:
    a few px lighter than the columns both sides of them, all down the track. The sword's outline
    makes them too; the caller keeps the ones at a bar's ends."""
    y0, y1 = _castbound_rows(track, scale)
    seg = img[y0:y1, track.left:track.right, :3].max(axis=2).astype(np.int16)
    if seg.shape[1] < 20:
        return []
    d = max(3, int(round(4 * scale)))
    left = np.full_like(seg, 255)
    right = np.full_like(seg, 255)
    left[:, d:] = seg[:, :-d]
    right[:, :-d] = seg[:, d:]
    lit = ((seg - left) >= 18) & ((seg - right) >= 18)
    return [(a, b) for a, b in _runs(lit.mean(axis=0) >= 0.6, max_gap=1) if b - a <= max(6, int(7 * scale))]


def find_castbound_bar(img: np.ndarray, track: Track, scale: float = 1.0) -> tuple[int, int] | None:
    """Your bar: a stretch of the track that is not the track's purple-grey (the sword is skipped
    over, it can sit on top of the bar), cut to the light lines of the bar's frame. Off the fish the
    bar is dark grey, and the see-through track over yellow scenery turns a similar olive, so a
    stretch only counts as your bar where its frame shows (when any stretch has one)."""
    y0, y1 = _castbound_rows(track, scale)
    hsv = _hsv(img[y0:y1, track.left:track.right])
    plain = _castbound_plain(hsv)
    sword = _sword(hsv).mean(axis=0) >= 0.3
    other = (~plain).mean(axis=0) >= 0.6
    # The sword counts as bar only where it is drawn over the bar (bar on both sides of it).
    runs = _runs((other & ~sword) | _fill_between(other & ~sword, sword), max_gap=int(3 * scale))
    runs = [r for r in runs if r[1] - r[0] >= 40 * scale]
    if not runs:
        return None
    sword_cols = np.flatnonzero(sword)
    pad = int(6 * scale)
    lines = [ln for ln in _castbound_frame_lines(img, track, scale)
             if not (sword_cols.size and np.abs(sword_cols - (ln[0] + ln[1]) / 2).min() <= pad)]
    reach, slack = int(40 * scale), int(5 * scale)
    over = _castbound_overhang(img, track, scale)
    pieces = set()
    for a, b in runs:
        # A frame line inside a stretch splits it: the bar on one side, an olive stretch of track
        # (over a yellow glow) on the other. Every run of whole pieces is a candidate.
        inner = sorted(ln for ln in lines if a + slack < ln[0] and ln[1] < b - slack)
        cuts = [a] + [(ln[0] + ln[1]) // 2 for ln in inner] + [b]
        for i in range(len(cuts) - 1):
            for j in range(i + 1, len(cuts)):
                pieces.add((cuts[i], cuts[j]))
    framed = []
    for a, b in pieces:
        lefts = [ln for ln in lines if a - slack <= ln[0] <= a + reach]
        rights = [ln for ln in lines if b - reach <= ln[1] <= b + slack]
        na = min(lefts)[0] if lefts else a
        nb = max(rights, key=lambda ln: ln[1])[1] if rights else b
        if nb - na < 40 * scale:
            continue
        # On the fish the rainbow is as bright as the frame line (and off it the line can blend into
        # an olive stretch), so a missing line is found from where the frame stops sticking out
        # above and below the track.
        sticks = [(na + u, na + v) for u, v in _runs(over[na:nb], max_gap=int(3 * scale))]
        if sticks and sticks[-1][1] - sticks[0][0] >= 40 * scale:
            if not lefts:
                na = sticks[0][0]
            if not rights:
                nb = sticks[-1][1]
        if nb - na < 40 * scale:
            continue
        share = round(float(over[na:nb].mean()), 1)
        framed.append((share, bool(lefts) + bool(rights), nb - na, na, nb))
    if not framed:
        return None
    *_, a, b = max(framed)
    return track.left + a, track.left + b


def _castbound_overhang(img: np.ndarray, track: Track, scale: float = 1.0) -> np.ndarray:
    """Per column of the track: whether something sticks out just above AND just below it that
    differs from the scene a little further out. Your bar's frame does (by ~5 px above, ~3 below);
    the see-through track does not, whatever the scene behind it."""
    W = track.right - track.left
    na, fa = track.top - max(2, int(3 * scale)), track.top - int(12 * scale)
    nb, fb = track.bottom + max(1, int(2 * scale)), track.bottom + int(11 * scale)
    if fa < 0 or fb >= img.shape[0]:
        return np.ones(W, bool)                  # can't tell: don't hold it against any stretch
    seg = img[:, track.left:track.right, :3].astype(np.int16)
    up = np.abs(seg[na] - seg[fa]).max(axis=1) > 40
    down = np.abs(seg[nb] - seg[fb]).max(axis=1) > 40
    return up & down


def _fill_between(bar: np.ndarray, sword: np.ndarray) -> np.ndarray:
    """Sword columns that have bar on both sides (the sword drawn over the bar)."""
    out = np.zeros_like(bar)
    for a, b in _runs(sword):
        if a > 0 and b < bar.size and bar[max(0, a - 3):a].any() and bar[b:b + 3].any():
            out[a:b] = True
    return out


def find_gradient_progress(img: np.ndarray, track: Track, scale: float = 1.0) -> float | None:
    """A progress bar whose fill is a bright gradient over a darker gradient (Castbound), on a
    lighter or darker scene: the bar is the longest stretch that is either bright and colorful or
    clearly darker, and the fill is the bright part from its left end."""
    h = img.shape[0]
    region = img[track.bottom + int(20 * scale): min(h, track.bottom + int(60 * scale)), track.left:track.right]
    if region.size == 0:
        return None
    hsv = _hsv(region)
    s, v = hsv[..., 1].astype(np.int16), hsv[..., 2].astype(np.int16)
    fill = (v >= 200) & (s >= 60)
    rest = (v <= 125) & (v >= 50) & (s >= 35)      # the darker, still tinted, unfilled part
    both = fill | rest
    rows = np.flatnonzero(both.sum(axis=1) >= 0.3 * region.shape[1])
    if rows.size < 2:
        return None
    # Column by column over the bar's rows, so a decoration rod crossing it only leaves a thin gap.
    band = both[rows].mean(axis=0) >= 0.5
    runs = _runs(band, max_gap=int(12 * scale))
    a, b = max(runs, key=lambda r: r[1] - r[0]) if runs else (0, 0)
    if b - a < 0.3 * region.shape[1]:
        return None
    # The progress bar is always PROGRESS_W long and centered under the track. Its unfilled part
    # can fade into the scene, so a band much shorter than that is the fill alone: measure
    # against the real length instead.
    full = int(PROGRESS_W * scale)
    if b - a < 0.9 * full:
        a = max(0, region.shape[1] // 2 - full // 2)
        b = min(region.shape[1], a + full)
    lit = fill[rows, a:b].mean(axis=0) >= 0.5
    f = _runs(lit, max_gap=int(12 * scale))      # bridge a decoration rod crossing the fill
    if not f or f[0][0] > 8 * scale:
        return 0.0
    if f[0][1] < lit.size and lit[f[0][1]:].mean() > 0.1:
        return None                              # bright again further on: not a fill from the left
    return float(min(1.0, f[0][1] / max(1, b - a)))


def find_castbound(img: np.ndarray, track: Track, scale: float = 1.0) -> ReelReading | None:
    fish = find_castbound_fish(img, track, scale)
    if fish is None:
        return None
    # The bar's own reader first (cut to its frame lines); the frame sticking out above and below
    # the track finds it where a glow in the scene washes out the track's color.
    bar = find_castbound_bar(img, track, scale) or _bar_by_overhang(img, track, scale, fish)
    return ReelReading(track, fish, bar[0] if bar else None, bar[1] if bar else None,
                       find_gradient_progress(img, track, scale))


# Bellona's Waraxe shows two reels side by side, centered at these fractions of the screen width
# (measured at 1920x1080: x 142-920 and 1000-1776). Each is looked for in its own slice, just
# wider than one track. The right one slides in sideways as it appears; until it is in place it
# is read as too long (with its end marker taken for the fish), so it is not taken as a reel yet.
DUAL_CENTERS = (0.2766, 0.7234)
DUAL_PAD = 24          # px at 1080p on each side of a track in its slice
DUAL_W_TOL = 40        # px at 1080p: how far a Waraxe track's length may be off REEL_TRACK_W
DUAL_REST_Y = (0.78, 0.98)   # where a Waraxe track's middle may be (it slides up from below)


def _shift_track(t: Track, dx: int) -> Track:
    return Track(t.top, t.bottom, t.left + dx, t.right + dx, t.solid)


def dual_in_place(track: Track, side: int, window: tuple[int, int], scale: float = 1.0, dy: int = 0) -> bool:
    """Whether a track read for Waraxe reel `side` (0 left, 1 right) is where and how big that
    reel is: REEL_TRACK_W long, centered on its spot and in the bottom part of the window. `dy`:
    the picture's top row inside the window. A box of writing (the "+20% Lure" note) or a dark
    band of the scene was read as a reel and played until the reel timeout."""
    if abs(track.width - REEL_TRACK_W * scale) > DUAL_W_TOL * scale:
        return False
    if abs((track.left + track.right) / 2 - DUAL_CENTERS[side] * window[0]) > REEL_CENTER_TOL * scale:
        return False
    mid = dy + (track.top + track.bottom) / 2
    return DUAL_REST_Y[0] * window[1] <= mid <= DUAL_REST_Y[1] * window[1]


def mirror_track(t: Track, width: int) -> Track:
    """The Waraxe's other track: the two sit mirrored about the middle of the window."""
    return Track(t.top, t.bottom, width - t.right, width - t.left, t.solid)


def find_dual_reels(img: np.ndarray, fish_color: str, tolerance: int, scale: float = 1.0,
                    known: tuple[Track | None, Track | None] = (None, None),
                    bar_hint: list[str] | None = None,
                    rows: tuple[int, int] | None = None) -> tuple[ReelReading | None, ReelReading | None]:
    """Bellona's Waraxe: (left reel, right reel), each None when it is not on screen. Positions are
    in `img` coordinates, like find_reel's. `img` spans the game window's whole width; when it is
    only a strip of its rows, `rows` is (the strip's top row in the window, the window's height)."""
    h, w = img.shape[:2]
    dy, window_h = rows if rows is not None else (0, h)
    out = []
    for side, (center, k) in enumerate(zip(DUAL_CENTERS, known)):
        cx = int(round(w * center))
        half = int((REEL_TRACK_W / 2 + DUAL_PAD) * scale)
        x0, x1 = max(0, cx - half), min(w, cx + half)
        r = find_reel(img[:, x0:x1], fish_color, tolerance, scale,
                      _shift_track(k, -x0) if k else None, bar_hint)
        if r is not None:
            r = ReelReading(_shift_track(r.track, x0), None if r.fish_x is None else r.fish_x + x0,
                            None if r.bar_left is None else r.bar_left + x0,
                            None if r.bar_right is None else r.bar_right + x0, r.progress)
            if not dual_in_place(r.track, side, (w, window_h), scale, dy):
                r = None
        out.append(r)
    return out[0], out[1]


# ------------------------------------------------------------------ cast
POWER_BAR_MIN_X = 0.5     # the power bar is right of the window's middle (your character)


@dataclass
class PowerBar:
    x: int
    top: int        # top of the bar (top of the green Perfect zone)
    bottom: int     # bottom of the bar (exclusive)
    fill: float     # 0 to 1, how far the white fill has risen
    green: bool     # the fill has reached the green zone, or the whole bar has turned green
    zone_color: tuple[int, int, int] | None = None   # (r, g, b) of the Perfect zone, for calibration

    @property
    def perfect(self) -> bool:
        return self.green


def _vertical_parts(mask: np.ndarray, min_h: int, scale: float) -> list[tuple[int, int, int, int]]:
    """(x, y, w, h) of thin upright pieces of a mask."""
    m = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN,
                         cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(3, min_h) | 1)))
    n, _, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in st[i])
        if 3 * scale <= w <= 18 * scale and area >= 0.6 * w * h:
            out.append((x, y, w, h))
    return out


def find_power_bar(img: np.ndarray, color: str = "#81FF75", tolerance: int = 25,
                   scale: float = 1.0, whole: bool = False) -> PowerBar | None:
    """The cast power bar: a thin upright bar (~10 x 275 px) next to your character, with a green
    Perfect zone at the top and a white fill that rises from the bottom while you hold the mouse.
    When the fill reaches the green zone the whole bar flashes green: that is the moment to let go."""
    h, w = img.shape[:2]
    # The bar is never near the screen's edges, and always shows on the right of your character, who
    # stands in the middle. Left of the middle sit other bars that are not it, such as the Hades'
    # Soul Scythe's green passive meter, which read as a full Perfect bar and let casts go after
    # 30 ms. `whole` searches all of a small capture around the bar.
    y0, x0 = (0, 0) if whole else (int(h * 0.15), int(w * POWER_BAR_MIN_X))
    y1, x1 = (h, w) if whole else (int(h * 0.85), int(w * 0.8))
    mid = np.ascontiguousarray(img[y0:y1, x0:x1, :3])
    b, g, r = cv2.split(mid)
    hi = cv2.max(cv2.max(b, g), r)
    lo = cv2.min(cv2.min(b, g), r)
    white = (lo >= 185) & (cv2.subtract(hi, lo) <= 35)
    g16 = g.astype(np.int16)
    green = ((g16 >= 110) & (g16 >= r.astype(np.int16) + 45) & (g16 >= b.astype(np.int16) + 40)) | \
        (color_mask(mid, color, tolerance) > 0)

    for gx, gy, gw, gh in _vertical_parts(green, int(100 * scale), scale):
        if 140 * scale <= gh <= 450 * scale and _outlined(hi, gx, gy, gw, gh, scale):   # all green: full
            return PowerBar(x0 + gx + gw // 2, y0 + gy, y0 + gy + gh, 1.0, True)
    # The Perfect zone: a small green box (filled or just outlined) at the top of the bar.
    zones = []
    n, _, st, _ = cv2.connectedComponentsWithStats(green.astype(np.uint8), connectivity=8)
    for i in range(1, n):
        x, y, bw, bh, area = (int(v) for v in st[i])
        if 5 * scale <= bw <= 18 * scale and 4 * scale <= bh <= 60 * scale and area >= 0.25 * bw * bh:
            zones.append((x, y, bw, bh))
    whites = _join_fill_parts(_vertical_parts(white, int(8 * scale), scale), hi, scale)
    best: PowerBar | None = None
    for gx, gy, gw, gh in zones:
        for wx, wy, ww, wh in whites:                   # white fill under this green zone
            if wx > gx + gw or gx > wx + ww or abs(ww - gw) > 6 * scale:
                continue
            if wy < gy + gh - 3 * scale or wh < 8 * scale:
                continue
            length = wy + wh - gy
            if not 120 * scale <= length <= 450 * scale:
                continue
            if not _outlined(hi, wx, wy, ww, wh, scale):
                continue                                # a glowing stripe or a bright edge, not the bar
            if _bar_goes_on(hi, wx, gy, ww, scale):
                continue                                # something green behind the see-through bar
            touching = wy <= gy + gh + 3 * scale
            bar = PowerBar(x0 + gx + gw // 2, y0 + gy, y0 + wy + wh, min(1.0, wh / length), touching,
                           _median_rgb(mid[gy:gy + gh, gx:gx + gw][green[gy:gy + gh, gx:gx + gw]]))
            if best is None or bar.fill > best.fill:
                best = bar
    if best is None:
        best = _power_bar_by_outline(mid, hi, green, whites, scale)
        if best is not None:
            best = replace(best, x=x0 + best.x, top=y0 + best.top, bottom=y0 + best.bottom)
    return best


def _join_fill_parts(parts: list[tuple[int, int, int, int]], hi: np.ndarray,
                     scale: float) -> list[tuple[int, int, int, int]]:
    """Joins pieces of the white fill cut apart by something drawn over the bar, such as the dark
    smear behind the text that floats over your head after a catch. The fill always runs unbroken
    up from the bottom, so two pieces in the same outline, one above the other, are one fill."""
    parts = sorted(parts, key=lambda p: (p[0], p[1]))
    out: list[tuple[int, int, int, int]] = []
    for p in sorted(parts, key=lambda p: p[1]):
        for i, q in enumerate(out):
            qx, qy, qw, qh = q
            gap_top, gap = qy + qh, p[1] - (qy + qh)
            if abs(p[0] - qx) <= 3 * scale and abs(p[2] - qw) <= 4 * scale and 0 <= gap <= 70 * scale \
                    and (gap < 2 or _outlined(hi, min(qx, p[0]), gap_top, min(qw, p[2]), gap, scale)):
                x = min(qx, p[0])
                out[i] = (x, qy, max(qx + qw, p[0] + p[2]) - x, p[1] + p[3] - qy)
                break
        else:
            out.append(p)
    return out


def _power_bar_by_outline(mid: np.ndarray, hi: np.ndarray, green: np.ndarray,
                          whites: list[tuple[int, int, int, int]], scale: float) -> PowerBar | None:
    """The power bar found from its outlined white fill when its Perfect zone does not stand out on
    its own (green grass or glowing green stripes right next to it). Climbs the bar's dark outline
    up from the fill and takes the highest green rows inside it as the Perfect zone."""
    reach = max(2, int(round(4 * scale)))
    best: PowerBar | None = None
    for wx, wy, ww, wh in whites:
        if wh < 8 * scale or not 5 * scale <= ww <= 18 * scale or not _outlined(hi, wx, wy, ww, wh, scale):
            continue
        cols = slice(wx, wx + ww)
        side = (hi < 90) | green
        top, misses, y = wy, 0, wy - 1
        while y >= max(0, int(wy + wh - 450 * scale)) and misses <= 2:
            left = side[y, max(0, wx - reach):wx]
            right = side[y, wx + ww:wx + ww + reach]
            if left.size and right.size and left.any() and right.any():
                top, misses = y, 0
            else:
                misses += 1
            y -= 1
        # Up from the fill through the empty part of the bar to the first green rows: the zone
        # (its own edge may not be dark, so look a zone's height past where the outline stops).
        top = max(0, top - int(16 * scale))
        rows = np.where(green[top:wy, cols].mean(axis=1) >= 0.4)[0]
        if rows.size == 0:
            continue
        zbot = top + int(rows[-1])
        ztop, cap = zbot, max(4, int(16 * scale))
        if _bar_goes_on(hi, wx, zbot - cap, ww, scale):
            # Something green behind the see-through bar, further down: the zone is the highest green in it.
            zbot = top + int(rows[0])
            while zbot + 1 < wy and zbot + 1 - top - int(rows[0]) < cap and green[zbot + 1, cols].mean() >= 0.4:
                zbot += 1
            ztop = zbot
            if _bar_goes_on(hi, wx, top + int(rows[0]), ww, scale):
                continue                            # cut off by the picture's edge: the zone is not in it
        while ztop - 1 >= top and zbot - ztop < cap and green[ztop - 1, cols].mean() >= 0.4:
            ztop -= 1
        length = wy + wh - ztop
        if not 120 * scale <= length <= 450 * scale or zbot - ztop + 1 > 60 * scale:
            continue
        touching = wy <= zbot + 1 + 3 * scale
        zone = mid[ztop:zbot + 1, cols][green[ztop:zbot + 1, cols]]
        bar = PowerBar(wx + ww // 2, ztop, wy + wh, min(1.0, wh / length), touching, _median_rgb(zone))
        if best is None or bar.fill > best.fill:
            best = bar
    return best


def _bar_goes_on(hi: np.ndarray, x: int, top: int, w: int, scale: float) -> bool:
    """The bar's outline runs on above `top`, so that is not its upper end. The empty part of the bar is
    see-through: the Requiem's own green rod behind it was taken for the Perfect zone (Dec 24)."""
    reach = int(24 * scale)
    y, side = top - reach - int(4 * scale), max(2, int(round(4 * scale)))
    if y < 0 or not _outlined(hi, x, y, w, reach, scale):
        return False
    # Lighter inside than the outline on both sides, or it is only a dark scene above the bar.
    rows = hi[y:y + reach].astype(np.int16)
    inside = np.median(rows[:, x + 1:x + w - 1], axis=1)
    edge = np.maximum(rows[:, max(0, x - side):x].min(axis=1), rows[:, x + w:x + w + side].min(axis=1))
    return bool((inside - edge >= 25).mean() >= 0.6)


def cast_flash(img: np.ndarray, x: int, top: int, bottom: int, scale: float = 1.0) -> bool | None:
    """Right after a cast the power bar grows and its fill flashes: green for a Perfect cast (True), pink for
    any other (False). None: no flash in this picture. x, top, bottom: the bar while the button was held."""
    y0, y1 = max(0, top + int(0.1 * (bottom - top))), min(img.shape[0], bottom)
    if y1 - y0 < 80 * scale:
        return None
    half, reach = max(2, int(2 * scale)), int(12 * scale)
    a, z = max(0, x - reach - half), min(img.shape[1], x + reach + half + 1)
    part = img[y0:y1, a:z, :3].astype(np.int16)
    b, g, r = part[:, :, 0], part[:, :, 1], part[:, :, 2]
    green = (g >= 180) & (g - r >= 28) & (g - b >= 22) & (np.minimum(r, b) >= 80)
    pink = (r >= 180) & (r - g >= 14) & (r - b >= 14) & (np.minimum(g, b) >= 120)
    low = int(0.6 * (y1 - y0))                          # a miss may have let go low: only the lower rows are sure
    for flash, mask in ((True, green), (False, pink[low:])):
        share = mask.mean(axis=0)
        inside = np.convolve(share >= 0.6, np.ones(2 * half + 1), "valid")
        if inside.size and inside.max() >= 2 * half + 1:
            return flash
    return None


def _outlined(hi: np.ndarray, x: int, y: int, w: int, h: int, scale: float) -> bool:
    """True when the upright strip has the power bar's thin dark outline on both sides: a pixel
    darker than 90 within 4 px of each edge on most rows. Glowing stripes, snow and bright edges
    in the scene that look like the fill have no such outline."""
    reach = max(2, int(round(4 * scale)))
    left = hi[y:y + h, max(0, x - reach):x]
    right = hi[y:y + h, x + w:x + w + reach]
    if left.shape[1] == 0 or right.shape[1] == 0:
        return False
    rows = (left.min(axis=1) < 90) & (right.min(axis=1) < 90)
    return float(rows.mean()) >= 0.6


def power_bar_green(img: np.ndarray, color: str, tolerance: int, scale: float = 1.0) -> bool:
    """True when the power bar is in the Perfect zone (white fill at the top, or the bar all green)."""
    bar = find_power_bar(img, color, tolerance, scale)
    return bool(bar and bar.perfect)


# ------------------------------------------------------------- calibration
def _median_rgb(pixels: np.ndarray) -> tuple[int, int, int] | None:
    """(r, g, b) median of BGR pixels, or None if there are too few to trust."""
    if pixels.size == 0 or pixels.reshape(-1, pixels.shape[-1]).shape[0] < 8:
        return None
    med = np.median(pixels.reshape(-1, pixels.shape[-1])[:, :3], axis=0)
    return int(med[2]), int(med[1]), int(med[0])


def disk_color(img: np.ndarray, box: Box) -> tuple[int, int, int] | None:
    """The fill color of a shake button: the middle of the disk without its white ring and writing."""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = max(0, box.x), max(0, box.y), min(w, box.x + box.w), min(h, box.y + box.h)
    patch = img[y0:y1, x0:x1, :3]
    if patch.size == 0:
        return None
    yy, xx = np.ogrid[:y1 - y0, :x1 - x0]
    inner = np.hypot(xx - (box.x + box.w / 2 - x0), yy - (box.y + box.h / 2 - y0)) < min(box.w, box.h) * 0.38
    body = inner & (patch.max(axis=2) < 200)
    return _median_rgb(patch[body])


def fish_line_color(img: np.ndarray, track: Track, fish_x: float) -> tuple[int, int, int] | None:
    """The color of the fish line where it sticks out above the track."""
    x = int(round(fish_x))
    y1 = max(0, track.top - 2)
    y0 = max(0, y1 - 6)
    patch = img[y0:y1, max(0, x - 1): x + 2, :3]
    return _median_rgb(patch) if patch.size else None


# ------------------------------------------------------------- helpers
def annotate(img: np.ndarray, buttons: list[Box], reel: ReelReading | None) -> np.ndarray:
    """A copy of the image with what was found drawn on it, for the preview and debug screenshots."""
    out = np.ascontiguousarray(img[:, :, :3]).copy()
    cyan, orange = (245, 227, 95), (107, 159, 255)
    for b in buttons:
        cv2.rectangle(out, (b.x, b.y), (b.x + b.w, b.y + b.h), cyan, 3)
    if reel:
        t = reel.track
        cv2.rectangle(out, (t.left, t.top), (t.right, t.bottom), orange, 1)
        if reel.bar_left is not None:
            cv2.rectangle(out, (reel.bar_left, t.top - 4), (reel.bar_right, t.bottom + 4), cyan, 3)
        if reel.fish_x is not None:
            x = int(reel.fish_x)
            cv2.line(out, (x, t.top - 18), (x, t.bottom + 18), orange, 4)
    return out


def read_image_file(path: str, max_bytes: int = 40_000_000) -> np.ndarray:
    """Loads a PNG or JPG screenshot. Refuses big files and anything OpenCV cannot decode as an image."""
    data = np.fromfile(path, dtype=np.uint8, count=max_bytes + 1)
    if data.size > max_bytes:
        raise ValueError("That file is too big to be a screenshot.")
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("That file is not a PNG or JPG image.")
    return img


# ------------------------------------------------------------- catch message
# (hue range, least saturation) of the fish name in "You just caught a <name>", tried in turn:
# a strong blue (most fish), then a pale gray-teal (Crackfin Minnow: hue ~92, saturation ~65).
CATCH_NAME_COLORS = (((100, 130), 120), ((80, 100), 50))


def find_catch_message(img: np.ndarray, scale: float = 1.0) -> bool:
    """True when "You just caught a <fish>" is on screen: a line of white writing with the fish's
    name in blue or teal, under the middle of the screen. It only shows for a catch, never for a fish that
    got away, so it settles caught or lost even when the reel ends in a blink."""
    h, w = img.shape[:2]
    y0, y1 = int(h * 0.70), int(h * 0.90)
    x0, x1 = int(w * 0.22), int(w * 0.78)
    part = np.ascontiguousarray(img[y0:y1, x0:x1, :3])
    if part.size == 0:
        return False
    hue, sat, val = cv2.split(cv2.cvtColor(part, cv2.COLOR_BGR2HSV))
    # The writing has a dark outline. Snow, ice and pale water can share its colors, but not that.
    k = max(3, int(5 * scale)) | 1
    outlined = cv2.dilate((val < 90).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))) > 0
    white = (cv2.min(cv2.min(part[:, :, 0], part[:, :, 1]), part[:, :, 2]) >= 205) & outlined
    for (lo, hi), least_sat in CATCH_NAME_COLORS:
        name = (hue >= lo) & (hue <= hi) & (sat >= least_sat) & (val >= 150) & outlined
        if _catch_line(name, white, scale):
            return True
    return False


def _catch_line(blue: np.ndarray, white: np.ndarray, scale: float) -> bool:
    """A line of name-colored writing with white writing just left of it (see find_catch_message)."""
    rows = blue.sum(axis=1)
    need = 40 * scale * scale
    for a, z in _runs(rows >= 4 * scale, max_gap=int(3 * scale)):
        if not 8 * scale <= z - a <= 40 * scale:          # one line of writing
            continue
        if blue[a:z].sum() < need * 3:
            continue
        cols = np.flatnonzero(blue[a:z].any(axis=0))
        left = int(cols.min())
        # "You just caught a" in white just left of the name, on the same line.
        if white[a:z, max(0, left - int(260 * scale)): left].sum() >= need:
            return True
    return False


def bar_signature(img: np.ndarray, track: Track, bar: tuple[int, int], scale: float = 1.0) -> tuple[list[str], float]:
    """Scans your reel bar: its main colors (up to 3, as #RRGGBB, most common first) and its
    width as a share of the track. Saved per rod, so later reels know this bar's look."""
    th = track.bottom - track.top
    q = max(1, th // 4)
    a, z = bar
    pad = max(2, int(4 * scale))
    px = img[track.top + q: track.bottom - q, max(track.left, a + pad): min(track.right, z - pad), :3]
    px = px.reshape(-1, 3).astype(np.float32)
    if px.shape[0] < 30:
        return [], 0.0
    k = 3 if px.shape[0] >= 90 else 1
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    _c, labels, centers = cv2.kmeans(px, k, None, crit, 2, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.ravel(), minlength=k)
    colors = []
    for i in np.argsort(counts)[::-1]:
        if counts[i] < 0.12 * px.shape[0]:
            continue
        b, g, r = (int(round(v)) for v in centers[i])
        colors.append(f"#{r:02X}{g:02X}{b:02X}")
    return colors, (z - a) / max(1, track.width)


def bar_around(img: np.ndarray, track: Track, x: int, tolerance: int = 30) -> tuple[int, int] | None:
    """Where a bar clicked at column x starts and ends: the stretch of the track around x whose
    color stays close to the clicked one."""
    q = max(1, (track.bottom - track.top) // 4)
    col = np.median(img[track.top + q: track.bottom - q, track.left:track.right, :3].astype(np.float32), axis=0)
    i = x - track.left
    if not 0 <= i < col.shape[0]:
        return None
    near = np.abs(col - col[i]).max(axis=1) <= tolerance
    for a, z in _runs(near, max_gap=12):          # the fish line can cross the bar
        if a <= i < z:
            break
    else:
        return None
    if z - a < BAR_MIN_WIDTH:
        return None
    return track.left + a, track.left + z

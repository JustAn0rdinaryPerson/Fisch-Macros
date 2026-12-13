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

from dataclasses import dataclass

import cv2
import numpy as np

# Shake button: ~125 px across when fully shown.
SHAKE_MIN_SIDE = 105
SHAKE_MAX_SIDE = 150
# Reel track: ~778 px long and ~32 px tall.
TRACK_MIN_LEN = 400
TRACK_MAX_LEN = 1100
TRACK_MIN_H = 14
TRACK_MAX_H = 60
DARK = 70             # brightest channel of a track pixel
BAR_MIN_WIDTH = 40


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


def find_shake_buttons(img: np.ndarray, color: str, tolerance: int, scale: float = 1.0) -> list[Box]:
    """Fully shown shake buttons (filled circles of the button color with white writing), biggest first."""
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
        found.append(Box(x, y, w, h))
    found.sort(key=lambda b: b.w * b.h, reverse=True)
    return found


# ------------------------------------------------------------------ reel
@dataclass
class Track:
    top: int
    bottom: int     # exclusive
    left: int
    right: int      # exclusive

    @property
    def width(self) -> int:
        return self.right - self.left


def find_track(img: np.ndarray, scale: float = 1.0, known: Track | None = None) -> Track | None:
    """The reel track: a long near-black band. `known` is the track found earlier in the same reel,
    which keeps it found while your bar covers one end of it."""
    dark = _dark(img)
    min_run = (100 if known else 150) * scale
    rows = dark.sum(axis=1) >= min_run
    if known:   # it only slides a little up or down once shown
        near = np.zeros_like(rows)
        near[max(0, known.top - int(40 * scale)): known.bottom + int(40 * scale)] = True
        rows &= near
    best: Track | None = None
    for a, b in _runs(rows, max_gap=1):
        hgt = b - a
        if not TRACK_MIN_H * scale <= hgt <= TRACK_MAX_H * scale:
            continue
        core = dark[a + hgt // 4: b - hgt // 4]
        if known:
            x0, x1 = known.left, known.right
            if core[:, x0:x1].mean() < 0.15:
                continue
        else:
            cols = np.flatnonzero(core.mean(axis=0) > 0.5)
            if cols.size == 0:
                continue
            x0, x1 = int(cols.min()), int(cols.max()) + 1
            if not TRACK_MIN_LEN * scale <= x1 - x0 <= TRACK_MAX_LEN * scale:
                continue
            if core[:, x0:x1].mean() < 0.5:
                continue
            # The track has clean ends: just past them it is not dark.
            mid = a + hgt // 2
            pad, far = int(6 * scale), int(30 * scale)
            outside = np.concatenate([dark[mid, max(0, x0 - far): max(0, x0 - pad)], dark[mid, x1 + pad: x1 + far]])
            if outside.size and outside.mean() > 0.5:
                continue
        if best is None or hgt > best.bottom - best.top:
            best = Track(a, b, x0, x1)
    return best


def find_fish(img: np.ndarray, track: Track, color: str, tolerance: int, scale: float = 1.0) -> float | None:
    """x of the fish line: thin, fish colored, and sticking out above or below the track."""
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
    score = sticks_out * (inside > 0.3)
    runs = [r for r in _runs(score >= 0.6, max_gap=1) if 2 * scale <= r[1] - r[0] <= 20 * scale]
    if not runs:
        return None
    a, z = max(runs, key=lambda r: score[r[0]:r[1]].sum())
    return track.left + (a + z) / 2


def find_bar(img: np.ndarray, track: Track, scale: float = 1.0) -> tuple[int, int] | None:
    """(left, right) of your bar: the longest stretch of the track that is not dark."""
    q = (track.bottom - track.top) // 4
    band = img[track.top + q: track.bottom - q, track.left:track.right, :3]
    light = ~(_dark(band).mean(axis=0) > 0.5)
    runs = [r for r in _runs(light, max_gap=int(4 * scale)) if r[1] - r[0] >= BAR_MIN_WIDTH * scale]
    if not runs:
        return None
    a, z = max(runs, key=lambda r: r[1] - r[0])
    return track.left + a, track.left + z


def find_progress(img: np.ndarray, track: Track, scale: float = 1.0) -> float | None:
    """How full the progress bar under the track is, 0 to 1, or None if it cannot be read."""
    h = img.shape[0]
    region = img[track.bottom + int(25 * scale): min(h, track.bottom + int(70 * scale)), track.left:track.right, :3]
    if region.size == 0:
        return None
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


@dataclass
class ReelReading:
    track: Track
    fish_x: float | None
    bar_left: int | None
    bar_right: int | None
    progress: float | None = None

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


def find_reel(img: np.ndarray, fish_color: str, tolerance: int, scale: float = 1.0,
              known: Track | None = None) -> ReelReading | None:
    """The reel minigame (track and fish line), or None if it is not on screen.
    Pass the track from the previous reading as `known` while a reel is under way."""
    track = find_track(img, scale, known)
    if track is None:
        return None
    fish = find_fish(img, track, fish_color, tolerance, scale)
    if fish is None:
        return None
    bar = find_bar(img, track, scale)
    return ReelReading(track, fish, bar[0] if bar else None, bar[1] if bar else None,
                       find_progress(img, track, scale))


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

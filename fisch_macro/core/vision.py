"""Finds the shake buttons and the reel minigame in a screenshot.

Everything here is plain image math on a numpy array (OpenCV's BGR order),
with no screen capture or input, so it can be tested on saved screenshots.
Sizes are written for a 1920 x 1080 screen and scaled with `scale`.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

# Shake buttons at 1920x1080 are roughly 80-160 px across.
SHAKE_MIN_SIDE = 40
SHAKE_MAX_SIDE = 260
# The fish marker in the reel bar is roughly 20-60 px across.
FISH_MIN_AREA = 40
FISH_MAX_AREA = 6000
# Your bar is at least 5% of a ~780 px track.
BAR_MIN_WIDTH = 30


def hex_to_bgr(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[4:6], 16), int(c[2:4], 16), int(c[0:2], 16)


def color_mask(img: np.ndarray, color: str, tolerance: int) -> np.ndarray:
    """255 where every channel (0-255) is within `tolerance` (0-100) of `color`."""
    tol = max(0, min(100, int(tolerance)))
    target = np.array(hex_to_bgr(color), dtype=np.int16)
    lo = np.clip(target - tol, 0, 255).astype(np.uint8)
    hi = np.clip(target + tol, 0, 255).astype(np.uint8)
    return cv2.inRange(img[:, :, :3], lo, hi)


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
    """Boxes around button-shaped blobs of the shake color, biggest first."""
    mask = color_mask(img, color, tolerance)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    lo, hi = SHAKE_MIN_SIDE * scale, SHAKE_MAX_SIDE * scale
    found: list[Box] = []
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if not (lo <= w <= hi and lo <= h <= hi):
            continue
        if not 0.5 <= w / h <= 2.0:
            continue
        # A button is a mostly filled shape (circle or rounded square), not a thin outline or streak.
        if cv2.contourArea(c) < 0.45 * w * h:
            continue
        found.append(Box(x, y, w, h))
    found.sort(key=lambda b: b.w * b.h, reverse=True)
    return found


@dataclass
class ReelReading:
    fish_x: float            # center of the fish marker, in image pixels
    fish_y: int
    bar_left: int | None      # your bar, or None if it could not be found
    bar_right: int | None

    @property
    def bar_found(self) -> bool:
        return self.bar_left is not None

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
        return 0.0 if self.bar_center is None else self.fish_x - self.bar_center


def find_reel(img: np.ndarray, bar_color: str, fish_color: str, tolerance: int,
              scale: float = 1.0) -> ReelReading | None:
    """Finds the fish marker and your bar in the reel minigame, or None if it is not on screen."""
    fish_mask = color_mask(img, fish_color, tolerance)
    n, _labels, stats, centroids = cv2.connectedComponentsWithStats(fish_mask, connectivity=8)
    best = None
    lo, hi = FISH_MIN_AREA * scale * scale, FISH_MAX_AREA * scale * scale
    for i in range(1, n):
        area = stats[i, cv2.CC_STAT_AREA]
        w, h = stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT]
        if lo <= area <= hi and h >= 4 and w <= 120 * scale and (best is None or area > stats[best, cv2.CC_STAT_AREA]):
            best = i
    if best is None:
        return None
    fx, fy = centroids[best]
    top, h = stats[best, cv2.CC_STAT_TOP], stats[best, cv2.CC_STAT_HEIGHT]
    fish_w = stats[best, cv2.CC_STAT_WIDTH]

    # Your bar sits on the same row as the fish. Look for columns where most of that band is bar colored.
    band = img[max(0, top): top + h]
    bar_mask = color_mask(band, bar_color, tolerance)
    cols = (bar_mask > 0).sum(axis=0) >= max(2, h // 3)
    runs = _runs(cols, max_gap=int(fish_w) + 6)
    runs = [r for r in runs if r[1] - r[0] >= BAR_MIN_WIDTH * scale]
    if not runs:
        return ReelReading(float(fx), int(fy), None, None)
    left, right = max(runs, key=lambda r: r[1] - r[0])
    return ReelReading(float(fx), int(fy), int(left), int(right))


def _runs(cols: np.ndarray, max_gap: int) -> list[tuple[int, int]]:
    """[start, end) runs of True, joining runs separated by gaps up to max_gap (the fish covers part of the bar)."""
    idx = np.flatnonzero(cols)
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


def annotate(img: np.ndarray, buttons: list[Box], reel: ReelReading | None) -> np.ndarray:
    """A copy of the image with what was found drawn on it, for the preview and debug screenshots."""
    out = img[:, :, :3].copy()
    for b in buttons:
        cv2.rectangle(out, (b.x, b.y), (b.x + b.w, b.y + b.h), (245, 227, 95), 3)
    if reel:
        y = reel.fish_y
        cv2.circle(out, (int(reel.fish_x), y), 10, (107, 159, 255), 3)
        if reel.bar_found:
            cv2.rectangle(out, (reel.bar_left, y - 14), (reel.bar_right, y + 14), (245, 227, 95), 3)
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

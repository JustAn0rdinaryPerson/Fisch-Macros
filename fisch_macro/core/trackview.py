"""What the Reel tracking window shows: each reel frame the macro read, and how well it is tracking.

The engine sends a ReelSample a few dozen times a second while the window is open; nothing is
sent (or copied) while it is closed.
"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field

import numpy as np

VIEW_FPS = 25            # samples sent per second at most
VIEW_WIDTH = 960         # pictures are shrunk to at most this wide before they are sent
WINDOW_S = 10.0          # the stats cover this many recent seconds


@dataclass
class ReelSample:
    """One reel frame. Positions are in the (shrunk) picture's pixels."""
    t: float
    image: np.ndarray | None                    # BGR picture of the reel area, or None
    readings: list = field(default_factory=list)   # one vision.ReelReading (or None) per reel
    held: list = field(default_factory=list)       # per reel: was its button held after this frame
    ended: bool = False                            # the reel is over
    region: tuple | None = None                    # screen x, y, w, h the picture shows (before shrinking)
    guesses: list = field(default_factory=list)    # per reel: where the macro thinks the bar and fish are
                                                   # (a vision.ReelReading, or None), what it steers on


def shrink_factor(img: np.ndarray) -> float:
    """How much shrink() scales this picture by (1.0: not at all)."""
    return min(1.0, VIEW_WIDTH / max(1, img.shape[1]))


def scale_readings(readings: list, f: float) -> list:
    """Copies of the readings with every position times f (None stays None)."""
    from fisch_macro.core import vision
    if f >= 1.0:
        return list(readings)

    def sc(v):
        return None if v is None else v * f

    out = []
    for r in readings:
        if r is None:
            out.append(None)
            continue
        t = r.track
        track = vision.Track(int(t.top * f), int(t.bottom * f), int(t.left * f), int(t.right * f), t.solid)
        out.append(vision.ReelReading(track, sc(r.fish_x), None if r.bar_left is None else int(r.bar_left * f),
                                      None if r.bar_right is None else int(r.bar_right * f), r.progress))
    return out


def shrink(img: np.ndarray, readings: list) -> tuple[np.ndarray, list]:
    """A smaller copy of the picture with the readings scaled to match (they are not changed)."""
    f = shrink_factor(img)
    if f >= 1.0:
        return img.copy(), list(readings)
    import cv2
    h, w = img.shape[:2]
    small = cv2.resize(img, (int(w * f), int(h * f)), interpolation=cv2.INTER_AREA)
    return small, scale_readings(readings, f)


class Throttle:
    """True at most VIEW_FPS times a second."""

    def __init__(self, fps: float = VIEW_FPS, clock=time.monotonic):
        self.gap = 1.0 / fps
        self.clock = clock
        self._last = -1e9

    def ready(self) -> bool:
        now = self.clock()
        if now - self._last >= self.gap:
            self._last = now
            return True
        return False


@dataclass
class Point:
    t: float
    seen: bool                 # a reel was on screen
    bar: tuple | None          # (left, right) in track widths, 0..1
    fish: float | None         # in track widths
    held: bool


class TrackStats:
    """Rolling numbers for one reel: how often it was seen, how often the bar and the fish were
    both found, how often the fish sat inside the bar, and how often the button changed."""

    def __init__(self, window_s: float = WINDOW_S):
        self.window_s = window_s
        self.points: deque[Point] = deque()

    def add(self, t: float, reading, held: bool) -> None:
        if reading is None:
            self.points.append(Point(t, False, None, None, held))
        else:
            tw = max(1.0, reading.track.width)
            bar = None
            if reading.bar_left is not None:
                bar = ((reading.bar_left - reading.track.left) / tw, (reading.bar_right - reading.track.left) / tw)
            fish = None if reading.fish_x is None else (reading.fish_x - reading.track.left) / tw
            self.points.append(Point(t, True, bar, fish, held))
        while self.points and self.points[0].t < t - self.window_s:
            self.points.popleft()

    def clear(self) -> None:
        self.points.clear()

    def summary(self) -> dict:
        """seen, found, inside: fractions 0..1 (None with no data); presses: button changes per second."""
        pts = list(self.points)
        if not pts:
            return {"seen": None, "found": None, "inside": None, "presses": 0.0}
        seen = [p for p in pts if p.seen]
        found = [p for p in seen if p.bar is not None and p.fish is not None]
        inside = [p for p in found if p.bar[0] <= p.fish <= p.bar[1]]
        span = max(1e-6, pts[-1].t - pts[0].t)
        changes = sum(1 for a, b in zip(pts, pts[1:]) if a.held != b.held)
        return {"seen": len(seen) / len(pts), "found": (len(found) / len(seen)) if seen else None,
                "inside": (len(inside) / len(found)) if found else None, "presses": changes / span}

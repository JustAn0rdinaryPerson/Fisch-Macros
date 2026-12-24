"""Tranquility's music game: no reel bar, but four lanes with notes falling onto a ring each, played with
D F J K like a rhythm game.

Read from showcase videos at 1920x1080 (Dec 24): lanes 190 px apart around the middle of the screen, the
rings at 830 px, notes the size of the rings (104 px across) falling at one steady speed, 750 to 1100 px a
second depending on the fish. A note is followed from the top of its lane, and its key goes down just as it
covers the ring. The speed is measured all the time from every note on screen, because some fish change it
or freeze the notes for a moment.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import cv2
import numpy as np

log = logging.getLogger("fisch_macro")

LANES = (-285, -95, 95, 285)     # middles of the lanes, px from the middle of the screen
RING_Y = 830
RING_R = 47                      # from a ring's middle to the middle of its line
TOP_Y = 150                      # notes come in here
LAST_Y = 772                     # below this a note runs into its ring and can't be told from it
PROGRESS = (672, 1250, 1026)     # left, right, row
PART = (580, 1340, 130, 1050)    # what is looked at: left, right, top, bottom
DEFAULT_KEYS = "dfjk"
LEAD_S = 0.04                    # from seeing a frame to the game acting on a key after it (a guess)
SPEEDS = (150.0, 2500.0)         # px per second a note can fall at


def clean_keys(text: str) -> str:
    """The four lane keys from the settings, or D F J K if they make no sense."""
    keys = "".join(ch for ch in (text or "").lower() if ch.isalnum() or ch in ",.")
    keys = keys.replace("0", "")
    return keys if len(keys) == 4 and len(set(keys)) == 4 else DEFAULT_KEYS


def cut(img: np.ndarray, scale: float = 1.0) -> np.ndarray:
    """The game's part of a picture of the whole screen, at 1080p size."""
    mid = img.shape[1] / 2
    x0, x1 = (int(round(mid + (x - 960) * scale)) for x in PART[:2])
    y0, y1 = (int(round(y * scale)) for y in PART[2:])
    return fit(img[max(0, y0):y1, max(0, x0):x1, :3], (PART[1] - PART[0], PART[3] - PART[2]))


def fit(part: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """The picture at this (width, height)."""
    if part.size == 0:
        return np.zeros((size[1], size[0], 3), np.uint8)
    if part.shape[:2] != (size[1], size[0]):
        shrink = part.shape[0] > size[1]
        part = cv2.resize(part, size, interpolation=cv2.INTER_AREA if shrink else cv2.INTER_LINEAR)
    return part


def _x(lane: int) -> int:
    return 960 + LANES[lane] - PART[0]


_ANGLES = np.linspace(0, 2 * np.pi, 24, endpoint=False)


def is_open(part: np.ndarray) -> bool:
    """True when the four rings are there, in their own colors: cyan, violet, yellow, pink."""
    y = RING_Y - PART[2]
    dark = 0
    for lane in range(4):
        x = _x(lane)
        px = np.stack([part[(y + r * np.sin(_ANGLES)).round().astype(int),
                            (x + r * np.cos(_ANGLES)).round().astype(int)] for r in (45, 47, 49)]).max(axis=0)
        b, g, r = (px[:, i].astype(int) for i in range(3))
        ok = ((g > r + 30) & (b > r + 30), (b > g + 30) & (b > r), (r > b + 20) & (g > b + 20),
              (r > g + 30) & (b > g))[lane] & (px.max(axis=1) >= 85)
        if ok.mean() < 0.7:
            return False
        dark += np.median(part[y - 14:y + 15, x - 14:x + 15].max(axis=2)) < 110
    # Between the lanes it is dark: a colorful scene is not the game.
    gaps = [np.median(part[y - 300:y - 60, _x(i) + 88:_x(i) + 102].max(axis=2)) for i in range(3)]
    return dark >= 1 and max(gaps) < 130


def read_progress(part: np.ndarray) -> float | None:
    """How full the white progress bar under the lanes is."""
    y = PROGRESS[2] - PART[2]
    row = np.median(part[y - 3:y + 4, PROGRESS[0] - PART[0]:PROGRESS[1] - PART[0]].min(axis=2), axis=0) >= 150
    n = len(row)
    fill = int(np.argmin(row)) if not row.all() else n
    return None if row[min(n - 1, fill + 6):].mean() > 0.1 else fill / n


def find_notes(part: np.ndarray, lane: int) -> list[float]:
    """Heights (screen px at 1080p) of the notes in a lane, above its ring. A note is a bright ring with a
    half lit inside: bright on its left and right at the same height, lighter than the lane in between."""
    x = _x(lane)
    rows = part[:LAST_Y - PART[2] + 30]
    left, right = rows[:, x - RING_R - 3:x - RING_R + 4], rows[:, x + RING_R - 3:x + RING_R + 4]
    sides = np.minimum(left.max(axis=(1, 2)), right.max(axis=(1, 2))).astype(int)
    inside = np.median(rows[:, x - 26:x + 27:4].max(axis=2), axis=1)
    on = (sides >= 130) & (inside >= 58) & (sides >= inside + 25)
    on = cv2.morphologyEx(on.astype(np.uint8)[:, None], cv2.MORPH_CLOSE, np.ones((7, 1), np.uint8)).ravel()
    edge = np.flatnonzero(np.diff(np.concatenate([[0], on, [0]])))
    out = []
    for a, b in zip(edge[::2], edge[1::2]):
        y = (a + b - 1) / 2 + PART[2]
        if 14 <= b - a <= 62 and TOP_Y + 20 <= y <= LAST_Y:
            out.append(float(y))
    return out


@dataclass
class Note:
    lane: int
    y: float                     # where it is now, seen or worked out
    at: float
    seen: int = 1
    pressed: bool = False
    trail: list = field(default_factory=list)    # (time, y) as seen


@dataclass(frozen=True)
class Hit:
    lane: int
    wait: float                  # seconds after the frame was grabbed


class Player:
    """Follows every note and says when each lane's key must go down."""

    def __init__(self, lead: float = LEAD_S):
        self.lead = lead
        self.speed: float | None = None          # px per second, the same for all notes
        self.notes: list[Note] = []
        self.hits = 0
        self._last: float | None = None

    def update(self, now: float, part: np.ndarray, frame_s: float) -> list[Hit]:
        dt = 0.0 if self._last is None else now - self._last
        self._last = now
        found = [(lane, y) for lane in range(4) for y in find_notes(part, lane)]
        self._measure(now, dt, found)
        v = self.speed or 0.0
        for n in self.notes:                     # carried on by the common speed, then put right by what is seen
            n.y += v * (now - n.at)
            n.at = now
        for lane, y in found:
            reach = 45 if self.speed is not None else 110
            near = [n for n in self.notes if n.lane == lane and abs(n.y - y) <= reach
                    and (not n.trail or n.trail[-1][0] < now)]
            if near:
                n = min(near, key=lambda n: abs(n.y - y))
                n.y, n.seen = y, n.seen + 1
                n.trail = [p for p in n.trail if now - p[0] <= 0.13] + [(now, y)]
            else:
                self.notes.append(Note(lane, y, now, trail=[(now, y)]))
        hits, keep = [], []
        for n in self.notes:
            if n.trail[-1][0] < now and n.y < LAST_Y - 25 and now - n.trail[-1][0] > 0.12:
                continue                         # gone long before its ring: it wasn't a note
            if n.y > RING_Y + 60:
                continue
            if n.seen >= 3 and v >= SPEEDS[0]:
                wait = (RING_Y - n.y) / v - self.lead
                if wait <= frame_s:
                    if not n.pressed:            # kept until it is past, or it would be found anew
                        hits.append(Hit(n.lane, max(0.0, wait)))
                        self.hits += 1
                    n.pressed = True
            keep.append(n)
        self.notes = keep
        return hits

    def _measure(self, now: float, dt: float, found: list[tuple[int, float]]) -> None:
        """The notes' speed, from how far each one moved over the last few frames."""
        speeds = []
        for n in self.notes:
            old = next((p for p in n.trail if now - p[0] <= 0.12), None)
            if old is None or now - old[0] < 0.015:
                continue
            guess = n.y + (self.speed or 750.0) * dt
            ys = [y for lane, y in found if lane == n.lane and abs(y - guess) <= (45 if self.speed else 110)
                  or lane == n.lane and abs(y - n.trail[-1][1]) <= 3]
            if ys:
                y = min(ys, key=lambda y: abs(y - guess))
                speeds.append((y - old[1]) / (now - old[0]))
        speeds = [s for s in speeds if -20 <= s <= SPEEDS[1]]
        if speeds:
            new = max(0.0, float(np.median(speeds)))
            self.speed = new if self.speed is None or abs(new - self.speed) > 120 else \
                0.6 * self.speed + 0.4 * new

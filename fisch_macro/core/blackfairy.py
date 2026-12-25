"""The Black Fairy: its reel's see-through bar, and Soul Judgement, the knife it plays above the reel.

Every 5 to 8 seconds (official wiki) a big knife shows above the reel, with a Space key icon in a
diamond under it, and a thin upright line crosses the blade once, from either side, at a steady 335 px a
second (measured on videos of game versions 2.08 and 2.12). It reaches the hole in the middle of the
blade about 0.7 s after the knife shows and is on it for about 0.09 s. Pressing Space then gives +55%
progress and holds the fish still for 4 seconds; anywhere else on the blade gives +10%. The fish goes on
moving meanwhile, so reeling never stops for it.

Nothing is pressed unless both the Space icon and the blade are on screen in that very frame, and only
once per knife. All measures are px at 1920x1080, taken from real screenshots (Dec 24).
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field

import cv2
import numpy as np

from fisch_macro.core.vision import Track

log = logging.getLogger("fisch_macro")


def is_black_fairy(rod: str, profile: str = "") -> bool:
    """By the picked rod, or by the profile's name (the picked rod is often left on another)."""
    return any("black fairy" in (n or "").lower() for n in (rod, profile))


# ------------------------------------------------------------------ the bar
# The bar is dark glass over a dark guitar neck. What stands out is its frame: a thin light line along
# its top, and a lighter strip with a sharp outer edge at each end. Rows and columns are the ones of
# reeldesign's strip (the track is rows 110-140, columns 70-845).
TOP_ROWS = range(101, 111)         # it is at row 105: some play for a window that isn't exactly 16:9
END_ROWS = (115, 136)
LINE_ON = 22             # the top line is this much brighter than 3 px above and below it
END_STEP = 22            # ... and an end this much brighter than what is just outside it
COVER_MIN = 0.72         # share of a bar's length its top line must show on
BAR_W = (60, 740)


def find_bar(strip: np.ndarray, x0: int, x1: int) -> tuple[int, int] | None:
    """(left, right) of the bar in the strip, between columns x0 and x1, or None."""
    light = strip.max(axis=2).astype(np.float32)
    band = np.median(light[END_ROWS[0]:END_ROWS[1]], axis=0)
    # How much brighter columns x..x+2 are than x-4..x-2: the column between may be a soft edge.
    pad = np.pad(band, 4, mode="edge")
    n = len(band)
    three = np.convolve(pad, np.ones(3) / 3, mode="valid")          # three[i]: mean of band[i-4 .. i-2]
    before, after = three[:n], three[4:4 + n]
    rise, fall = after - before, before - after
    margin = 8                                                       # the bar's ends may sit just past the track's
    lefts = _peaks(rise, x0 - margin, x1)
    rights = _peaks(fall, x0, x1 + margin)
    best = None
    for r in TOP_ROWS:
        on = np.max([light[y] - np.maximum(light[y - 3], light[y + 3]) for y in (r, r + 1)], axis=0) >= LINE_ON
        total = np.concatenate([[0], np.cumsum(on)])
        for a in lefts:
            for z in rights:
                w = z - a
                if not BAR_W[0] <= w <= BAR_W[1]:
                    continue
                inside = total[z] - total[a]
                if inside < COVER_MIN * w:
                    continue
                around = total[min(n, z + 40)] - total[min(n, z + 4)] + total[max(0, a - 4)] - total[max(0, a - 40)]
                score = 2 * inside - w - 2 * around + 0.3 * min(rise[a], 80) + 0.3 * min(fall[z], 80)
                if best is None or score > best[0]:
                    best = (score, a, z)
    return None if best is None else (int(best[1]), int(best[2]))


def _peaks(step: np.ndarray, lo: int, hi: int) -> list[int]:
    lo, hi = max(3, lo), min(len(step) - 3, hi)
    return [x for x in range(lo, hi) if step[x] >= END_STEP and step[x] == step[x - 3:x + 4].max()]


# ------------------------------------------------------------------ Soul Judgement (the knife)
KNIFE_ABOVE = 380        # px above the track the knife and everything around it reaches
ICON_UP = 189            # the Space icon's middle is this far above the track's top, on the reel's middle
ICON_PLAY = 14
ICON_W, ICON_H = (40, 58), (10, 19)
WHITE = 190              # every channel of the icon's white key is at least this
LINE_UP = (120, 72)      # rows above the icon's middle: the blade between its light back and its light edge
BACK_UP = (131, 121)     # ... and the lower part of its light back, above the holes
EDGE_AT = 103            # the blade ends this far right of the icon, where the dark handle starts
EDGE_STEP = 30
CENTER_HALF = 14         # the hole is straight above the icon and reaches this far to each side
SPAN = (-245, 112)       # columns the line can be in, from the icon's middle
LINE_SURE = 10.0
LINE_CLEAR = 4.0         # the best place must beat any other by this much brightness


@dataclass(frozen=True)
class Knife:
    """The knife in one frame, in px at 1080p."""
    line: float | None       # the thin line, from the middle of the hole (left is negative)


def cut(img: np.ndarray, track: Track, scale: float) -> np.ndarray | None:
    """The part of `img` above the reel where the knife shows, at 1080p size, or None if it is cut off."""
    x = (track.left + track.right) / 2
    x0, x1 = int(round(x - 270 * scale)), int(round(x + 270 * scale))
    y0, y1 = int(round(track.top - 340 * scale)), int(round(track.top - 140 * scale))
    if x0 < 0 or y0 < 0 or x1 > img.shape[1] or y1 > img.shape[0] or y1 - y0 < 20:
        return None
    part = img[y0:y1, x0:x1, :3]
    if part.shape[:2] == (200, 540):
        return part
    return cv2.resize(part, (540, 200), interpolation=cv2.INTER_AREA if scale > 1 else cv2.INTER_LINEAR)


def without_knife(img: np.ndarray, track: Track, scale: float) -> np.ndarray:
    """A copy with the knife's place blacked out, for whatever watches the space above the reel."""
    x = (track.left + track.right) / 2
    out = img.copy()
    out[max(0, int(track.top - KNIFE_ABOVE * scale)):max(0, int(track.top - 140 * scale)),
        max(0, int(x - 270 * scale)):int(x + 270 * scale)] = 0
    return out


def _find_icon(part: np.ndarray) -> tuple[int, int] | None:
    """Middle of the white Space key in its dark diamond: a wide white block with a dark dash in it."""
    x0, y0 = 270 - 29 - ICON_PLAY, 340 - ICON_UP - 10 - ICON_PLAY
    box = part[y0:y0 + 20 + 2 * ICON_PLAY, x0:x0 + 58 + 2 * ICON_PLAY]
    white = (box.min(axis=2) >= WHITE).astype(np.uint8)
    n, _labels, stats, _c = cv2.connectedComponentsWithStats(white, connectivity=8)
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        if not (ICON_W[0] <= w <= ICON_W[1] and ICON_H[0] <= h <= ICON_H[1] and area >= 0.62 * w * h):
            continue
        cx, cy = x0 + x + w // 2, y0 + y + h // 2
        key = part[y0 + y:y0 + y + h // 2, cx - 6:cx + 7].max(axis=2)
        above = part[y0 + y - 8:y0 + y - 3, cx - 12:cx + 13].max(axis=2)
        below = part[y0 + y + h + 3:y0 + y + h + 8, cx - 12:cx + 13].max(axis=2)
        if key.min() < 150 and np.median(above) < 110 and np.median(below) < 110:
            return cx, cy
    return None


def find_knife(img: np.ndarray, track: Track, scale: float = 1.0) -> Knife | None:
    """The knife above the reel, or None when the Space icon or the blade isn't there."""
    part = cut(img, track, scale)
    icon = None if part is None else _find_icon(part)
    if icon is None:
        return None
    cx, cy = icon
    y0, y1 = cy - LINE_UP[0], cy - LINE_UP[1]
    if y0 < 0:
        return None
    light = part[y0:y1].max(axis=2).astype(np.float32)
    back = part[max(0, cy - BACK_UP[0]):cy - BACK_UP[1]].max(axis=2).astype(np.float32)
    blade, handle = light[:, cx + EDGE_AT - 35:cx + EDGE_AT - 5], light[:, cx + EDGE_AT + 6:cx + EDGE_AT + 14]
    if np.median(blade) - np.median(handle) < EDGE_STEP:
        return None
    return Knife(_find_line(light, back, cx, max(0, cx + SPAN[0]), min(light.shape[1], cx + SPAN[1])))


def _line_score(light: np.ndarray, share: float) -> np.ndarray:
    """How much each column looks like the middle of the line: how much darker its core is than the rims,
    on all but `share` percent of the rows."""
    pad = 9
    p = np.pad(light, ((0, 0), (pad, pad)), mode="edge")
    n = light.shape[1]

    def at(k):
        return p[:, pad + k:pad + k + n]
    core = sum(at(k) for k in range(-2, 3)) / 5
    score = np.zeros(n, np.float32)
    for h in (4, 5, 6, 7):
        rim = np.minimum(np.maximum(at(-h), at(-h - 1)), np.maximum(at(h), at(h + 1)))
        score = np.maximum(score, np.percentile(np.minimum(rim - core, 40), share, axis=0))
    return score


def _find_line(light: np.ndarray, back: np.ndarray, hole: int, x0: int, x1: int) -> float | None:
    """The thin line from the hole's middle: a black core 5 px wide with a lighter rim on both sides, over
    the blade's whole height. The rim is drawn on top of the hole too; the holes themselves are wider or
    lower than that. The slit left between the line and the hole's edge can look the same, but the line
    also crosses the blade's light back above the hole."""
    n = light.shape[1]
    score = _line_score(light, 35)
    score = np.where(score >= LINE_SURE, score + _line_score(back, 50), 0)
    score[:x0] = score[x1:] = 0
    i = int(np.argmax(score))
    rest = score.copy()
    rest[max(0, i - 12):i + 13] = 0
    if score[i] < LINE_SURE or score[i] < rest.max() + LINE_CLEAR:
        return None
    near = np.arange(max(0, i - 3), min(n, i + 4))
    w = np.maximum(score[near] - 0.6 * score[i], 0)
    return float((near * w).sum() / w.sum() - hole)


# ------------------------------------------------------------------ when to press
PRESS_LEAD_S = 0.04      # from seeing a frame to the game acting on a key press after it. A guess, but the
#                          line is on the hole from 0.045 s before its middle to 0.045 s after it, so anything
#                          from 0 to 0.08 s hits. The log says where the line was at every press.
TRAIL_S = 0.15           # the line's speed is measured over this long
GONE_S = 0.35            # no knife for this long: the next one is a new one
STILL = 40.0             # px per second: slower than this the line is standing
SURE_MOVE = 15.0         # px the line must have moved before it counts as past the hole
GAIN_AFTER_S = 0.7       # the progress a press gave is read this long after it
CENTER_GAIN = 0.35       # +55% for the middle, +10% elsewhere: in between, whatever the reel adds itself


@dataclass
class SoulJudgement:
    """Follows the line across each knife and says when to press Space: once per knife."""
    lead: float = PRESS_LEAD_S
    shown: int = 0
    pressed: int = 0
    centers: int = 0
    _trail: list = field(default_factory=list)       # (time, line) of this knife's last frames
    _seen_at: float | None = None
    _done: bool = False                              # pressed on this knife already
    _gain: tuple | None = None                       # (time, progress) of a press not judged yet

    def update(self, now: float, knife: Knife | None, frame_s: float) -> float | None:
        """now: when the frame was grabbed. Returns how many seconds after `now` to press, when that is
        before the next frame comes; None otherwise."""
        if knife is None:
            if self._seen_at is not None and now - self._seen_at > GONE_S:
                self._seen_at, self._trail, self._done = None, [], False
            return None
        if self._seen_at is None or now - self._seen_at > GONE_S:
            self.shown += 1
            self._trail, self._done = [], False
        self._seen_at = now
        if self._done or knife.line is None:
            return None
        self._trail = [(t, x) for t, x in self._trail if now - t <= TRAIL_S] + [(now, knife.line)]
        # The next frame comes as late as the last ones did: on a slow computer, or while something else is
        # working, waiting for a frame that should come sooner lets the line run past the hole.
        times = [t for t, _ in self._trail]
        frame_s = max([frame_s] + [b - a for a, b in zip(times, times[1:])])
        wait = self._wait(now)
        if wait is None or wait > frame_s:
            return None
        self._done = True
        self.pressed += 1
        return max(0.0, wait)

    def speed(self) -> float | None:
        """px per second, over the frames since the line last turned around."""
        run = self._trail[-1:]
        for a in reversed(self._trail[:-1]):
            step = run[0][1] - a[1]
            if len(run) > 1 and step * (run[-1][1] - run[0][1]) < 0 and abs(step) > 1.5:
                break
            run.insert(0, a)
        if len(run) < 2 or run[-1][0] - run[0][0] < 1e-3:
            return None
        t = np.array([r[0] for r in run]) - run[0][0]
        x = np.array([r[1] for r in run])
        t = t - t.mean()
        return float((t * x).sum() / (t * t).sum())

    def _wait(self, now: float) -> float | None:
        """Seconds until the key must go down for the line to be on the hole, or None: not known yet."""
        v = self.speed()
        if v is None:
            return None
        x = self._trail[-1][1]
        if abs(v) < STILL:           # standing, or not really followed
            return 0.0 if abs(x) <= CENTER_HALF / 2 and len(self._trail) >= 3 else None
        wait = -x / v - self.lead
        if wait >= 0:
            return wait
        # Late, or past the hole already (it was not seen in time): the line never comes back, and a
        # press anywhere on the blade still gives +10%. Only when that is sure: over the first frames a
        # pixel of misreading can turn the direction around.
        moved = self._trail[-1][1] - self._trail[0][1]
        sure = len(self._trail) >= 4 and abs(moved) >= SURE_MOVE and moved * v > 0
        return 0.0 if sure or abs(x + v * self.lead) <= 0.7 * CENTER_HALF else None

    # -- what a press gave (for the log)
    def note_press(self, now: float, progress: float | None) -> None:
        v = self.speed()
        log.debug("Soul Judgement: pressing Space, the line %.0f px from the middle at %.0f px/s, progress %s",
                  self._trail[-1][1], v or 0.0, "?" if progress is None else f"{progress * 100:.0f}%")
        self._gain = None if progress is None else (now, progress)

    def note_progress(self, now: float, progress: float | None) -> None:
        if self._gain is None or progress is None or now - self._gain[0] < GAIN_AFTER_S:
            return
        gain, self._gain = progress - self._gain[1], None
        center = gain >= CENTER_GAIN or progress >= 0.99
        self.centers += center
        log.debug("Soul Judgement: progress went up %.0f%% after the press (%s)", gain * 100,
                  "the middle" if center else "not the middle")

    def summary(self) -> str:
        return f"{self.shown} shown, {self.pressed} pressed, {self.centers} seen to hit the middle"


class Presser:
    """Presses Space at the exact moment on its own thread, so steering never waits for it. The input's
    guard is asked at that moment: nothing is sent once the macro stops, pauses or Roblox loses focus."""

    def __init__(self, tap):
        self._tap = tap
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None

    def press_in(self, seconds: float) -> None:
        self._thread = threading.Thread(target=self._run, args=(seconds,), name="soul-judgement", daemon=True)
        self._thread.start()

    def _run(self, seconds: float) -> None:
        if seconds > 0 and self._cancel.wait(seconds):
            return
        if not self._cancel.is_set():
            self._tap("space")

    def close(self) -> None:
        """The reel is over: a press still waiting is dropped, one under way lets go of its key first."""
        self._cancel.set()
        if self._thread is not None:
            self._thread.join(0.2)

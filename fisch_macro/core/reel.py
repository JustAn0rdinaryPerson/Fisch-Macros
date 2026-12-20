"""Steers your bar in the reel minigame.

Holding the mouse pushes the bar right, letting go lets it drift left. Each
frame the controller turns "how far is the fish from the bar's center" into
a hold amount between 0 and 1, and `Pwm` turns that into hold or release for
the frame, so an amount of 0.3 holds for about 3 frames in 10.
"""
from __future__ import annotations

import math


class ReelController:
    def __init__(self, kind: str = "proportional", sensitivity: float = 0.5,
                 prediction: float = 0.2, dead_zone_px: float = 8, scale: float = 1.0):
        self.kind = kind
        self.sensitivity = sensitivity
        self.prediction = prediction
        self.dead_zone = dead_zone_px * scale
        self._last_error: float | None = None
        self._last_bar: float | None = None

    def reset(self) -> None:
        self._last_error = None
        self._last_bar = None

    def update(self, error: float, bar_width: float, dt: float, bar_center: float | None = None) -> float:
        """error: fish x minus bar center, in pixels. Returns how much to hold, 0 to 1."""
        dt = max(dt, 1e-3)
        d_error = 0.0 if self._last_error is None else (error - self._last_error) / dt
        bar_speed = 0.0 if (self._last_bar is None or bar_center is None) else (bar_center - self._last_bar) / dt
        self._last_error = error
        self._last_bar = bar_center
        half = max(bar_width / 2, 1.0)

        if self.kind == "simple":
            if error > self.dead_zone:
                return 1.0
            if error < -self.dead_zone:
                return 0.0
            return 0.5

        if self.kind == "pd":
            # Look ahead by where the fish is heading, and brake when the bar is already moving fast.
            lookahead = 0.25 * self.prediction
            error = error + d_error * lookahead - bar_speed * lookahead * 0.5
        if abs(error) <= self.dead_zone:
            return 0.5
        return max(0.0, min(1.0, 0.5 + self.sensitivity * error / half))


class Pwm:
    """Turns a hold amount into hold or release for each frame."""

    def __init__(self):
        self._acc = 0.0

    def step(self, amount: float) -> bool:
        if amount >= 0.98:
            self._acc = 0.0
            return True
        if amount <= 0.02:
            self._acc = 0.0
            return False
        self._acc += amount
        if self._acc >= 1.0:
            self._acc -= 1.0
            return True
        return False


# ------------------------------------------------------------------ smart (physics) controller
DEFAULT_PUSH = 2.2      # how fast holding speeds the bar up to the right, track widths per second squared
DEFAULT_FALL = 2.2      # how fast letting go speeds it up to the left
PUSH_RANGE = (0.3, 12.0)
WALL = 0.004           # how close to an end of the track (in track widths) counts as pinned there


class BarModel:
    """Learns how your rod's bar moves while you fish: how hard holding pushes it right and how
    hard letting go pulls it left. Every rod (and enchant) feels different, so the numbers are
    measured live from the bar itself and kept per rod. Positions are in track widths, so the
    numbers work at any screen size."""

    def __init__(self, push: float = DEFAULT_PUSH, fall: float = DEFAULT_FALL):
        self.push = push
        self.fall = fall
        self.samples = 0
        self._run: list[tuple[float, float]] = []     # (time, bar center) while the button stays the same
        self._run_held: bool | None = None

    def forget_run(self) -> None:
        """Drops the stretch being measured without learning from it (a boss attack moved the bar)."""
        self._run = []
        self._run_held = None

    def observe(self, t: float, center: float, held: bool, at_wall: bool) -> None:
        """center: bar center in track widths. held: the button state since the last frame."""
        if at_wall or held != self._run_held:
            self._fit()
            self._run = []
            self._run_held = None if at_wall else held
        if not at_wall:
            self._run.append((t, center))
            if len(self._run) >= 10:            # long run: learn from it now, keep going
                self._fit()
                self._run = self._run[-3:]

    def _fit(self) -> None:
        """Fits position = a + b t + c t^2 over one stretch of holding (or not) and learns 2c."""
        run = self._run
        if len(run) < 5 or self._run_held is None:
            return
        t0 = run[0][0]
        ts = [t - t0 for t, _ in run]
        if ts[-1] < 0.06:
            return
        acc = 2 * _quad_coef(ts, [c for _, c in run])
        if acc is None:
            return
        if self._run_held and acc > 0:
            self.push = _blend(self.push, acc)
        elif not self._run_held and acc < 0:
            self.fall = _blend(self.fall, -acc)
        else:
            return
        self.samples += 1


def _blend(old: float, new: float) -> float:
    new = max(PUSH_RANGE[0], min(PUSH_RANGE[1], new))
    return 0.7 * old + 0.3 * new


def _quad_coef(ts: list[float], ys: list[float]) -> float | None:
    """Least squares c in y = a + b t + c t^2."""
    n = len(ts)
    s = [sum(t ** k for t in ts) for k in range(5)]
    sy = [sum(y * t ** k for t, y in zip(ts, ys)) for k in range(3)]
    m = [[s[0], s[1], s[2]], [s[1], s[2], s[3]], [s[2], s[3], s[4]]]
    det = _det3(m)
    if abs(det) < 1e-12 or n < 3:
        return None
    mc = [row[:] for row in m]
    for i in range(3):
        mc[i][2] = sy[i]
    return _det3(mc) / det


def _det3(m: list[list[float]]) -> float:
    return (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
            - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
            + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))


class SmartController:
    """Keeps your bar centered on the fish without spam clicking.

    It knows how fast the bar can speed up and slow down (BarModel), so it works out the fastest
    speed at which the bar can still stop right on the fish, holds while the bar is slower than
    that, and lets go while it is faster. On the fish it only taps enough to hover. Everything is
    in track widths, so the same values work on any screen size.

    gain: how close to the fastest safe speed it goes (lower is calmer).
    lookahead: seconds to aim ahead of where the fish is heading.
    dead_zone: how far off center (in bar half-widths) still counts as centered."""

    def __init__(self, model: BarModel | None = None, gain: float = 0.8, lookahead: float = 0.12,
                 dead_zone: float = 0.15, latency: float = 0.05):
        self.model = model or BarModel()
        self.gain = gain
        self.lookahead = lookahead
        self.dead_zone = dead_zone
        self.latency = latency
        self.held = False
        self.learn = True         # off while a boss attack has hold of the bar: nothing to learn from it
        self._hist: list[tuple[float, float, float]] = []   # (time, bar center, fish)

    def reset(self) -> None:
        self.held = False
        self._hist = []

    def _speeds(self) -> tuple[float, float]:
        """(bar speed, fish speed) from a short straight-line fit over the last frames."""
        h = self._hist[-5:]
        if len(h) < 2:
            return 0.0, 0.0
        t0 = h[0][0]
        ts = [t - t0 for t, _, _ in h]
        mt = sum(ts) / len(ts)
        den = sum((t - mt) ** 2 for t in ts) or 1e-9

        def slope(vals):
            mv = sum(vals) / len(vals)
            return sum((t - mt) * (v - mv) for t, v in zip(ts, vals)) / den
        return slope([b for _, b, _ in h]), slope([f for _, _, f in h])

    def update(self, now: float, fish: float, bar_left: float, bar_right: float) -> bool:
        """All positions in track widths (0 = left end, 1 = right end). Returns: hold the button?"""
        center = (bar_left + bar_right) / 2
        half = max(0.01, (bar_right - bar_left) / 2)
        at_wall = bar_left <= WALL or bar_right >= 1 - WALL
        if self.learn:
            self.model.observe(now, center, self.held, at_wall)
        else:
            self.model.forget_run()
        self._hist.append((now, center, fish))
        if len(self._hist) > 12:
            self._hist = self._hist[-12:]
        v, fish_v = self._speeds()
        # Where both will be when this press takes effect, and where the fish is heading.
        x = center + v * self.latency
        target = fish + fish_v * (self.latency + self.lookahead)
        dz = self.dead_zone * half
        # Fish (nearly) at an end of the track: a bar resting against that end covers it, and the end
        # holds the bar still for free. So lean into the end instead of hovering just off it, which
        # costs a click every few frames.
        if target <= half + dz:
            self.held = False
            return False
        if target >= 1 - half - dz:
            self.held = True
            return True
        e = target - x
        if abs(e) <= dz:
            want = 0.0                                      # centered: hover (cancel the drift)
        elif e > 0:
            want = self.gain * math.sqrt(2 * self.model.fall * (e - dz))
        else:
            want = -self.gain * math.sqrt(2 * self.model.push * (-e - dz))
        # Hold while slower than wanted (to the right), let go while faster. A small band stops
        # flicking on every frame when the speed is about right.
        band = 0.02 if abs(e) <= dz else 0.0
        if v < want - band:
            self.held = True
        elif v > want + band:
            self.held = False
        return self.held


# ------------------------------------------------------------------ rod quirks and the finish
FINISH_FILL = 0.99       # progress this full counts as caught: stop pressing and let the reel close
FINISH_FRAMES = 2        # ... once it reads that full this many frames in a row (one misread is not enough)
NEAR_FULL = 0.9         # an unreadable (solid) bar right after this much fill counts as full
FLIP_AT = {"dreambreaker": 0.40}   # rods whose controls flip once progress passes this much


def flip_point(rod_name: str) -> float | None:
    """Progress past which this rod's controls are reversed (hold moves the bar left), or None."""
    name = (rod_name or "").strip().lower()
    for key, at in FLIP_AT.items():
        if key in name:
            return at
    return None


class FinishLine:
    """Notices when the catch is all but done, so the macro can stop pressing for the last moment."""

    def __init__(self, fill: float = FINISH_FILL, frames: int = FINISH_FRAMES):
        self.fill, self.frames = fill, frames
        self._run = 0
        self._last: float | None = None
        self.done = False

    def update(self, progress: float | None) -> bool:
        """progress: this frame's fill, or None when it could not be read. A finished bar turns solid
        and reads as None, so None counts as full only right after a nearly full reading."""
        if progress is None:
            if self._last is None or self._last < NEAR_FULL:
                return self.done                 # unread mid-reel: neither counts nor resets
            progress = 1.0
        else:
            self._last = progress
        self._run = self._run + 1 if progress >= self.fill else 0
        if self._run >= self.frames:
            self.done = True
        elif progress < self.fill - 0.04:
            self.done = False                    # it slipped back (the fish got out): play on
        return self.done


class GlitchFilter:
    """Skips single frames where an effect drawn over the reel (Castbound's slash) makes the fish or
    the bar jump further than the game ever moves them between two frames. At most `limit` frames
    in a row are skipped, so a real change always gets through. (Castbound's bar also changes size
    when the fish gets out, so only positions are checked, not sizes.)"""

    def __init__(self, jump: float = 0.25, limit: int = 2):
        self.jump, self.limit = jump, limit
        self._last: tuple[float, float] | None = None
        self._skipped = 0
        self.skipped_total = 0

    def ok(self, fish: float, bar_left: float, bar_right: float) -> bool:
        """Positions in track widths. False: ignore this frame."""
        center = (bar_left + bar_right) / 2
        odd = self._last is not None and (abs(fish - self._last[0]) > self.jump
                                          or abs(center - self._last[1]) > self.jump)
        if odd and self._skipped < self.limit:
            self._skipped += 1
            self.skipped_total += 1
            return False
        self._skipped = 0
        self._last = (fish, center)
        return True

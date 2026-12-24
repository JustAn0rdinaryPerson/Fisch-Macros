"""Steers your bar in the reel minigame.

Holding the mouse pushes the bar right, letting go lets it drift left. Each
frame the controller turns "how far is the fish from the bar's center" into
a hold amount between 0 and 1, and `Pwm` turns that into hold or release for
the frame, so an amount of 0.3 holds for about 3 frames in 10.
"""
from __future__ import annotations

import math

import numpy as np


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


# ------------------------------------------------------------------ rods played in a rhythm (Requiem)
RHYTHM_RODS = ("requiem",)
RHYTHM_LIMIT_S = 0.25    # a press or release this soon after the last one snaps the reel (players' number)
RHYTHM_BEAT_S = 0.30     # so never change the button sooner than this: 200 beats a minute
RHYTHM_SLOW_S = 0.40     # ... or this, on a fish that locks the progress speed (it raises the limit)
RHYTHM_SURE_S = 0.8      # fish in the bar this long before the fill rate tells which kind of fish it is
RHYTHM_NORMAL_RATE = 0.18   # fill per second at the slow beat: locked fish stay near 0.12, others pass 0.2
OVERDUE = 0.06           # how much a late beat counts against keeping the bar centered
_PLAN_STEP = 0.05
_PLAN_WAITS = np.array([0.0, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.6])
_PLAN_EXTRA = np.array([0.0, 0.05, 0.1, 0.2, 0.35])


def rhythm_rod(rod_name: str) -> bool:
    """The Requiem: every press and every release with the fish in the bar adds progress (+5%, or +2%
    on a fish that locks the progress speed), and changing the button too fast snaps the reel."""
    name = (rod_name or "").strip().lower()
    return any(key in name for key in RHYTHM_RODS)


class RhythmController(SmartController):
    """Keeps the fish in the bar with a steady press, release, press, release.

    The button never changes sooner than `beat` seconds after its last change. When a beat is due, it
    plays out changing now, or a little later, with the bar's learned push and fall, and picks what
    keeps the fish nearest the middle of the bar. So it steers by letting some beats run longer, and
    keeps the rhythm going while the bar is on the fish.

    Every reel starts at the slow beat: a fish that locks the progress speed needs it, and which kind
    of fish it is only shows in how fast the progress fills."""

    def __init__(self, model: BarModel | None = None, **kw):
        super().__init__(model, **kw)
        self.beat = RHYTHM_SLOW_S
        self._inside_s = self._gained = 0.0
        self._last_fill: tuple[float, float] | None = None

    def note_progress(self, now: float, progress: float | None, inside: bool) -> bool:
        """Call each frame with the fill read. True once, when the fish turns out to be an ordinary
        one and the beat goes up to normal speed."""
        last, self._last_fill = self._last_fill, None
        if progress is None or not inside:
            return False
        self._last_fill = (now, progress)
        if last is None or self.beat == RHYTHM_BEAT_S:
            return False
        dt, gain = now - last[0], progress - last[1]
        if dt > 0.2 or not -0.02 <= gain <= 0.12:
            return False                                # a gap or a misread, not the rhythm
        self._inside_s += dt
        self._gained += gain
        if self._inside_s < RHYTHM_SURE_S:
            return False
        if self._gained / self._inside_s >= RHYTHM_NORMAL_RATE:
            self.beat = RHYTHM_BEAT_S
            return True
        self._inside_s /= 2                             # keep watching, the latest frames count most
        self._gained /= 2
        return False

    def beat_step(self, now: float, fish: float, bar_left: float, bar_right: float,
                  held: bool, since: float) -> bool:
        """Like update(), given whether the button is really down and how long ago it last changed."""
        center = (bar_left + bar_right) / 2
        half = max(0.01, (bar_right - bar_left) / 2)
        at_wall = bar_left <= WALL or bar_right >= 1 - WALL
        if self.learn:
            self.model.observe(now, center, held, at_wall)
        else:
            self.model.forget_run()
        self.held = held
        self._hist = (self._hist + [(now, center, fish)])[-12:]
        if since < self.beat:
            return held
        v, fish_v = self._speeds()
        push = self.model.push if held else -self.model.fall
        x = center + v * self.latency + push * self.latency ** 2 / 2        # when a change now takes effect
        v += push * self.latency
        self.held = held != (self._best_wait(x, v, half, fish, fish_v, held, since - self.beat) == 0.0)
        return self.held

    def _best_wait(self, x0: float, v0: float, half: float, fish: float, fish_v: float, held: bool,
                   late: float) -> float:
        """Seconds to wait before the next change, now `late` seconds overdue. Each plan is three stretches with a change after
        each; the best one strays least from the fish."""
        wait, second, third = (g.ravel() for g in np.meshgrid(
            _PLAN_WAITS, self.beat + _PLAN_EXTRA, self.beat + _PLAN_EXTRA, indexing="ij"))
        ends = np.stack([wait, wait + second, wait + second + third])
        x, v = np.full(wait.shape, x0), np.full(wait.shape, v0)
        cost = OVERDUE * (late + wait) ** 2             # the longer overdue, the more waiting costs
        dt = _PLAN_STEP
        for i in range(round((2 * self.beat + 0.6) / dt)):      # every plan is judged over the same time
            t = i * dt
            pushing = held != ((t >= ends - 1e-9).sum(axis=0) % 2 == 1)
            acc = np.where(pushing, self.model.push, -self.model.fall)
            x = x + v * dt + acc * dt * dt / 2
            v = v + acc * dt
            hit = (x < half) | (x > 1 - half)
            x = np.clip(x, min(half, 0.5), max(1 - half, 0.5))
            v = np.where(hit, 0.0, v)
            # The fish is taken to keep its way only for a moment: it turns often.
            aim = min(1.0, max(0.0, fish + fish_v * min(t + dt + self.latency, 0.25)))
            # An end of the track keeps the bar from centering on a fish there: that costs nothing extra.
            near = min(1 - half, max(half, aim))
            cost += (((near - x) / half) ** 2 + 4.0 * (np.abs(aim - x) > 0.9 * half)) * dt
        return float(wait[int(np.argmin(cost))])


# ------------------------------------------------------------------ the Jinglestar's bell
BELL_RODS = ("jinglestar",)
BELL_BEATS = np.array([0.20, 0.24, 0.28, 0.32, 0.36])   # seconds from press to press that count as good timing:
#                          0.13 to 0.42 s did in a video, 0.10 s didn't, and over 0.65 s starts the count again
BELL_HOLDS = np.array([0.05, 0.08, 0.11, 0.14, 0.17, 0.21, 0.25, 0.30])
BELL_MIN_S = 0.04        # a press or a pause shorter than this may be missed by the game
BELL_LATE_S = 0.42       # later than this the count is lost anyway
BELL_BREAK = 0.10        # how much losing the count weighs against keeping the fish in the bar


def bell_rod(rod_name: str) -> bool:
    """The Jinglestar: every press rings a bell, and ten in a row with good timing give +20%."""
    name = (rod_name or "").strip().lower()
    return any(key in name for key in BELL_RODS)


class BellController(SmartController):
    """Presses at an even pace all the time and steers by how long each press is held.

    Every frame it plays out the rest of this press and the next one with the bar's learned push and fall,
    and picks what keeps the fish nearest the middle. Only a fish that would get away breaks the pace."""

    def __init__(self, model: BarModel | None = None, **kw):
        super().__init__(model, **kw)
        self._pressed_at: float | None = None
        self.gaps: list[float] = []                 # seconds between presses, for the log

    def beat_step(self, now: float, fish: float, bar_left: float, bar_right: float,
                  held: bool, since: float) -> bool:
        """held: whether the button is really down; since: seconds since it last changed."""
        center = (bar_left + bar_right) / 2
        half = max(0.01, (bar_right - bar_left) / 2)
        if self.learn:
            self.model.observe(now, center, held, bar_left <= WALL or bar_right >= 1 - WALL)
        else:
            self.model.forget_run()
        self._hist = (self._hist + [(now, center, fish)])[-12:]
        if self._pressed_at is None or now - self._pressed_at > 1.0:
            phase = BELL_BEATS[-1]
        else:
            phase = now - self._pressed_at
        self.held = held
        if since < BELL_MIN_S:
            return held
        v, fish_v = self._speeds()
        push = self.model.push if held else -self.model.fall
        x = center + v * self.latency + push * self.latency ** 2 / 2
        change = self._plan(x, v + push * self.latency, half, fish, fish_v, held, phase) < 0.009
        if change and not held:
            if self._pressed_at is not None:
                self.gaps.append(now - self._pressed_at)
            self._pressed_at = now
        self.held = held != change
        return self.held

    def _plan(self, x0: float, v0: float, half: float, fish: float, fish_v: float, held: bool,
              phase: float) -> float:
        """Seconds until the button should change, `phase` seconds after the last press."""
        first = np.array([0.0, 0.02, 0.05, 0.08, 0.12, 0.17, 0.23, 0.30, 0.45])
        late = 0.0
        if held:                                    # let go after `a`, press again a beat after the last press
            a, beat, hold = (g.ravel() for g in np.meshgrid(first, BELL_BEATS, BELL_HOLDS, indexing="ij"))
            again = np.maximum(beat - phase, a + BELL_MIN_S)
            ends = np.stack([a, again, again + hold])
            late = np.maximum(0.0, again + phase - BELL_LATE_S) > 0
        else:                                       # press after `a`, hold, press again a beat later
            a, hold, beat = (g.ravel() for g in np.meshgrid(first, BELL_HOLDS, BELL_BEATS, indexing="ij"))
            hold = np.minimum(hold, beat - BELL_MIN_S)
            ends = np.stack([a, a + hold, a + beat])
            gap = a + phase
            late = (gap > BELL_LATE_S) | (gap < BELL_BEATS[0] - 0.005)
        cost = BELL_BREAK * late.astype(float)
        x, v = np.full(a.shape, x0), np.full(a.shape, v0)
        dt = 0.04
        for i in range(14):
            t = i * dt
            # A change part way through a step counts for its share of it.
            on = np.zeros(a.shape)
            edges = np.concatenate([np.zeros((1, a.size)), ends, np.full((1, a.size), 9.0)])
            for k in range(4):
                if held != (k % 2 == 1):
                    on += np.clip(np.minimum(edges[k + 1], t + dt) - np.maximum(edges[k], t), 0, dt) / dt
            acc = on * self.model.push - (1 - on) * self.model.fall
            x = x + v * dt + acc * dt * dt / 2
            v = v + acc * dt
            hit = (x < half) | (x > 1 - half)
            x = np.clip(x, min(half, 0.5), max(1 - half, 0.5))
            v = np.where(hit, 0.0, v)
            goal = min(1.0, max(0.0, fish + fish_v * min(t + dt + self.latency, 0.25)))
            near = min(1 - half, max(half, goal))
            cost = cost + (((near - x) / half) ** 2 + 4.0 * (np.abs(goal - x) > 0.9 * half)) * dt
        cost = cost + 0.02 * ((near - (x + 0.15 * v)) / half) ** 2      # not flung past it at the end
        return float(a[int(np.argmin(cost))])


# ------------------------------------------------------------------ rods that pay for a well timed release
CHARGE_RATE = 2.3        # how fast the meter fills until this hold's own speed is known, per second
CHARGE_AT = 0.90         # let go with it this full: 80 to 100% pays
CHARGE_LEAD_S = 0.04     # from the picture to the game acting on it (a guess, as skills.PRESS_LEAD_S)
CHARGE_VALUE = 20.0      # what 100% progress is worth against the cost of a fish out of the bar (CHARGE_OUT a second)
CHARGE_OUT = 9.0         # what a second with the fish out of the bar costs
CHARGE_LOST = 0.9        # a fish this many half bars off the middle is about to get out, or is out
CHARGE_LATER = 0.8       # what the next hold's release counts, against this one's
PIECE_SPARE_S = 0.06     # held this much longer than a piece takes, to be sure of it


class ChargeController(SmartController):
    """Steers by when to press and let go, so that as many releases as possible come at the moment that pays
    (Cupid's Bow, Maelstrom: the meter over 80% and the fish in the bar; Santa's Wishkeeper, Lemonade
    Serenade: after every full half second), without giving up the fish for one.

    Like the bell's, it plays out what the bar does for each choice and picks the best."""

    def __init__(self, model: BarModel | None = None, worth: float = 0.1, piece_s: float | None = None,
                 most: int = 5, **kw):
        super().__init__(model, **kw)
        self.worth, self.piece_s, self.most = worth, piece_s, most
        self._reads: list[tuple[float, float]] = []      # (seconds held, charge) of this hold
        self._light = False
        self.last: float | None = None                   # charge (or pieces) at the last release, for the log

    def note(self, charge: float | None, held: bool, since: float) -> None:
        """This frame's reading of the meter."""
        if not held or since < 0.02:
            self._reads, self._light = [], False
        elif charge is not None and charge > 0.02 and not self._light:
            if not self._reads and charge > 0.25 + 4.0 * since:
                self._light = True                       # full at once: not the meter, something light behind it
                return
            if not self._reads or charge <= self._reads[-1][1] + 0.15 + 5.0 * (since - self._reads[-1][0]):
                self._reads.append((since, charge))

    def _filling(self, since: float) -> tuple[float, float] | None:
        """(charge now, its speed), or None when the meter isn't read."""
        r = self._reads
        if len(r) < 2 or since - r[-1][0] > 0.12:
            return None
        if len(r) >= 3 and r[-1][1] < r[-3][1] - 0.03:
            return 1.1, 0.0                              # past the top already
        r = r[-6:]
        ts, cs = np.array([t for t, _ in r]), np.array([c for _, c in r])
        rate = float(np.polyfit(ts, cs, 1)[0]) if ts[-1] - ts[0] >= 0.03 else CHARGE_RATE
        rate = min(5.0, max(0.8, rate))
        return float(cs[-1] + rate * (since - ts[-1])), rate

    def _paid(self, charge: np.ndarray) -> np.ndarray:
        """How sure a release at this charge is to pay."""
        return np.interp(charge, [0.80, 0.86, 0.96, 1.04, 1.12], [0.0, 1.0, 1.0, 0.4, 0.0])

    def beat_step(self, now: float, fish: float, bar_left: float, bar_right: float,
                  held: bool, since: float) -> bool:
        """held: whether the button is really down; since: seconds since it last changed."""
        center = (bar_left + bar_right) / 2
        half = max(0.01, (bar_right - bar_left) / 2)
        self.held = held
        plain = super().update(now, fish, bar_left, bar_right)      # what steering alone would do
        self.held = held
        self.last = None
        if since < BELL_MIN_S:
            return held
        if abs(fish - center) > CHARGE_LOST * half:
            self.held = plain                                       # the fish first
            return plain
        v, fish_v = self._speeds()
        push = self.model.push if held else -self.model.fall
        x = center + v * self.latency + push * self.latency ** 2 / 2
        change = self._plan(x, v + push * self.latency, half, fish, fish_v, held, since) < 0.009
        if change and held:
            if self.piece_s:
                self.last = min(self.most, since // self.piece_s)
            else:
                at = self._filling(since)
                self.last = None if at is None else at[0]
        self.held = held != change
        return self.held

    def _plan(self, x0: float, v0: float, half: float, fish: float, fish_v: float, held: bool,
              since: float) -> float:
        """Seconds until the button should change."""
        first = np.array([0.0, 0.017, 0.035, 0.055, 0.08, 0.11, 0.15, 0.2, 0.27, 0.36, 0.48])
        gaps = np.array([0.05, 0.1, 0.16, 0.24, 0.34, 0.46, 0.6])
        filling = None
        if self.piece_s:
            whole = self.piece_s + PIECE_SPARE_S
            due = whole - since if held and since < whole else None
        else:
            whole = CHARGE_AT / CHARGE_RATE - CHARGE_LEAD_S
            filling = self._filling(since) if held else None
            due = (CHARGE_AT - filling[0]) / filling[1] - CHARGE_LEAD_S if filling and filling[1] else None
        if due is not None and due > 0:
            first = np.append(first, due)
        holds = np.append(np.array([0.05, 0.1, 0.17, 0.25, 0.35]), whole)
        if held:                                    # let go after `a`, press again after `gap`, hold
            a, gap, hold = (g.ravel() for g in np.meshgrid(first, gaps, holds, indexing="ij"))
            ends = np.stack([a, a + gap, a + gap + hold])
        else:                                       # press after `a`, hold, then a gap
            a, hold, gap = (g.ravel() for g in np.meshgrid(first, holds, gaps, indexing="ij"))
            ends = np.stack([a, a + hold, a + hold + gap])
        # What each release pays, and when.
        pays = []
        if held:
            if self.piece_s:
                pays.append((a, np.minimum(self.most, np.floor((since + a - PIECE_SPARE_S / 2) / self.piece_s)).clip(0)))
            elif filling:
                pays.append((a, self._paid(filling[0] + filling[1] * (a + CHARGE_LEAD_S))))
        later = hold >= whole - 1e-6
        pays.append((ends[2] if held else ends[1], CHARGE_LATER * later))
        cost = np.zeros(a.shape)
        x, v = np.full(a.shape, x0), np.full(a.shape, v0)
        dt = 0.05
        edges = np.concatenate([np.zeros((1, a.size)), ends, np.full((1, a.size), 99.0)])
        for i in range(18):
            t = i * dt
            on = np.zeros(a.shape)
            for k in range(4):
                if held != (k % 2 == 1):
                    on += np.clip(np.minimum(edges[k + 1], t + dt) - np.maximum(edges[k], t), 0, dt) / dt
            acc = on * self.model.push - (1 - on) * self.model.fall
            x = x + v * dt + acc * dt * dt / 2
            v = v + acc * dt
            hit = (x < half) | (x > 1 - half)
            x = np.clip(x, min(half, 0.5), max(1 - half, 0.5))
            v = np.where(hit, 0.0, v)
            goal = min(1.0, max(0.0, fish + fish_v * min(t + dt + self.latency, 0.25)))
            near = min(1 - half, max(half, goal))
            out = np.abs(goal - x) > 0.85 * half
            cost = cost + (0.8 * ((near - x) / half) ** 2 + CHARGE_OUT * out) * dt
            for at, paid in pays:
                now_ = (at >= t) & (at < t + dt)
                # A meter pays only with the fish in the bar; presents and drops land later anyway.
                cost = cost - CHARGE_VALUE * self.worth * paid * now_ * (1.0 if self.piece_s else ~out) * (1 - 0.3 * t)
        cost = cost + 0.02 * ((near - (x + 0.15 * v)) / half) ** 2      # not flung past it at the end
        return float(a[int(np.argmin(cost))])


# ------------------------------------------------------------------ rod quirks and the finish
FINISH_FILL = 0.99       # progress this full counts as caught: stop pressing and let the reel close
FINISH_FRAMES = 2        # ... once it reads that full this many frames in a row (one misread is not enough)
NEAR_FULL = 0.9         # an unreadable (solid) bar right after this much fill counts as full
NEAR_FRAMES = 3          # ... read in this many readings in a row
JUMP_FRAMES = 6          # full without those nearly full readings first: it must read full this many frames
FINISH_WAIT_S = 1.5      # a reel still open after letting go this long was not finished: steer it again (Nate's
#                          Blade, Dec 23: 331 of 334 caught reels were gone 0 to 1.4 s after they filled up)
UNREAD_FROM = 0.98       # a bar filled this far has no readable empty end left
FILL_RATE_S = 1.0        # how fast the bar fills is measured over this long
STALLED_S = 0.5          # ... and a bar that wasn't filling counts as full after this long unread
FELL_BACK = 0.85         # full, then steady at less than this: the full readings were wrong
STEADY_S = 0.35          # ... steady: it has stayed within STEADY_DROP for this long. A caught reel's bar
STEADY_DROP = 0.08       #     empties as it closes, in well under a second
SNAP_S, SNAP = 0.3, 0.3  # this much lost in this long from nearly full is a caught reel closing, too
PROGRESS_EVERY_S = 0.5   # how often a reel's progress is noted for the log
FLIP_AT = {"dreambreaker": 0.40}   # rods whose controls flip once progress passes this much


def flip_point(rod_name: str) -> float | None:
    """Progress past which this rod's controls are reversed (hold moves the bar left), or None."""
    name = (rod_name or "").strip().lower()
    for key, at in FLIP_AT.items():
        if key in name:
            return at
    return None


class FinishLine:
    """Notices when the catch is all but done, so the macro can stop pressing for the last moment.

    full: the progress bar looks full right now, or is emptying because the caught reel is closing.
    done: let go of the button. The same, until it turns out to be wrong: a "full" reel that can still be
    played after FINISH_WAIT_S was misread (Santa's Wishkeeper, Dec 23: let go three times in one 9.6 s
    reel, once with the bar about two thirds full). From then on this reel is steered to its end.

    Letting go matters: a press on a caught reel while it closes casts the rod again, outside the macro's
    own steps (Nate's Blade, Dec 23: after 30 of the 199 reels steered while they closed the next reel was
    already open, after none of the 129 that were let go to the end)."""

    def __init__(self, fill: float = FINISH_FILL, frames: int = FINISH_FRAMES):
        self.fill, self.frames = fill, frames
        self._run = 0                        # frames in a row that read full
        self._near = 0                       # readings in a row that were nearly full, before that
        self._read: list[tuple[float, float]] = []   # (time, fill) of the last second's readings
        self._waited = 0.0                   # seconds let go so far, all of this reel's "full" moments together
        self._at: float | None = None        # time of the last update while let go
        self._back: tuple[float, float] | None = None    # (time, fill) since when it reads less than full
        self.full = False
        self.done = False
        self.false_alarm = ""                # why this reel's "full" is no longer believed

    def _filled_by(self) -> float:
        """When the bar is as good as full, going by how fast it was filling when it was last read."""
        if not self._read:
            return 0.0
        (t0, p0), (t1, p1) = self._read[0], self._read[-1]
        if t1 <= t0:
            return t1
        rate = (p1 - p0) / (t1 - t0)
        return t1 + (min(FINISH_WAIT_S, max(0.0, UNREAD_FROM - p1) / rate) if rate > 0 else STALLED_S)

    def update(self, progress: float | None, now: float = 0.0) -> bool:
        """progress: this frame's fill, or None when it could not be read. A finished bar turns solid
        and reads as None, so None counts as full only after a few nearly full readings in a row (one
        misread is not enough), and only once the bar has had the time to fill up: some bars can't be
        read from 92% on, and a slow fish still needs a second of steering then."""
        snapped = False
        if progress is None:
            if self._run or (self._near >= NEAR_FRAMES and now >= self._filled_by()):
                self._run += 1
            # Otherwise unread mid-reel: neither counts nor resets.
        else:
            snapped = self._near >= NEAR_FRAMES and any(
                now - t <= SNAP_S and p >= NEAR_FULL and p - progress >= SNAP for t, p in self._read)
            self._run = self._run + 1 if progress >= self.fill else 0
            if progress < self.fill and not snapped:
                # Coming down from nearly full, the count is kept until it is clear it is no closing reel.
                falling = any(now - t <= SNAP_S and p >= NEAR_FULL for t, p in self._read)
                self._near = self._near + 1 if progress >= NEAR_FULL else self._near if falling else 0
            self._read = [(t, p) for t, p in self._read if now - t <= FILL_RATE_S] + [(now, progress)]
        # Straight to full from far below is either a big jump (some rods slash) or a misread: a real
        # one stays full for longer than a misread does.
        if snapped or self._run >= (self.frames if self._near >= NEAR_FRAMES else JUMP_FRAMES):
            self.full = True
        if progress is not None:
            if not self.full or progress >= self.fill - 0.04:
                self._back = None
            elif self._back is None or progress < self._back[1] - STEADY_DROP:
                self._back = (now, progress)     # still emptying
            elif now - self._back[0] >= STEADY_S:
                self.full, self._back = False, None    # it stays there (the fish got out): play on
                self._near = self._run = 0
                if progress < FELL_BACK and not self.false_alarm:
                    self.false_alarm = f"it reads {progress * 100:.0f}% again"
        if self.full and not self.false_alarm:
            if self._at is not None:
                self._waited += max(0.0, now - self._at)
            self._at = now
            if self._waited >= FINISH_WAIT_S:
                self.false_alarm = f"the reel is still open after {self._waited:.1f} s"
        else:
            self._at = None
        self.done = self.full and not self.false_alarm
        return self.done


class ProgressTrail:
    """The progress readings of one reel, for the log: one every PROGRESS_EVERY_S, "?" where the bar
    could not be read, and the last few frames for when something is decided on them."""

    def __init__(self):
        self._kept: list[tuple[float, float | None]] = []
        self._recent: list[float | None] = []

    def add(self, t: float, progress: float | None) -> None:
        """t: seconds since the reel started."""
        self._recent = (self._recent + [progress])[-8:]
        if not self._kept or t - self._kept[-1][0] >= PROGRESS_EVERY_S:
            self._kept.append((t, progress))

    @staticmethod
    def _text(p: float | None) -> str:
        return "?" if p is None else f"{p * 100:.0f}"

    def recent(self) -> str:
        return " ".join(self._text(p) for p in self._recent)

    def summary(self) -> str:
        return " ".join(f"{t:.1f}s:{self._text(p)}" for t, p in self._kept)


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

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
DEFAULT_DELAY = 0.06    # seconds from a press (or letting go) to the bar on screen reacting to it
DELAYS = tuple(round(0.02 * i, 2) for i in range(9))        # the delays tried when measuring it
PUSH_RANGE = (0.3, 12.0)
WALL = 0.004           # how close to an end of the track (in track widths) counts as pinned there

BOUNCE = 0.55          # the bar comes back off an end of the track this much as fast (measured 50 times, Halibut Harpoon)


class BarModel:
    """Learns how your rod's bar moves while you fish: how hard holding pushes it right and how
    hard letting go pulls it left. Every rod (and enchant) feels different, so the numbers are
    measured live from the bar itself and kept per rod. Positions are in track widths, so the
    numbers work at any screen size."""

    def __init__(self, push: float = DEFAULT_PUSH, fall: float = DEFAULT_FALL, delay: float = DEFAULT_DELAY):
        self.push = push
        self.fall = fall
        self.delay = delay
        self.samples = 0
        self._misfit = np.zeros(len(DELAYS))          # how badly each delay explained the bar's motion lately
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

    def measure(self, ts: list[float], centers: list[float], presses: list[tuple[float, bool]]) -> bool:
        """Learns push, fall and the delay together from a stretch the bar moved freely. presses: (time,
        button down) of every change, oldest first. A press shows on screen only after a delay: taking
        the bar's motion right after one for its effect made push and fall come out too small, and more
        so the fewer frames a second were read."""
        t = np.array(ts) - ts[0]
        x = np.array(centers)
        cuts = [ts[0]] + [at + self.delay for at, _ in presses if ts[0] < at + self.delay < ts[-1]] + [ts[-1]]
        each = [sum(b - a for a, b in list(zip(cuts, cuts[1:]))[k::2]) for k in (0, 1)]
        if min(each) < 0.1:
            return False                      # too little of one of them in it to tell how strong it is
        fits = []
        for delay in DELAYS:
            held = _held_motion(t, ts[0], presses, delay)
            both = np.stack([np.ones_like(t), t, held, held - t * t / 2], axis=1)
            sol, _res, rank, _sv = np.linalg.lstsq(both, x, rcond=1e-6)
            fits.append((float(np.sqrt(np.mean((both @ sol - x) ** 2))), sol) if rank == 4 else (math.inf, sol))
        off = np.array([f[0] for f in fits])
        if not np.isfinite(off).all() or off.min() > FIT_OFF:
            return False                      # not this simple a motion: an effect moved the bar
        self._misfit = 0.8 * self._misfit + off
        best = int(np.argmin(self._misfit))
        _off, (_x0, _v0, push, fall) = fits[best]
        lo, hi = PUSH_RANGE
        if not (lo <= push <= hi and lo <= fall <= hi):
            return False
        self.delay += 0.3 * (DELAYS[best] - self.delay)
        self.push += 0.25 * (float(push) - self.push)
        self.fall += 0.25 * (float(fall) - self.fall)
        self.samples += 1
        return True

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


FIT_OFF = 0.004          # a measured stretch must follow the model this closely, in track widths


def _held_motion(t: np.ndarray, t0: float, presses: list[tuple[float, bool]], delay: float) -> np.ndarray:
    """How far a push of 1 has moved the bar at each time t (seconds after t0), counting only the time
    the button was down, `delay` seconds late."""
    held, out = False, np.zeros_like(t)
    for at, down in presses:
        s = at + delay - t0
        if s <= 0:
            held = down
        elif down != held:
            out += (1 if down else -1) * np.maximum(t - s, 0) ** 2 / 2
            held = down
    first = next((down for at, down in reversed(presses) if at + delay <= t0), False)
    return out + (t * t / 2 if first else 0)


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
    """Keeps your bar centered on the fish with few, well timed presses.

    The bar never stands still: holding speeds it up to the right, letting go to the left. So each frame
    it works out where the bar would come to rest next to the fish if the button changed now. While that
    is short of the fish it leaves the button alone, and changes it once that is a little past the fish.
    On the fish this gives a slow, even press and let go that hardly moves the bar.

    What is on screen is already old: the frame took time to read, and the last press may not even show
    yet. So it first carries the bar and the fish on to the moment a press made now takes effect, with
    the presses already made (BarModel knows how the bar answers them). Without that the bar is steered
    on where it was, turns too late and swings past the fish.

    Everything is in track widths, so the same values work on any screen size.

    gain: how late it dares to brake (1: as late as the bar can still stop on the fish; lower is calmer).
    lookahead: seconds to aim ahead of where the fish is heading.
    dead_zone: how far the bar may swing past the fish before the button changes (track widths).
    latency: only for BellController, which plans its presses itself."""

    def __init__(self, model: BarModel | None = None, gain: float = 0.8, lookahead: float = 0.12,
                 dead_zone: float = 0.01, latency: float = 0.05):
        self.model = model or BarModel()
        self.gain = gain
        self.lookahead = lookahead
        self.dead_zone = dead_zone
        self.latency = latency
        self.held = False
        self.learn = True         # off while a boss attack has hold of the bar: nothing to learn from it
        self.slowed: float | None = None    # a boss makes the clicks move the bar only this much as fast (a share)
        self.calm: float | None = None      # brake this early instead (like `gain`), except while slowed
        self._pull_from: float | None = None
        self._pull = 1.0                    # ... and how much they really do right now
        self._hist: list[tuple[float, float | None, float]] = []   # (time, bar center if it was read, fish)
        self._presses: list[tuple[float, bool]] = []        # (time, button down) of its latest changes
        self._free_since = -math.inf                        # when the bar last touched an end of the track
        self._learn_from = -math.inf                        # nothing up to then is learned from (a boss attack)
        self._acted = -math.inf                             # when the last answer was acted on
        self._measured = 0                                  # frames since push and fall were last measured

    def reset(self) -> None:
        self.held = False
        self._hist = []
        self._presses = []

    def _speeds(self) -> tuple[float, float]:
        """(bar speed, fish speed) from a short straight-line fit over the last frames."""
        h = self._hist[-5:]
        if len(h) < 2:
            return 0.0, 0.0
        ts = [t for t, _, _ in h]
        return _slope(ts, [b for _, b, _ in h]), _slope(ts, [f for _, _, f in h])

    def _note_button(self, now: float, held: bool, changed_at: float | None) -> None:
        if not self._presses:
            self._presses = [(-math.inf, held)]
        elif held != self._presses[-1][1]:
            # An old time means the button is the same but works the other way round now (Dreambreaker).
            last = self._presses[-1][0]
            at = self._acted if changed_at is None else changed_at if changed_at > last else now
            self._presses = self._presses[-24:] + [(max(last, min(at, now)), held)]

    def _weigh_pull(self, now: float) -> None:
        """While a boss may have slowed the bar: is it really slow? What the bar just did tells. Its path is a
        straight line once what the clicks did is taken out, with the right one of the two strengths."""
        if self.slowed is None:
            self._pull, self._pull_from = 1.0, None
            return
        if self._pull == 1.0 and self._pull_from is None:
            self._pull, self._pull_from = self.slowed, now       # it is the likely one, so start with it
        run = [(t, b) for t, b, _ in self._hist
               if b is not None and t > max(self._free_since, self._pull_from or 0.0) and now - t <= PULL_LOOK_S]
        if len(run) < 6 or run[-1][0] - run[0][0] < 0.6 * PULL_LOOK_S:
            return
        t = np.array([p[0] for p in run]) - run[0][0]
        x = np.array([p[1] for p in run])
        held = _held_motion(t, run[0][0], self._presses, self.model.delay)
        moved = self.model.push * held - self.model.fall * (t * t / 2 - held)
        off = {}
        for pull in (1.0, self.slowed):
            rest = x - pull * moved
            off[pull] = float(np.sqrt(np.mean((rest - np.polyval(np.polyfit(t, rest, 1), t)) ** 2)))
        other = self.slowed if self._pull == 1.0 else 1.0
        if off[other] + 0.001 < 0.6 * off[self._pull]:
            self._pull = other

    def _bar_at(self, now: float, center: float, half: float) -> tuple[float, float]:
        """(middle, speed) of the bar in the frame of `now`, the last one it was read in: the last frames without what the button did to them
        lie on a straight line, so a longer look back gives a steadier speed that is not a late one."""
        free = [(t, b) for t, b, _ in self._hist if b is not None and t > self._free_since]
        recent = [p for p in free if now - p[0] <= SPEED_LOOK_S]
        run = recent if len(recent) >= 4 else free[-4:]
        if len(run) < 2 or now - run[0][0] < 1e-3:
            return center, 0.0
        t = np.array([p[0] for p in run]) - run[0][0]
        x = np.array([p[1] for p in run])
        held = _held_motion(t, run[0][0], self._presses, self.model.delay)
        push, fall = self.model.push * self._pull, self.model.fall * self._pull
        moved = push * held - fall * (t * t / 2 - held)
        slope = _slope(list(t), list(x - moved))
        # The speed at the end: the line's, plus what the button added since the first of these frames.
        eps = 1e-3
        ends = _held_motion(np.array([t[-1], t[-1] + eps]), run[0][0], self._presses, self.model.delay)
        fell = np.array([t[-1], t[-1] + eps]) ** 2 / 2 - ends
        v = slope + float(push * (ends[1] - ends[0]) - fall * (fell[1] - fell[0])) / eps
        here = float((x - moved).mean() + slope * (t[-1] - t.mean()) + moved[-1])
        return min(1 - half, max(half, here)), v

    def _carry_on(self, x: float, v: float, start: float, end: float, half: float) -> tuple[float, float]:
        """The bar at `end`, from where it was at `start`, with the presses already made."""
        delay = self.model.delay
        cuts = [start] + [at + delay for at, _ in self._presses if start < at + delay < end] + [end]
        for a, b in zip(cuts, cuts[1:]):
            down = next((d for at, d in reversed(self._presses) if at + delay <= a + 1e-9), self._presses[0][1])
            acc, dt = (self.model.push if down else -self.model.fall) * self._pull, b - a
            x, v = x + v * dt + acc * dt * dt / 2, v + acc * dt
            if x <= half or x >= 1 - half:
                x, v = min(1 - half, max(half, x)), -BOUNCE * v
        return x, v

    def _follow(self, now: float, fish: float, bar_left: float, bar_right: float, held: bool | None,
                changed_at: float | None, bar_seen: bool) -> tuple[float, float, float, float]:
        """Takes in a frame (see update). Returns the bar's middle and speed, when that was, and half
        the bar's width."""
        center = (bar_left + bar_right) / 2
        half = min(0.5, max(0.01, (bar_right - bar_left) / 2))
        self._note_button(now, self.held if held is None else held, changed_at)
        if held is not None:
            self.held = held
        at_wall = bar_left <= WALL or bar_right >= 1 - WALL
        if at_wall:
            self._free_since = now
        self._hist = [h for h in self._hist if now - h[0] <= HISTORY_S] + [(now, center if bar_seen else None, fish)]
        if bar_seen:
            self._learn_bar()
        self._weigh_pull(now)
        seen = next(((t, b) for t, b, _ in reversed(self._hist) if b is not None), None)
        if at_wall or seen is None:
            x, v, start = center, 0.0, now
        else:                       # an unread bar is carried on from where it was last seen
            start = seen[0]
            x, v = self._bar_at(start, seen[1], half)
        return x, v, start, half

    def _too_hard(self, x: float, v: float, fish: float, half: float, slack: float) -> bool:
        """Would a bar pressed on into the right end (positions and speeds are mirrored for the left one) come
        back off it so far that the fish is out again? A bar a boss has slowed takes a second to return then."""
        acc = min(self.model.push, self.model.fall) * self._pull
        room = max(0.0, 1 - fish - slack)                        # it can come back this far with the fish inside
        hardest = math.sqrt(2 * acc * room) / BOUNCE             # ... from hitting the end this fast
        way = max(0.0, 1 - half - x)
        return v > 0 and v * v + 2 * acc * way > hardest ** 2 and v * v >= 2 * acc * max(0.0, fish - half + slack - x)

    def update(self, now: float, fish: float, bar_left: float, bar_right: float, held: bool | None = None,
               changed_at: float | None = None, acts_at: float | None = None, bar_seen: bool = True) -> bool:
        """All positions in track widths (0 = left end, 1 = right end), read from the frame grabbed at
        `now`. held, changed_at: whether the button really is down, and when it last changed (without
        them: what this last returned). acts_at: when the answer is acted on. bar_seen: False when the bar
        could not be read in this frame and bar_left, bar_right are a guess. Returns: hold the button?"""
        gap = now - self._hist[-1][0] if self._hist else 0.0
        x, v, start, half = self._follow(now, fish, bar_left, bar_right, held, changed_at, bar_seen)
        # When a press made now takes effect; half a frame more, because the next chance is a frame away.
        self._acted = now if acts_at is None else max(now, acts_at)
        end = self._acted + self.model.delay + min(gap, 0.06) / 2
        x, v = self._carry_on(x, v, start, end, half)
        # A fish darts off and then slows down on its way, so what it covers from here has a limit.
        ahead = end - now + self.lookahead
        fish_v = self._fish_speed(now)
        target = fish + fish_v * FISH_SLOWS_S * (1 - math.exp(-ahead / FISH_SLOWS_S))
        fish_v *= math.exp(-ahead / FISH_SLOWS_S)
        slack = max(MIN_SLACK, min(self.dead_zone, half / 3))
        # Fish (nearly) at an end of the track: a bar resting against that end covers it, and the end
        # holds the bar still for free. So lean into the end instead of hovering just off it, which
        # costs a click every few frames.
        if target <= half + slack:
            self.held = self._pull < 1 and self._too_hard(1 - x, -v, 1 - target, half, slack)
            return self.held
        if target >= 1 - half - slack:
            self.held = not (self._pull < 1 and self._too_hard(x, v, target, half, slack))
            return self.held
        # Where the bar comes to rest next to the fish once the button is turned against its motion.
        # Half the fish's speed: gliding along with it keeps the bar centered, but it can stop at any moment.
        rel = v - fish_v / 2
        gain = self.gain if self.calm is None or self.slowed is not None else min(self.gain, self.calm)
        brake = max(0.1, gain) * (self.model.fall if rel > 0 else self.model.push) * self._pull
        rest = x + rel * abs(rel) / (2 * brake)
        if self.held and rest > target + slack:
            self.held = False
        elif not self.held and rest < target - slack:
            self.held = True
        return self.held

    def _fish_speed(self, now: float) -> float:
        h = [p for p in self._hist if now - p[0] <= FISH_LOOK_S]
        h = h if len(h) >= 3 else self._hist[-3:]
        # A new aim (dodging an attack, a rod's own game) is a jump, not a fast fish.
        for i in range(len(h) - 1, 0, -1):
            if abs(h[i][2] - h[i - 1][2]) > 0.03 + 2.6 * (h[i][0] - h[i - 1][0]):
                h = h[i:]
                break
        return _slope([p[0] for p in h], [p[2] for p in h]) if len(h) >= 2 else 0.0

    def _learn_bar(self) -> None:
        """Every few frames, measures push, fall and the delay on the last stretch the bar was free."""
        self._measured += 1
        if not self.learn:
            # Only the learning leaves these frames out: the bar still moves in them, and steering without its
            # speed brakes far too late and swings the bar past the fish.
            self._learn_from = self._hist[-1][0]
            return
        if self._measured < MEASURE_EVERY:
            return
        since = max(self._free_since, self._learn_from)
        free = [(t, b) for t, b, _ in self._hist if b is not None and t > since]
        if len(free) < 9 or not any(free[2][0] < at + self.model.delay < free[-3][0] for at, _ in self._presses):
            return                                      # both holding and letting go must show in it
        self._measured = 0
        self.model.measure([t for t, _ in free], [b for _, b in free], self._presses)


SPEED_LOOK_S = 0.16      # the bar's speed comes from this much of its past
FISH_LOOK_S = 0.1        # ... and the fish's from this much: it can turn at any moment
FISH_SLOWS_S = 0.7       # a darting fish slows down over about this long (measured on recordings)
HISTORY_S = 0.7
PULL_LOOK_S = 0.35       # whether a boss has slowed the bar is told from this much of its past
MEASURE_EVERY = 8        # frames
MIN_SLACK = 0.006        # a tighter swing than this would only make for more clicks (track widths)


def _slope(ts: list[float], vals: list[float]) -> float:
    """The slope of the straight line through these points."""
    mt, mv = sum(ts) / len(ts), sum(vals) / len(vals)
    den = sum((t - mt) ** 2 for t in ts) or 1e-9
    return sum((t - mt) * (v - mv) for t, v in zip(ts, vals)) / den


# ------------------------------------------------------------------ rods played in a rhythm (Requiem)
RHYTHM_RODS = ("requiem",)
RHYTHM_LIMIT_S = 0.25    # a press or release this soon after the last one snaps the reel (players' number)
RHYTHM_BEAT_S = 0.28     # so never change the button sooner than this: a full click every 0.56 s
OVERDUE = 3.0            # how much a late beat counts against keeping the bar centered
_PLAN_STEP = 0.04
_PLAN_WAITS = np.array([0.0, 0.02, 0.04, 0.06, 0.08, 0.11, 0.15, 0.2, 0.28, 0.4])
_PLAN_EXTRA = np.array([0.0, 0.04, 0.1, 0.2])


def rhythm_rod(rod_name: str) -> bool:
    """The Requiem: every press and every release with the fish in the bar adds progress (+5%, or +2%
    on a fish that locks the progress speed), and changing the button too fast snaps the reel."""
    name = (rod_name or "").strip().lower()
    return any(key in name for key in RHYTHM_RODS)


def rhythm_summary(beats: list[tuple[float, bool, float]]) -> str:
    """One reel's presses and releases for the log. beats: (seconds into the reel, fish in the bar, fill)."""
    gaps = [b[0] - a[0] for a, b in zip(beats, beats[1:])]
    every = " ".join(f"{t:.2f}:{fill * 100:.0f}{'' if on else '!'}" for t, on, fill in beats[:60])
    return (f"{len(beats)} presses and releases, {sum(gaps) / len(gaps):.2f} s apart on average (shortest "
            f"{min(gaps):.2f}, longest {max(gaps):.2f}), {sum(on for _, on, _ in beats)} with the fish in the bar. "
            f"Seconds:progress at each (! = fish outside): {every}")


class RhythmController(SmartController):
    """Keeps the fish in the middle of the bar with a steady press, release, press, release.

    The button never changes sooner than `beat` seconds after its last change. Each frame it plays out
    changing the button on the next beat, or a little later, from where the bar will be by then (see
    SmartController), and picks the moment that keeps the fish nearest the middle of the bar. So it
    steers by letting some beats run a little longer. The moment is a time, not a frame: with few
    frames a second, changing only when a frame comes in made every beat late and swung the bar off.

    Every fish gets the same beat, from the first press on. Starting slower until the fill showed an
    ordinary fish cost most of a short reel (Dec 24: 2 to 3 of its 6 seconds, or all of it)."""

    def __init__(self, model: BarModel | None = None, **kw):
        super().__init__(model, **kw)
        self.beat = RHYTHM_BEAT_S

    def next_change(self, now: float, fish: float, bar_left: float, bar_right: float, held: bool,
                    changed_at: float, acts_at: float | None = None, bar_seen: bool = True) -> float:
        """When to change the button next (a time like `now`), as far as this frame tells. Asked again
        with every frame, so only a time that comes before the next frame needs acting on. For the
        arguments see update()."""
        x, v, start, half = self._follow(now, fish, bar_left, bar_right, held, changed_at, bar_seen)
        soonest = max(now if acts_at is None else acts_at, changed_at + self.beat)
        shows = soonest + self.model.delay              # when a change on that beat moves the bar
        x, v = self._carry_on(x, v, start, shows, half)
        fish_v = self._fish_speed(now)

        def fish_at(t: float) -> float:                 # a darting fish slows down on its way
            went = fish_v * FISH_SLOWS_S * (1 - math.exp(-(t - now) / FISH_SLOWS_S))
            return min(1.0, max(0.0, fish + went))

        return soonest + self._best_wait(x, v, half, lambda t: fish_at(shows + t), held,
                                         soonest - changed_at - self.beat)

    def _best_wait(self, x0: float, v0: float, half: float, fish_at, held: bool, late: float) -> float:
        """Seconds to let the beat, now `late` seconds overdue, run on. Each plan is three stretches with
        a change after each; the best one strays least from the fish."""
        wait, second, third = (g.ravel() for g in np.meshgrid(
            _PLAN_WAITS, self.beat + _PLAN_EXTRA, self.beat + _PLAN_EXTRA, indexing="ij"))
        ends = np.stack([wait, wait + second, wait + second + third])
        x, v = np.full(wait.shape, x0), np.full(wait.shape, v0)
        cost = OVERDUE * (max(0.0, min(late, 1.0)) + wait) ** 2     # the longer overdue, the more waiting costs
        dt = _PLAN_STEP
        push, fall = self.model.push, self.model.fall
        lo, hi = min(half, 0.5), max(1 - half, 0.5)
        for i in range(round((2 * self.beat + 0.6) / dt)):          # every plan is judged over the same time
            t = i * dt
            # The share of this step after each change: a change can fall in the middle of a step.
            after = np.clip((t + dt - ends) / dt, 0.0, 1.0)
            turned = after[0] - after[1] + after[2]
            down = 1 - turned if held else turned
            acc = down * (push + fall) - fall
            x = x + v * dt + acc * dt * dt / 2
            v = v + acc * dt
            hit = (x < lo) | (x > hi)
            x = np.clip(x, lo, hi)
            v = np.where(hit, 0.0, v)
            aim = fish_at(t + dt)
            # An end of the track keeps the bar from centering on a fish there: that costs nothing extra.
            near = min(hi, max(lo, aim))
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
        if len(r) < 2 and since < 0.25 and not self._light:
            # Too early to tell: without this it would let go again only to start a "better" hold.
            return CHARGE_RATE * max(0.0, since - self.model.delay), CHARGE_RATE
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
                  held: bool, since: float, acts_at: float | None = None) -> bool:
        """held: whether the button is really down; since: seconds since it last changed; acts_at: when the
        answer is acted on, the frame being from `now`."""
        center = (bar_left + bar_right) / 2
        half = max(0.01, (bar_right - bar_left) / 2)
        # What steering alone would do.
        plain = super().update(now, fish, bar_left, bar_right, held, now - since, acts_at)
        self.held = held
        self.last = None
        if since < BELL_MIN_S:
            return held
        if abs(fish - center) > CHARGE_LOST * half:
            self.held = plain                                       # the fish first
            return plain
        # A press made now shows this much later than what this frame shows, the bar and the meter alike.
        lead = max(0.0, (acts_at or now) - now) + self.model.delay
        x, v = self._carry_on(*self._bar_at(now, center, half), now, now + lead, half)
        change = self._plan(x, v, half, fish, self._fish_speed(now), held, since, lead) < 0.009
        if change and held:
            if self.piece_s:
                self.last = min(self.most, since // self.piece_s)
            else:
                at = self._filling(since)
                self.last = None if at is None else at[0]
        self.held = held != change
        return self.held

    def _plan(self, x0: float, v0: float, half: float, fish: float, fish_v: float, held: bool,
              since: float, lead: float) -> float:
        """Seconds until the button should change."""
        first = np.array([0.0, 0.017, 0.035, 0.055, 0.08, 0.11, 0.15, 0.2, 0.27, 0.36, 0.48])
        gaps = np.array([0.05, 0.1, 0.16, 0.24, 0.34, 0.46, 0.6])
        filling = None
        if self.piece_s:
            whole = self.piece_s + PIECE_SPARE_S
            due = whole - since if held and since < whole else None
        else:
            whole = CHARGE_AT / CHARGE_RATE
            filling = self._filling(since) if held else None
            due = (CHARGE_AT - filling[0]) / filling[1] - lead if filling and filling[1] else None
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
                pays.append((a, self._paid(filling[0] + filling[1] * (a + lead))))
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
            goal = min(1.0, max(0.0, fish + fish_v * min(t + dt + lead, 0.25)))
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

"""A made-up reel to steer in: the game's bar and fish, seen the way the macro sees them.

The fish and bar move like they do on the Dec 13 recordings: the fish rests, then darts to a new place,
fast at first and slower the closer it gets; holding speeds the bar up to the right at a steady rate and
letting go speeds it up to the left. On top of that come the things that make steering hard live: a press
shows on screen only after a delay, frames take time to read, and each reading is a pixel or so off.

play() runs one reel and measures what a player would notice: how far the bar's middle is from the fish,
how often the button changes, and how much of the time the bar is driven away from the fish."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from fisch_macro.core.reeltrack import ReelTracker

STEP = 0.001


@dataclass
class Result:
    off: float            # average distance between the bar's middle and the fish, in track widths
    inside: float         # share of the time the fish was in the bar
    changes: float        # button changes per second
    away: float           # share of the time the bar moved away from a fish that is well off its middle
    ctl: object = None


def play(ctl, fps: float = 45, read_s: float = 0.015, delay: float = 0.06, push: float = 1.3, fall: float = 1.3,
         bar: float = 0.45, secs: float = 25, seed: int = 1, noise: float = 0.0012, live: bool = True,
         rhythm: bool = False, calm: bool = False) -> Result:
    """fps: frames read a second. read_s: from grabbing a frame to pressing on it. delay: from a press
    to the bar showing it. live: tell the controller about the real button, as the live engine does.
    rhythm: a rod that adds progress for every press and release (RhythmController). calm: the fish
    hardly moves, as with a rod that slows it."""
    rnd, path = random.Random(seed), random.Random(seed)      # the fish swims the same at every frame rate
    x, v, half = 0.5, 0.0, bar / 2
    fish = goal = 0.5
    turn = 0.6
    follow = ReelTracker()
    changes: list[tuple[float, bool]] = [(-1.0, False)]     # (time, button) as sent
    pending: tuple[float, bool] | None = None
    next_frame = 0.0
    off = inside = away = far = n = toggles = 0
    for i in range(int(secs / STEP)):
        t = i * STEP
        if t >= turn:
            goal = min(0.97, max(0.03, goal + path.choice((-1, 1)) * path.choice((0.03, 0.08) if calm else (0.05, 0.12, 0.25, 0.45))))
            turn = t + path.uniform(0.5, 2.0)
        fish += (goal - fish) * STEP / 0.7
        seen = next(h for at, h in reversed(changes) if at <= t - delay)
        v += (push if seen else -fall) * STEP
        x += v * STEP
        if x < half:
            x, v = half, max(0.0, -0.2 * v)
        elif x > 1 - half:
            x, v = 1 - half, min(0.0, -0.2 * v)
        if pending and t >= pending[0]:
            if pending[1] != changes[-1][1]:
                changes.append((t, pending[1]))
                toggles += 1
            pending = None
        if t >= next_frame:
            next_frame = t + rnd.uniform(0.8, 1.25) / fps
            c = x + rnd.gauss(0, noise)
            est = follow.update(t, fish + rnd.gauss(0, noise), c - half, c + half)
            if rhythm:
                at = ctl.next_change(t, est.fish, est.bar_left, est.bar_right, changes[-1][1], changes[-1][0],
                                     acts_at=t + read_s)
                if at <= t + read_s + 1 / fps:              # due before the next frame: wait for it
                    pending = (max(at, t + read_s), not changes[-1][1])
                    next_frame = max(next_frame, pending[0])
            elif live:
                want = ctl.update(t, est.fish, est.bar_left, est.bar_right, held=changes[-1][1],
                                  changed_at=changes[-1][0], acts_at=t + read_s)
            else:
                want = ctl.update(t, est.fish, est.bar_left, est.bar_right)
            if not rhythm:
                pending = (t + read_s, want)
        near = min(1 - half, max(half, fish))        # at an end of the track the bar can't be centered
        e = near - x
        n += 1
        off += abs(e)
        inside += abs(fish - x) <= half
        if abs(e) > 0.04:
            far += 1
            away += v * e < -0.0005
    ctl.gaps = [b - a for (a, _), (b, _) in zip(changes[1:], changes[2:])]
    return Result(off / n, inside / n, toggles / secs, away / n, ctl)


def average(make, **kw) -> Result:
    rs = [play(make(), seed=s, **kw) for s in range(1, 7)]
    return Result(*(sum(getattr(r, k) for r in rs) / len(rs) for k in ("off", "inside", "changes", "away")), rs[-1].ctl)

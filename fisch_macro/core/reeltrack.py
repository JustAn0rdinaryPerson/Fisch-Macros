"""Keeps track of the fish and your bar from frame to frame during a reel.

Reading a single frame goes wrong now and then: an arrow or the fish line splits the bar so only
part of it is found, the fish line is missed behind a sparkle, a stripe in the scene is read as
the fish, or nothing is read at all for a few frames. Before this, every frame was trusted on its
own, so one bad read made the macro press the wrong way, and a missed frame let go of the mouse.

ReelTracker remembers where the fish and the bar were and how fast they were moving, and checks
each new reading against that:

- A reading far from where the thing could have got to since the last good one is ignored, unless
  several readings in a row agree on the new place (then it really is there, and it is taken).
- A bar found narrower or wider than its usual width, with one edge right where it was expected,
  is rebuilt from that edge and the usual width (the other edge was hidden or merged with the scene).
- The fish and the bar are followed separately: a frame where only one of them was read still
  updates that one, and the other is carried forward from its speed.
- When nothing is read, both are carried forward for a short while (coasting), so the controller
  keeps steering instead of letting go of the mouse.

Everything is in shares of the track width (0 = left end, 1 = right end), so it works the same on
every screen size.
"""
from __future__ import annotations

from dataclasses import dataclass

# How fast things can move, in track widths per second (measured on recordings: the fish tops out
# near 2, the bar near 1.6). A reading further away than this allows is suspicious.
FISH_MAX_SPEED = 2.6
BAR_MAX_SPEED = 2.2
GATE_BASE = 0.05          # a little room for reading noise, whatever the time step
AGREE = 0.06              # suspicious readings this close to each other agree
RELOCK_AFTER = 3          # this many agreeing suspicious readings in a row, over at least
RELOCK_S = 0.2            # this long, are believed (one misread can last a few frames)
EDGE_TOL = 0.03           # an edge this close to where it was expected is trusted
WIDTH_OFF = 0.18          # a bar this much narrower/wider than usual is checked
WIDTH_HISTORY = 15
SIZE_TOL = 0.05           # a bar this close to a size it is known to take has that size
COAST_S = 0.35            # how long to carry on from the last speeds when nothing is read
SPEED_DECAY = 0.85        # per frame while coasting, so a guess slows down instead of running off


@dataclass
class _Axis:
    """One position (the fish, or the bar's center) with its speed: an alpha-beta filter."""
    x: float | None = None
    v: float = 0.0
    t: float = 0.0            # time x and v are for
    seen: float = 0.0         # time of the last accepted reading
    alpha: float = 0.75       # how much a reading moves the position (the rest is the prediction)
    beta: float = 0.3         # how much it changes the speed

    def predict(self, now: float) -> float | None:
        if self.x is None:
            return None
        return self.x + self.v * max(0.0, now - self.t)

    def accept(self, now: float, z: float) -> None:
        if self.x is None:
            self.reset(now, z)
            return
        dt = max(1e-3, now - self.t)
        p = self.x + self.v * dt
        r = z - p
        self.x = p + self.alpha * r
        self.v = max(-5.0, min(5.0, self.v + self.beta * r / dt))
        self.t = self.seen = now

    def reset(self, now: float, z: float) -> None:
        self.x, self.v, self.t, self.seen = z, 0.0, now, now

    def coast(self, now: float) -> None:
        """Nothing read: move on by the speed, which fades."""
        if self.x is not None:
            self.x = self.predict(now)
            self.t = now
            self.v *= SPEED_DECAY


@dataclass
class Estimate:
    """Where the fish and the bar are now, in track shares."""
    fish: float
    bar_left: float
    bar_right: float
    fish_seen: bool       # read in this frame (False: carried forward)
    bar_seen: bool
    fixed: bool = False   # the bar's reading was rebuilt from one edge and its usual width

    @property
    def bar_center(self) -> float:
        return (self.bar_left + self.bar_right) / 2

    @property
    def coasting(self) -> bool:
        return not (self.fish_seen or self.bar_seen)


class _Gate:
    """Ignores readings that jump further than possible, but believes a run of them that agree."""

    def __init__(self, axis: _Axis, max_speed: float):
        self.axis, self.max_speed = axis, max_speed
        self._odd: list[tuple[float, float]] = []
        self.rejected = 0

    def offer(self, now: float, z: float) -> bool:
        p = self.axis.predict(now)
        if p is None:
            self.axis.reset(now, z)
            return True
        room = GATE_BASE + self.max_speed * max(0.0, now - self.axis.seen)
        if abs(z - p) <= room:
            self._odd = []
            self.axis.accept(now, z)
            return True
        if self._odd and abs(z - self._odd[-1][1]) > AGREE:
            self._odd = []
        self._odd.append((now, z))
        if len(self._odd) >= RELOCK_AFTER and now - self._odd[0][0] >= RELOCK_S:
            self._odd = []
            self.axis.reset(now, z)
            return True
        self.rejected += 1
        return False


class ReelTracker:
    def __init__(self, coast_s: float = COAST_S):
        self.coast_s = coast_s
        self.fish = _Axis()
        self.bar = _Axis(alpha=0.8, beta=0.35)
        self._fish_gate = _Gate(self.fish, FISH_MAX_SPEED)
        self._bar_gate = _Gate(self.bar, BAR_MAX_SPEED)
        self._widths: list[float] = []
        self._new_widths: list[float] = []
        self._width: float | None = None
        self._last_seen: float | None = None
        self._coast_frames = 0
        self.fixed_total = 0
        self.coasted_total = 0
        # Until this time a bar of a new width is taken as it is read, not rebuilt to the usual width:
        # a boss attack is shrinking (or growing) the bar right now (see core/bosses.py).
        self.resize_until = 0.0
        # Sizes the bar is known to change between (what the boss on the line does to it): a bar of one of
        # them is taken as it is once it was read twice in a row.
        self.sizes: tuple[float, ...] = ()
        self._size_seen: float | None = None

    @property
    def rejected_total(self) -> int:
        return self._fish_gate.rejected + self._bar_gate.rejected

    @property
    def width(self) -> float | None:
        """The bar's usual width lately (track shares)."""
        return self._width

    def predicted_bar(self, now: float) -> tuple[float, float] | None:
        """Where the bar should be now (left, right), to help the next reading pick the right one."""
        c = self.bar.predict(now)
        if c is None or self._width is None:
            return None
        return c - self._width / 2, c + self._width / 2

    def predicted_fish(self, now: float) -> float | None:
        return self.fish.predict(now)

    # ------------------------------------------------------------------ width
    def _note_width(self, w: float) -> None:
        if self._width is None or abs(w - self._width) <= WIDTH_OFF * self._width:
            self._new_widths = []
            self._widths = (self._widths + [w])[-WIDTH_HISTORY:]
            self._width = sorted(self._widths)[len(self._widths) // 2]
            return
        # A different width, seen again and again: the bar really changed size (some rods shrink
        # it while the fish is outside).
        if self._new_widths and abs(w - self._new_widths[-1]) > WIDTH_OFF * w:
            self._new_widths = []
        self._new_widths.append(w)
        if len(self._new_widths) >= RELOCK_AFTER:
            self._widths, self._new_widths = list(self._new_widths), []
            self._width = sorted(self._widths)[len(self._widths) // 2]

    def _fix_bar(self, now: float, left: float, right: float) -> tuple[float, float, bool]:
        """A bar of an odd width with one edge where it was expected: rebuilt from that edge."""
        w, usual = right - left, self._width
        size = next((s for s in self.sizes if abs(w - s) <= SIZE_TOL * s), None)
        again, self._size_seen = size is not None and size == self._size_seen, size
        if usual is not None and again and abs(w - usual) > WIDTH_OFF * usual:
            self._widths, self._new_widths, self._width = [w], [], w
            return left, right, False
        if usual is not None and now <= self.resize_until and abs(w - usual) > WIDTH_OFF * usual:
            # A boss is changing the bar's size: that is its real width now.
            self._widths, self._new_widths = [w], []
            self._width = w
            return left, right, False
        pred = self.predicted_bar(now)
        if usual is None or pred is None or abs(w - usual) <= WIDTH_OFF * usual:
            return left, right, False
        left_ok = abs(left - pred[0]) <= EDGE_TOL + 0.5 * BAR_MAX_SPEED * max(0.0, now - self.bar.seen)
        right_ok = abs(right - pred[1]) <= EDGE_TOL + 0.5 * BAR_MAX_SPEED * max(0.0, now - self.bar.seen)
        if left_ok and not right_ok:
            return left, min(1.0, left + usual), True
        if right_ok and not left_ok:
            return max(0.0, right - usual), right, True
        # Pinned to an end of the track, the bar can't be read any wider there.
        if w < usual and left <= 0.01:
            return 0.0, min(1.0, usual), True
        if w < usual and right >= 0.99:
            return max(0.0, 1.0 - usual), 1.0, True
        return left, right, False

    # ------------------------------------------------------------------ update
    def update(self, now: float, fish: float | None, bar_left: float | None,
               bar_right: float | None) -> Estimate | None:
        """One frame's reading (None where something was not read). Returns the best estimate,
        or None when there is nothing to go on (nothing seen yet, or coasting ran out)."""
        fish_seen = fish is not None and self._fish_gate.offer(now, fish)
        if not fish_seen and fish is None and self.fish.x is not None and bar_left is not None:
            self.fish.coast(now)        # only the bar was read: carry the fish on
        bar_seen = fixed = False
        if bar_left is not None and bar_right is not None and bar_right > bar_left:
            left, right, fixed = self._fix_bar(now, bar_left, bar_right)
            bar_seen = self._bar_gate.offer(now, (left + right) / 2)
            if bar_seen:
                if not fixed:
                    self._note_width(right - left)
                elif self._width is None:
                    self._width = right - left
                self.fixed_total += fixed
            fixed = fixed and bar_seen
        if fish_seen or bar_seen:
            self._last_seen = now
            self._coast_frames = 0
        elif self._last_seen is None or now - self._last_seen > self.coast_s:
            return None
        else:
            self._coast_frames += 1
            self.coasted_total += 1
            # Guesses slow down the longer nothing is read.
            self.fish.coast(now)
            self.bar.coast(now)
        f, c = self.fish.predict(now), self.bar.predict(now)
        if f is None or c is None or self._width is None:
            return None
        half = self._width / 2
        c = max(half, min(1.0 - half, c)) if self._width < 1 else 0.5
        return Estimate(max(0.0, min(1.0, f)), c - half, c + half, fish_seen, bar_seen, fixed)

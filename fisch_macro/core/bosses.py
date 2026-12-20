"""Boss fights during the reel: spotting a boss's attacks, getting out of their way, and learning them.

Some fish fight back while you reel them in (see data/bosses.json, from the official wiki):

- Rampages, bites and whips (Megalodon, Leviathans, Scylla, ...) take a chunk of progress in a
  blink and shrink your bar for a few seconds.
- Flings and staggers (Kraken, Mossjaw, Bloop) throw the bar to one side and ignore your clicks.
- Freezes (Frostwyrm) make the bar sluggish; a reversal (Skeletal Leviathan) turns the progress bar
  red and drains it with the fish in your bar.
- The Wrath of Olympus bosses (Legionnaire Lamprey, Helios Sunray, ...) show a warning about a
  second before an attack lands (a sword under the reel, a spear or trident above it, a laser on
  the bar). Whatever it hits costs progress.

None of this is in the reel's normal rules, so before this the macro read it as its own mistakes:
it learned the wrong bar speed from a fling, the wrong bar size from a rampage, and steered a
shrunken bar as if it were full size. BossWatcher notices each attack from what the reel does
(BossEvent), WarningSpotter notices new things showing up around the reel and learns which of them
come right before a hit (so the next time one shows, the bar can be moved out of its way), and
BossBook keeps what was learned about each boss in bosses.json, next to the app's other files.

Everything is in shares of the track's width (0 = left end, 1 = right end), so it works at any
screen size. Nothing here presses anything: the engine asks where to steer.
"""
from __future__ import annotations

import json
import logging
import math
import threading
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

from fisch_macro.paths import resource_dir

log = logging.getLogger("fisch.bosses")

# ------------------------------------------------------------------ what counts as an attack
HIT_DROP = 0.05          # progress lost at least this much ...
HIT_WITHIN_S = 0.15      # ... this fast is an attack (normal progress loss is far slower)
HIT_CONFIRM = 2          # frames after the drop that must agree (one misread is not a hit)
HIT_AGREE = 0.035        # how close those frames must be to the new level
SQUEEZE_AT = 0.85        # the bar this much of its usual width or less is squeezed
SQUEEZE_BACK = 0.93      # ... and back to this much is over
SQUEEZE_MIN_S = 0.15
SQUEEZE_NEAR_HIT_S = 0.6  # a squeeze counts when it starts this close to a hit (or with the fish inside)
LOCK_WINDOW_S = 0.35     # the bar is checked against the clicks over this long
LOCK_MIN_S = 0.3         # the bar going against the clicks this long is a lock (fling, stagger, freeze)
LOCK_LEAD_S = 0.12       # the bar's speed going into the window is measured over this long before it
LOCK_OFF = 0.07          # the bar this far (track widths) short of where the clicks should have put it ...
LOCK_SHARE = 0.6         # ... and more than this share of what the clicks alone should have moved it
REVERSE_MIN_S = 0.5      # progress falling this long with the fish in the bar is a reversal
REVERSE_DROP = 0.03
EFFECT_GRACE_S = 0.4     # learning stays paused this long after an effect ends
RECENT_HIT_S = 0.4       # a big drop this soon after a hit is the hit, not a new reel
CLOSING_FROM, CLOSING_TO = 0.75, 0.15  # nearly full to empty is the reel closing on a catch, not an attack
SETTLE_S = 0.5           # a drop only counts once the reel has gone on this long after it, still lower
SETTLE_RISE = 0.6        # ... rising from the new level no faster than this per second (a misread snaps back)
START_QUIET_S = 0.5      # drops in a reel's first moments are the reel sliding in, not attacks
MIN_EVENTS = 1           # a reel with at least this many attacks was a boss fight

KINDS = {
    "hit": "progress taken",
    "squeeze": "bar shrunk",
    "lock": "bar locked or slowed",
    "reverse": "progress reversed",
    "warning": "attack warning",
}


@dataclass
class BossEvent:
    kind: str                 # hit, squeeze, lock, reverse
    at: float                 # when it started (monotonic seconds)
    progress: float = 0.0     # progress when it started
    amount: float = 0.0       # hit: progress lost; squeeze: share of the bar taken; lock/reverse: 0
    duration: float = 0.0     # squeeze, lock, reverse: how long it lasted
    bar_span: tuple[float, float] | None = None   # where the bar was (track shares)

    def describe(self) -> str:
        if self.kind == "hit":
            return f"took {self.amount * 100:.0f}% progress at {self.progress * 100:.0f}%"
        if self.kind == "squeeze":
            return f"shrank the bar {self.amount * 100:.0f}% for {self.duration:.1f} s"
        if self.kind == "lock":
            return f"locked or slowed the bar for {self.duration:.1f} s"
        if self.kind == "reverse":
            return f"reversed progress for {self.duration:.1f} s"
        return self.kind


@dataclass
class BossReel:
    """What one reel's boss did: its attacks, the warnings that came before them, and the dodges."""
    events: list[BossEvent] = field(default_factory=list)
    warnings: list["Warning"] = field(default_factory=list)   # warnings that a hit followed
    dodges: int = 0           # times the bar was moved out of a known warning's way
    dodged: int = 0           # ... and no hit came while it was
    duration: float = 0.0

    @property
    def is_boss(self) -> bool:
        # Progress taken (or reversed) is the sure sign. A lock alone can also be the bar misread for a
        # while (it looks like it ignores the clicks), so on its own it only pauses learning for a moment.
        return sum(1 for e in self.events if e.kind in ("hit", "reverse")) >= MIN_EVENTS

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for e in self.events:
            out[e.kind] = out.get(e.kind, 0) + 1
        return out

    def summary(self) -> str:
        parts = [f"{n} {KINDS.get(k, k)}" for k, n in sorted(self.counts().items())]
        if self.dodges:
            parts.append(f"dodged {self.dodged} of {self.dodges} warned attacks")
        return ", ".join(parts) if parts else "nothing"


class BossWatcher:
    """Watches one reel for a boss's attacks. Feed it every frame's readings (track shares)."""

    def __init__(self, spotter: "WarningSpotter | None" = None):
        self.spotter = spotter
        self.reel = BossReel()
        self._start: float | None = None
        self._prog: list[tuple[float, float]] = []          # (time, progress) lately
        self._pending_hit: tuple[float, float, float, int] | None = None   # (t, before, after, agree)
        # Drops confirmed by a few frames, waiting to be sure: (t, before, after, bar). A drop at the
        # very end of a reel (it closing) or one the progress snaps back from (something drawn over
        # the progress bar) never becomes an attack.
        self._unsettled: list[tuple[float, float, float, tuple[float, float] | None]] = []
        self._last_hit: float | None = None
        self._widths: list[float] = []
        self._usual: float | None = None
        self._squeeze: BossEvent | None = None
        self._squeeze_low: float = 1.0
        self._motion: list[tuple[float, float, bool, bool]] = []  # (t, bar center, held, at wall)
        self.push, self.fall = 2.2, 2.2      # how hard the clicks move this rod's bar (BarModel), track widths/s²
        self._lock_from: float | None = None
        self._rev_from: tuple[float, float] | None = None   # (time, progress) a drain started from
        self._rev_low = 1.0
        self._last_progress: float | None = None
        self._effect_until = 0.0
        self._fish_in: list[tuple[float, bool]] = []
        self._dodge: tuple[float, float, "Warning"] | None = None
        self._dodge_hit = False

    # ------------------------------------------------------------ progress
    def note_progress(self, now: float, progress: float | None, bar: tuple[float, float] | None = None) -> None:
        """A progress reading. Spots hits: a big drop in a blink that the next frames agree with."""
        if self._start is None:
            self._start = now
        if progress is None:
            return
        self._settle(now, progress)
        ph = self._pending_hit
        if ph is not None:
            t0, before, after, agree = ph
            if abs(progress - after) <= HIT_AGREE or progress < after:
                agree += 1
                after = min(after, progress)
                if agree >= HIT_CONFIRM:
                    self._pending_hit = None
                    self._hit(t0, before, before - after, bar)
                else:
                    self._pending_hit = (t0, before, after, agree)
            else:
                self._pending_hit = None          # it came back: a misread
        recent = [(t, p) for t, p in self._prog if now - t <= HIT_WITHIN_S]
        if recent and self._pending_hit is None and now - self._start >= START_QUIET_S:
            top = max(p for _, p in recent)
            if top - progress >= HIT_DROP:
                self._pending_hit = (now, top, progress, 0)
                self._prog = []
        self._prog.append((now, progress))
        self._prog = [(t, p) for t, p in self._prog if now - t <= 1.0]

    def _hit(self, at: float, before: float, amount: float, bar: tuple[float, float] | None) -> None:
        """A drop the next frames agreed with. It waits (see _settle) before it counts."""
        if before >= CLOSING_FROM and before - amount <= CLOSING_TO:
            return            # caught: the game empties the bar as the reel slides away
        self._unsettled.append((at, before, before - amount, bar))
        self._effect_until = max(self._effect_until, at + EFFECT_GRACE_S)

    def _settle(self, now: float, progress: float) -> None:
        keep = []
        for at, before, after, bar in self._unsettled:
            if progress > after + SETTLE_RISE * (now - at) + HIT_AGREE:
                # Back up faster than progress can fill: the low readings were wrong (an effect
                # over the progress bar), not an attack.
                log.debug("Progress dropped from %.0f%% to %.0f%% and came straight back: a misread, not an "
                          "attack", before * 100, after * 100)
            elif now - at >= SETTLE_S:
                self._commit(at, before, before - after, bar)
            else:
                keep.append((at, before, after, bar))
        self._unsettled = keep

    def _commit(self, at: float, before: float, amount: float, bar: tuple[float, float] | None) -> None:
        self._last_hit = at
        ev = BossEvent("hit", at, before, amount, bar_span=bar)
        self.reel.events.append(ev)
        log.info("Boss attack: %s", ev.describe())
        if self._dodge is not None:
            self._dodge_hit = True
        if self.spotter is not None:
            self.spotter.hit(at, bar)

    def recent_hit(self, now: float) -> bool:
        """A hit (or a drop that is turning into one) just now: a big drop is the boss, not a new reel."""
        if self._pending_hit is not None and now - self._pending_hit[0] <= RECENT_HIT_S:
            before, after = self._pending_hit[1], self._pending_hit[2]
            if not (before >= CLOSING_FROM and after <= CLOSING_TO):
                return True
        if any(now - at <= RECENT_HIT_S + SETTLE_S for at, *_x in self._unsettled):
            return True
        return self._last_hit is not None and now - self._last_hit <= RECENT_HIT_S

    # ------------------------------------------------------------ bar and fish
    def update(self, now: float, fish: float | None, bar_left: float | None, bar_right: float | None,
               held: bool, progress: float | None = None) -> None:
        """One frame: where the fish and bar were read (None: not read), and the button state
        since the last frame."""
        if self._start is None:
            self._start = now
        bar_ok = bar_left is not None and bar_right is not None and bar_right > bar_left
        if bar_ok:
            self._width(now, bar_right - bar_left, fish, bar_left, bar_right)
            center = (bar_left + bar_right) / 2
            at_wall = bar_left <= 0.01 or bar_right >= 0.99
            self._motion.append((now, center, held, at_wall))
            self._motion = [m for m in self._motion if now - m[0] <= LOCK_WINDOW_S + LOCK_LEAD_S + 0.05]
            self._lock(now)
        if fish is not None and bar_ok:
            self._fish_in.append((now, bar_left <= fish <= bar_right))
            self._fish_in = [f for f in self._fish_in if now - f[0] <= REVERSE_MIN_S + 0.1]
        if progress is not None:
            self._last_progress = progress
            self._reverse(now, progress)

    def _width(self, now: float, w: float, fish: float | None, left: float, right: float) -> None:
        if self._usual is None or self._squeeze is None and abs(w - self._usual) <= 0.08 * self._usual:
            self._widths = (self._widths + [w])[-30:]
            if len(self._widths) >= 8:
                self._usual = sorted(self._widths)[len(self._widths) // 2]
            return
        usual = self._usual
        sq = self._squeeze
        if sq is None:
            if w <= SQUEEZE_AT * usual:
                inside = fish is not None and left <= fish <= right
                near_hit = self._last_hit is not None and abs(now - self._last_hit) <= SQUEEZE_NEAR_HIT_S
                if inside or near_hit or self.recent_hit(now):
                    self._squeeze = BossEvent("squeeze", now, bar_span=(left, right))
                    self._squeeze_low = w / usual
            return
        self._squeeze_low = min(self._squeeze_low, w / usual)
        self._effect_until = max(self._effect_until, now + EFFECT_GRACE_S)
        if w >= SQUEEZE_BACK * usual:
            sq.duration = now - sq.at
            sq.amount = 1 - self._squeeze_low
            self._squeeze = None
            if sq.duration >= SQUEEZE_MIN_S:
                self.reel.events.append(sq)
                log.info("Boss attack: %s", sq.describe())

    def _lock(self, now: float) -> None:
        """The bar not doing what the clicks should make it do: flung, staggered or frozen.

        From the bar's speed just before, and how hard holding (or letting go) moves this rod's
        bar, the macro knows where the bar should be after a moment of steady clicking. Far off
        from that, the wrong way, for a while: something else has hold of the bar."""
        m = [x for x in self._motion if now - x[0] <= LOCK_WINDOW_S]
        lead = [x for x in self._motion if LOCK_WINDOW_S < now - x[0] <= LOCK_WINDOW_S + LOCK_LEAD_S]
        if len(m) < 4 or len(lead) < 2 or m[-1][0] - m[0][0] < LOCK_WINDOW_S * 0.8 \
                or any(x[3] for x in m + lead):
            self._end_lock(now)
            return
        states = {x[2] for x in m + lead}
        if len(states) != 1:
            self._end_lock(now)            # the clicks changed: nothing steady to check against
            return
        a = self.push if states.pop() else -self.fall
        v0 = (m[0][1] - lead[0][1]) / max(1e-3, m[0][0] - lead[0][0])
        dt = m[-1][0] - m[0][0]
        expected = v0 * dt + 0.5 * a * dt * dt
        moved = m[-1][1] - m[0][1]
        off = (expected - moved) * (1 if a > 0 else -1)      # how far short of (or against) the clicks
        if off > max(LOCK_OFF, LOCK_SHARE * abs(0.5 * a * dt * dt)):
            if self._lock_from is None:
                self._lock_from = m[0][0]
            self._effect_until = max(self._effect_until, now + EFFECT_GRACE_S)
        else:
            self._end_lock(now)

    def _end_lock(self, now: float) -> None:
        if self._lock_from is None:
            return
        dur = now - self._lock_from
        if dur >= LOCK_MIN_S:
            ev = BossEvent("lock", self._lock_from, duration=dur)
            self.reel.events.append(ev)
            log.info("Boss attack: %s", ev.describe())
        self._lock_from = None

    def _reverse(self, now: float, progress: float) -> None:
        recent = [i for t, i in self._fish_in if now - t <= REVERSE_MIN_S]
        inside = bool(recent) and sum(recent) >= 0.85 * len(recent)
        if not inside:
            self._end_reverse(now, progress)
            return
        if self._rev_from is None:
            self._rev_from, self._rev_low = (now, progress), progress
            return
        if progress > self._rev_from[1]:
            self._end_reverse(now, self._rev_low)
            self._rev_from, self._rev_low = (now, progress), progress   # a drain starts from the top
            return
        t0, p0 = self._rev_from
        low = min(progress, self._rev_low)
        self._rev_low = low
        if progress > low + 0.01:
            # Filling as it should (again): a drain long enough before this was a reversal.
            self._end_reverse(now, low)
            self._rev_from, self._rev_low = (now, progress), progress
        elif p0 - progress >= REVERSE_DROP and now - t0 >= REVERSE_MIN_S:
            self._effect_until = max(self._effect_until, now + EFFECT_GRACE_S)

    def _end_reverse(self, now: float, progress: float) -> None:
        if self._rev_from is None:
            return
        t0, p0 = self._rev_from
        self._rev_from, self._rev_low = None, 1.0
        hit_in_it = self._last_hit is not None and self._last_hit >= t0 - 0.05
        if p0 - progress >= REVERSE_DROP and now - t0 >= REVERSE_MIN_S and not hit_in_it \
                and self._pending_hit is None:
            ev = BossEvent("reverse", t0, p0, p0 - progress, duration=now - t0)
            self.reel.events.append(ev)
            log.info("Boss attack: %s", ev.describe())

    # ------------------------------------------------------------ what the engine asks
    @property
    def squeezed(self) -> bool:
        return self._squeeze is not None

    def effect_on(self, now: float) -> bool:
        """An attack is changing how the bar behaves right now: don't learn the rod from it."""
        return (self._squeeze is not None or self._lock_from is not None or now <= self._effect_until
                or self._pending_hit is not None or bool(self._unsettled))

    def look(self, img, track_rows: tuple[int, int], track_x: tuple[int, int], scale: float, now: float) -> None:
        """Checks the strip around the reel for an attack's warning (see WarningSpotter)."""
        if self.spotter is not None:
            self.spotter.look(img, track_rows, track_x, scale, now)

    def steer_target(self, now: float, fish: float, bar_left: float, bar_right: float) -> float:
        """Where to aim the bar: the fish, unless a warning the macro has learned is marking a spot
        the bar is on (or about to be). Then the nearest place just clear of it."""
        if self.spotter is None:
            return fish
        danger = self.spotter.danger(now)
        if danger is None:
            if self._dodge is not None:
                self._end_dodge()
            return fish
        a, b, w = danger
        half = max(0.01, (bar_right - bar_left) / 2)
        margin = 0.02
        lo, hi = a - half - margin, b + half + margin        # bar centers that would be hit
        if not (lo < fish < hi or lo < (bar_left + bar_right) / 2 < hi):
            return fish
        if self._dodge is None:
            self._dodge = (a, b, w)
            self._dodge_hit = False
            self.reel.dodges += 1
            log.info("Boss attack warning at %.0f-%.0f%% of the reel: moving the bar out of its way",
                     a * 100, b * 100)
        left_ok, right_ok = lo >= half, hi <= 1 - half
        if left_ok and (not right_ok or abs(fish - lo) <= abs(fish - hi)):
            return lo
        if right_ok:
            return hi
        return fish

    def _end_dodge(self) -> None:
        if self._dodge is not None and not self._dodge_hit:
            self.reel.dodged += 1
        self._dodge = None
        self._dodge_hit = False

    def finish(self, now: float) -> BossReel:
        if self._unsettled:
            # Drops in the reel's last moments: the reel ending (caught or lost), not attacks.
            log.debug("%d progress drop(s) right at the end of the reel: the reel closing, not attacks",
                      len(self._unsettled))
            self._unsettled = []
        self._pending_hit = None
        if self._squeeze is not None:
            self._width(now, self._usual or 1.0, None, 0.0, 1.0)
        self._end_lock(now)
        if self._last_progress is not None:
            self._end_reverse(now, min(self._rev_low, self._last_progress))
        self._end_dodge()
        self.reel.duration = now - (self._start or now)
        if self.spotter is not None:
            self.reel.warnings = self.spotter.confirmed_now()
        return self.reel


# ------------------------------------------------------------------ warnings around the reel
WARN_DOWN = 4             # the strip is checked at a quarter of its size: fast, and small sparkles drop out
WARN_DIFF = 38            # how much brighter or more colorful than the strip's recent look counts as new
WARN_MIN_AREA = 90        # new things at least this big (full-size pixels at 1080p) can be a warning
WARN_BG_RATE = 0.08       # how fast the strip's look follows the scene (water, light, effects)
WARN_LEAD = (0.2, 2.2)    # a hit this long after a warning showed is that warning's attack
WARN_MAX_AGE_S = 2.5      # a warning showing longer than this is part of the scene
SEEN_KEEP_S = 1.2         # a warning is remembered this long after it went (a hit is only sure 0.5 s later)
SOAK_RATE = 0.5           # ... and is soaked into the strip's usual look this fast
HUE_MATCH = 14            # warnings with hues this close (OpenCV 0-180 scale) are the same kind
CONFIRM_HITS = 2          # a warning kind must come before a hit this often before the bar dodges it
TRUST_SHARE = 0.3         # ... and at least this share of the times it showed
MAX_BLOBS = 24            # the biggest this many new things in a frame are looked at
TRACK_PAD = 4             # rows this close to the track belong to the reel itself


@dataclass
class Warning:
    """A kind of attack warning: where it shows (above, below or beside the reel) and its color."""
    zone: str                  # above, below, left, right
    hue: float                 # OpenCV hue 0-180
    sat: float                 # 0-255
    val: float                 # 0-255
    hits: int = 0              # times a hit followed it
    seen: int = 0              # times it showed
    owner: str = field(default="", compare=False)   # the boss it was learned from (in the book)
    idx: int = field(default=-1, compare=False)

    def matches(self, zone: str, hue: float, sat: float, val: float) -> bool:
        if zone != self.zone:
            return False
        if self.sat < 50 or sat < 50:           # white or grey: hue means nothing, go by brightness
            return abs(val - self.val) <= 45 and abs(sat - self.sat) <= 60
        d = abs(hue - self.hue)
        return min(d, 180 - d) <= HUE_MATCH

    @property
    def trusted(self) -> bool:
        # Came before hits a few times, and isn't something that mostly shows with no hit after it
        # (that is the scene, not an attack).
        return self.hits >= CONFIRM_HITS and self.hits >= TRUST_SHARE * self.seen

    def to_json(self) -> dict:
        return {"zone": self.zone, "hue": round(self.hue, 1), "sat": round(self.sat, 1), "val": round(self.val, 1),
                "hits": self.hits, "seen": self.seen}

    @classmethod
    def from_json(cls, d: dict) -> "Warning | None":
        try:
            return cls(str(d["zone"]), float(d["hue"]), float(d["sat"]), float(d["val"]),
                       int(d.get("hits", 0)), int(d.get("seen", 0)))
        except (KeyError, TypeError, ValueError):
            return None


@dataclass
class _Seen:
    first: float
    last: float
    zone: str
    span: tuple[float, float]      # track shares it covers
    hue: float
    sat: float
    val: float
    known: "Warning | None" = None
    credited: bool = False


class WarningSpotter:
    """Finds things that suddenly show up in the strip around the reel (above it, below it, or past
    its ends) and learns which of them come right before a hit. Those are a boss's attack warnings:
    once one has come before hits a few times, its next showing marks where the attack will land."""

    def __init__(self, known: list[Warning] | None = None):
        self.known = list(known or [])
        self.learned: list[Warning] = []       # new kinds seen before a hit on this reel
        self._bg: np.ndarray | None = None
        self._seen: list[_Seen] = []
        self._shape: tuple[int, int] | None = None

    def look(self, img, track_rows: tuple[int, int], track_x: tuple[int, int], scale: float, now: float) -> None:
        if img is None or getattr(img, "ndim", 0) != 3:
            return
        import cv2
        h, w = img.shape[:2]
        small = cv2.resize(img[:, :, :3], (max(1, w // WARN_DOWN), max(1, h // WARN_DOWN)),
                           interpolation=cv2.INTER_AREA)
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV).astype(np.float32)
        if self._bg is None or self._bg.shape != hsv.shape:
            self._bg = hsv.copy()
            self._shape = small.shape[:2]
            return
        sv = hsv[:, :, 1:]
        diff = np.max(sv - self._bg[:, :, 1:], axis=2)       # brighter or more colorful than lately
        mask = (diff >= WARN_DIFF).astype(np.uint8)
        top = max(0, (track_rows[0] - int(TRACK_PAD * scale)) // WARN_DOWN)
        bottom = min(mask.shape[0], (track_rows[1] + int(TRACK_PAD * scale)) // WARN_DOWN + 1)
        mask[top:bottom, :] = 0                              # the reel itself (bar, fish, glow)
        # The progress bar sits just under the track and fills as you reel: not a warning.
        pb_top, pb_bottom = bottom, min(mask.shape[0], bottom + max(1, int(52 * scale) // WARN_DOWN))
        mask[pb_top:pb_bottom, :] = 0
        n, labels, stats, _c = cv2.connectedComponentsWithStats(mask, connectivity=8)
        min_area = WARN_MIN_AREA * scale * scale / (WARN_DOWN * WARN_DOWN)
        order = sorted(range(1, n), key=lambda i: -stats[i][4])[:MAX_BLOBS]
        x0, x1 = track_x[0] / WARN_DOWN, track_x[1] / WARN_DOWN
        tw = max(1.0, x1 - x0)
        # The strip's usual look follows the scene, but not under something new: a warning stays
        # "new" for as long as it shows. Something that stays too long is the scene after all, and
        # is soaked into the usual look.
        rate = np.full(mask.shape, WARN_BG_RATE, np.float32)
        for i in order:
            x, y, bw, bh, area = stats[i]
            if area < min_area:
                continue
            cx = x + bw / 2
            if cx < x0:
                zone = "left"
            elif cx > x1:
                zone = "right"
            else:
                zone = "above" if y + bh / 2 < top else "below"
            here = labels == i
            pix = hsv[here]
            hue = float(_circular_mean(pix[:, 0]))
            span = (max(0.0, (x - x0) / tw), min(1.0, (x + bw - x0) / tw))
            if zone == "left":
                span = (0.0, 0.5)
            elif zone == "right":
                span = (0.5, 1.0)
            seen = self._match(now, _Seen(now, now, zone, span, hue, float(pix[:, 1].mean()), float(pix[:, 2].mean())))
            rate[here] = SOAK_RATE if seen is None else 0.0
        self._bg += rate[:, :, None] * (hsv - self._bg)
        self._seen = [s for s in self._seen if now - s.last <= SEEN_KEEP_S]

    def _match(self, now: float, f: _Seen) -> "_Seen | None":
        """Matches a new thing to one already showing, or starts following it. None: it has shown
        too long to be a warning."""
        old = next((s for s in self._seen if now - s.last <= 0.25 and s.zone == f.zone
                    and _overlap(s.span, f.span) > 0 and _same_color(s, f)), None)
        if old is not None:
            old.last, old.span = now, f.span
            return None if now - old.first > WARN_MAX_AGE_S else old
        f.known = next((k for k in self.known + self.learned if k.matches(f.zone, f.hue, f.sat, f.val)), None)
        if f.known is not None:
            f.known.seen += 1
        self._seen.append(f)
        return f

    def hit(self, at: float, bar: tuple[float, float] | None) -> None:
        """A hit landed: every warning that showed a moment before (and, when known, near the bar)
        gets the credit."""
        for s in self._seen:
            lead = at - s.first
            if s.credited or not (WARN_LEAD[0] <= lead <= WARN_LEAD[1]) or s.last < at - 0.3:
                continue
            if bar is not None and s.zone in ("above", "below") and _overlap(s.span, bar) <= 0:
                continue
            s.credited = True
            w = s.known or next((k for k in self.learned if k.matches(s.zone, s.hue, s.sat, s.val)), None)
            if w is None:
                w = Warning(s.zone, s.hue, s.sat, s.val, 0, 1)
                self.learned.append(w)
            w.hits += 1

    def danger(self, now: float) -> tuple[float, float, Warning] | None:
        """The spot a trusted warning showing right now marks (track shares), if any."""
        best = None
        for s in self._seen:
            if s.known is None or not s.known.trusted or now - s.first > WARN_LEAD[1] or now - s.last > 0.15:
                continue
            if s.zone not in ("above", "below"):
                continue                  # side attacks sweep the whole reel: nowhere to dodge to
            if best is None or s.first < best[0]:
                best = (s.first, s.span, s.known)
        if best is None:
            return None
        return best[1][0], best[1][1], best[2]

    def confirmed_now(self) -> list[Warning]:
        return [w for w in self.learned if w.hits > 0]


def _circular_mean(h: np.ndarray) -> float:
    ang = h.astype(np.float64) * (2 * math.pi / 180)
    return (math.degrees(math.atan2(np.sin(ang).mean(), np.cos(ang).mean())) / 2) % 180


def _same_color(a: _Seen, b: _Seen) -> bool:
    if a.sat < 50 or b.sat < 50:
        return abs(a.val - b.val) <= 45
    d = abs(a.hue - b.hue)
    return min(d, 180 - d) <= HUE_MATCH


def _overlap(a: tuple[float, float], b: tuple[float, float]) -> float:
    return min(a[1], b[1]) - max(a[0], b[0])


# ------------------------------------------------------------------ the bosses (wiki data)
@dataclass(frozen=True)
class Boss:
    id: str
    name: str
    group: str
    fish: tuple[str, ...]
    where: str
    does: str
    look_out: str
    macro: str
    hunt: str = ""


@lru_cache(maxsize=1)
def _data() -> dict:
    return json.loads((resource_dir() / "data" / "bosses.json").read_text(encoding="utf-8"))


def catalog() -> tuple[Boss, ...]:
    return tuple(Boss(b["id"], b["name"], b["group"], tuple(b.get("fish", ())), b.get("where", ""),
                      b.get("does", ""), b.get("look_out", ""), b.get("macro", ""), b.get("hunt", ""))
                 for b in _data()["bosses"])


def groups() -> list[tuple[str, str]]:
    return [tuple(g) for g in _data()["groups"]]


def _norm(text: str) -> str:
    return " ".join("".join(c.lower() if c.isalnum() else " " for c in text).split())


def boss_for_fish(name: str) -> Boss | None:
    """The boss a caught fish's name belongs to (a mutation or size word in front is fine)."""
    n = _norm(name)
    if not n:
        return None
    best: tuple[int, Boss] | None = None
    for b in catalog():
        for f in b.fish:
            fn = _norm(f)
            if fn and (n == fn or n.endswith(" " + fn)) and (best is None or len(fn) > best[0]):
                best = (len(fn), b)
    return best[1] if best else None


BOOK_VERSION = 2               # bosses.json format; older files are dropped (see BossBook.load)
UNKNOWN = "Unknown boss"      # a boss fight whose fish got away (or whose name couldn't be read)


# ------------------------------------------------------------------ what was learned, kept on disk
class BossBook:
    """bosses.json in the app's folder: for each fish that fought back, how often each attack came,
    how hard it hit, and the warnings learned before its attacks. Plain JSON, nothing but numbers
    and fish names."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.data: dict[str, dict] = {}
        self._wiped = False
        self.load()
        if self._wiped:
            self.save()

    def load(self) -> None:
        with self.lock:
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8")) if self.path.is_file() else {}
            except (OSError, ValueError) as exc:
                log.warning("Could not read bosses.json (%s); starting fresh.", exc)
                raw = {}
            bosses = raw.get("bosses") if isinstance(raw, dict) else None
            if bosses and int(raw.get("version", 1)) < BOOK_VERSION:
                # Learned by version 1, which took every catch's closing reel and effects over the
                # progress bar for attacks, and learned (and dodged) "warnings" from them. Start over.
                log.info("Forgetting the boss fights learned before Dec 20: most were ordinary catches")
                bosses = {}
                self._wiped = True
            self.data = {str(k): v for k, v in (bosses or {}).items() if isinstance(v, dict)}

    def save(self) -> None:
        with self.lock:
            text = json.dumps({"version": BOOK_VERSION, "bosses": self.data}, indent=1, sort_keys=True)
        tmp = self.path.with_suffix(".json.tmp")
        try:
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            log.warning("Could not save bosses.json: %s", exc)

    def warnings(self) -> list[Warning]:
        """Every warning learned from any boss (mid-reel the fish isn't known yet), each knowing
        which boss it came from, so what this reel shows about it goes back there."""
        out: list[Warning] = []
        with self.lock:
            for key, entry in self.data.items():
                for i, d in enumerate(entry.get("warnings", [])):
                    w = Warning.from_json(d) if isinstance(d, dict) else None
                    if w is not None:
                        w.owner, w.idx = key, i
                        out.append(w)
        return out

    def key_for(self, fish: str | None) -> str:
        if not fish:
            return UNKNOWN
        b = boss_for_fish(fish)
        return b.name if b is not None else fish.strip()[:60]

    def record(self, fish: str | None, reel: BossReel, caught: bool, spotter: WarningSpotter | None = None) -> str:
        """Adds one boss reel to the book under its fish (or Unknown boss). Returns the name used."""
        key = self.key_for(fish)
        with self.lock:
            e = self.data.setdefault(key, {})
            e["reels"] = int(e.get("reels", 0)) + 1
            e["caught"] = int(e.get("caught", 0)) + (1 if caught else 0)
            e["last"] = int(time.time())
            if fish:
                names = set(e.get("fish", []))
                names.add(fish.strip()[:60])
                e["fish"] = sorted(names)[:12]
            ev = e.setdefault("events", {})
            for x in reel.events:
                s = ev.setdefault(x.kind, {"count": 0, "amount": 0.0, "duration": 0.0})
                s["count"] = int(s.get("count", 0)) + 1
                s["amount"] = round(float(s.get("amount", 0.0)) + x.amount, 4)
                s["duration"] = round(float(s.get("duration", 0.0)) + x.duration, 3)
            e["dodges"] = int(e.get("dodges", 0)) + reel.dodges
            e["dodged"] = int(e.get("dodged", 0)) + reel.dodged
            # Warnings: merge new kinds in, and keep the counts of known ones (the spotter moved them on).
            ws = [w for w in (Warning.from_json(d) for d in e.get("warnings", []) if isinstance(d, dict)) if w]
            for w in reel.warnings:
                same = next((o for o in ws if o.matches(w.zone, w.hue, w.sat, w.val)), None)
                if same is None:
                    ws.append(w)
                else:
                    same.hits = max(same.hits, 0) + w.hits
                    same.seen += w.seen
            e["warnings"] = [w.to_json() for w in ws[:12]]
            # Known warnings that showed (and maybe came before hits) on this reel: their new counts.
            for k in (spotter.known if spotter is not None else []):
                owner = self.data.get(k.owner)
                if owner is None or not (0 <= k.idx < len(owner.get("warnings", []))):
                    continue
                owner["warnings"][k.idx] = k.to_json()
        self.save()
        return key

    def note_known(self, spotter: WarningSpotter) -> None:
        """A reel that wasn't a boss fight still counts the learned warnings that showed on it with no
        hit after: something that shows often without an attack is part of the scene, and stops
        being dodged."""
        changed = False
        with self.lock:
            for k in spotter.known:
                owner = self.data.get(k.owner)
                if owner is None or not (0 <= k.idx < len(owner.get("warnings", []))):
                    continue
                if owner["warnings"][k.idx] != k.to_json():
                    owner["warnings"][k.idx] = k.to_json()
                    changed = True
        if changed:
            self.save()

    def entry(self, name: str) -> dict | None:
        with self.lock:
            e = self.data.get(name)
            return json.loads(json.dumps(e)) if e is not None else None

    def names(self) -> list[str]:
        with self.lock:
            return list(self.data)

    def reset(self) -> None:
        with self.lock:
            self.data = {}
        self.save()


def describe_entry(e: dict) -> str:
    """One line on what was learned about a boss, for the Boss fights tab and the log."""
    reels = int(e.get("reels", 0))
    if not reels:
        return "Not met yet."
    caught = int(e.get("caught", 0))
    parts = [f"Fought {reels} time{'s' if reels != 1 else ''}, caught {caught}."]
    ev = e.get("events", {})
    for kind in ("hit", "squeeze", "lock", "reverse"):
        s = ev.get(kind)
        if not s or not s.get("count"):
            continue
        n = int(s["count"])
        if kind == "hit":
            parts.append(f"{n} attack{'s' if n != 1 else ''} took {float(s['amount']) / n * 100:.0f}% progress on average.")
        elif kind == "squeeze":
            parts.append(f"Bar shrunk {n} time{'s' if n != 1 else ''}, by {float(s['amount']) / n * 100:.0f}% for "
                         f"{float(s['duration']) / n:.1f} s on average.")
        elif kind == "lock":
            parts.append(f"Bar locked or slowed {n} time{'s' if n != 1 else ''} ({float(s['duration']) / n:.1f} s).")
        else:
            parts.append(f"Progress reversed {n} time{'s' if n != 1 else ''}.")
    ws = [w for w in (Warning.from_json(d) for d in e.get("warnings", []) if isinstance(d, dict)) if w]
    trusted = [w for w in ws if w.trusted]
    if ws:
        parts.append(f"Learned {len(ws)} warning look{'s' if len(ws) != 1 else ''}"
                     + (f", {len(trusted)} sure enough to dodge" if trusted else ", still checking them") + ".")
    if int(e.get("dodges", 0)):
        parts.append(f"Dodged {int(e.get('dodged', 0))} of {int(e['dodges'])} warned attacks.")
    return " ".join(parts)


_book: BossBook | None = None
_book_lock = threading.Lock()


def book() -> BossBook:
    """The app's one BossBook (the engine writes it, the Boss fights tab reads it)."""
    global _book
    with _book_lock:
        if _book is None:
            from fisch_macro import paths
            _book = BossBook(paths.bosses_file())
        return _book

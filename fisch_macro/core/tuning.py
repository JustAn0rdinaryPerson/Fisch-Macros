"""Self-tuning: the macro notices its own mistakes and slowly dials in each rod.

How it works, in plain words:
- While reeling, `ReelWatcher` follows the fish and your bar and counts
  mistakes: the bar overshooting the fish, the bar reacting too slowly when
  the fish darts away, and twitchy holding while the fish is already inside.
- After each catch, `RodTuner.learn_reel` nudges the reel settings a small
  step against the most common mistake (less sensitivity after overshoots,
  more after slow reactions, a wider dead zone for twitching).
- Fish behave differently (calm, fast, erratic), so each kind of fish gets its
  own learned values. The kind is worked out from how the fish moves in the
  first moments of the reel, so it is known before the fish's name is.
- Perfect cast timing is learned the same way from whether the bar flashed
  green after letting go.

Safety rails:
- Every learned value stays inside fixed bounds around the rod's own setting
  (sensitivity 0.5x to 2x, dead zone 0.5x to 2x, small prediction changes).
- If the success rate drops after changes, the values go back to the best
  ones seen so far.
- Learning can be locked (keep using, stop changing) or turned off, and reset.

Learned values live in learned.json in the app's data folder, one entry per
profile and rod + enchant combination, so switching rods never mixes them up.
Nothing here touches the screen, the mouse or the network.
"""
from __future__ import annotations

import json
import logging
import math
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from fisch_macro.core import rods
from fisch_macro.core.reel import DEFAULT_DELAY, DEFAULT_FALL, DEFAULT_PUSH, DELAYS, PUSH_RANGE, BarModel

log = logging.getLogger("fisch_macro")
BAR_SCAN_MAX = 0.95     # a bar scan this wide (share of the track) read the track, not the bar

VERSION = 1
MAX_FISH = 400            # fish names kept per rod in learned.json
FISH_KINDS = ("calm", "fast", "erratic")
KIND_LABELS = {"calm": "Calm fish", "fast": "Fast fish", "erratic": "Jumpy fish"}
CLASSIFY_AFTER_S = 0.8          # watch the fish this long before deciding what kind it is
# Fish speed is measured in track widths per second. These are first guesses, to be checked
# against real reels: calibration logs what it sees so they can be adjusted.
FAST_SPEED = 0.25
ERRATIC_TURNS = 1.6             # direction changes per second

# Bounds, relative to the profile's own value.
SENS_FACTOR = (0.5, 2.0)
DEAD_FACTOR = (0.5, 2.0)
PRED_OFFSET = (-0.2, 0.4)
SHIFT_S = (-0.05, 0.05)         # Perfect cast: most the worked out moment to let go is moved by results
PAUSE_S = (0.03, 0.2)           # Perfect cast: how long the fill must stop rising before letting go
RATES = {"slow": 0.05, "normal": 0.1, "fast": 0.16}
CALIBRATION_RATE = 0.12
SUCCESS_EMA = 0.2
ROLLBACK_DROP = 0.25            # success this much below the best seen: go back to the best values
ROLLBACK_MIN_REELS = 6          # ...but only after this many reels since the best ones


def combo_key(profile: dict) -> str:
    r = profile.get("rod", {})
    names = rods.enchant_names(r)
    first = rods.find_enchant(names[0]) if names else None
    if first is not None and first.sovereign:
        # A Keeperbound rod: the Sovereign enchant and its affixes (one per pillar).
        return " | ".join([r.get("name", "") or "?", first.name, "-"] + names[1:])
    parts = [r.get("name", "") or "?", r.get("enchant", "") or "-", r.get("secondary_enchant", "") or "-"]
    return " | ".join(parts)


# ------------------------------------------------------------------ watching a reel
@dataclass
class ReelReport:
    """What happened during one reel."""
    reel_s: float = 0.0
    frames: int = 0
    inside_frac: float = 0.0
    overshoots: int = 0         # the bar went past the fish and lost it
    slow: int = 0               # the fish got away from a bar that was too slow to follow
    outside_s: float = 0.0      # time the fish spent outside the bar
    toggles_per_s: float = 0.0  # hold / release switches per second while the fish was inside
    fish_speed: float = 0.0     # median fish speed, track widths per second
    fish_turns: float = 0.0     # fish direction changes per second
    kind: str = "calm"
    bar_frac: float = 0.0       # bar width / track width, as measured

    @property
    def mistakes(self) -> dict[str, int]:
        return {"overshoot": self.overshoots, "too slow": self.slow}


class ReelWatcher:
    """Follows one reel frame by frame. Plain math, so it is easy to test."""

    def __init__(self):
        self.t0: float | None = None
        self.last_t = 0.0
        self.frames = 0
        self.inside_frames = 0
        self.overshoots = 0
        self.slow = 0
        self.outside_s = 0.0
        self.toggles = 0
        self.inside_s = 0.0
        self._was_inside: bool | None = None
        self._held: bool | None = None
        self._bar_v = 0.0
        self._fish_v = 0.0
        self._last_bar: float | None = None
        self._last_fish: float | None = None
        self._speeds: list[float] = []
        self._turns = 0
        self._last_dir = 0
        self._bar_fracs: list[float] = []
        self.kind: str | None = None

    def update(self, t: float, fish_x: float, bar_left: float, bar_right: float, held: bool,
               track_left: float, track_right: float) -> None:
        width = max(1.0, track_right - track_left)
        if self.t0 is None:
            self.t0 = self.last_t = t
        dt = max(1e-3, t - self.last_t)
        center = (bar_left + bar_right) / 2
        half = max(1.0, (bar_right - bar_left) / 2)
        if self._last_bar is not None:
            self._bar_v = 0.6 * self._bar_v + 0.4 * (center - self._last_bar) / dt
            fv = (fish_x - self._last_fish) / dt
            self._fish_v = 0.6 * self._fish_v + 0.4 * fv
            self._speeds.append(abs(fv) / width)
            d = 0 if abs(fv) / width < 0.05 else (1 if fv > 0 else -1)
            if d and self._last_dir and d != self._last_dir:
                self._turns += 1
            if d:
                self._last_dir = d
        self._last_bar, self._last_fish = center, fish_x
        self._bar_fracs.append((bar_right - bar_left) / width)

        error = fish_x - center
        inside = abs(error) <= half
        self.frames += 1
        if inside:
            self.inside_frames += 1
            self.inside_s += dt
            if self._held is not None and held != self._held:
                self.toggles += 1
        else:
            self.outside_s += dt
            if self._was_inside:
                side = 1 if error > 0 else -1
                # The bar was heading away from the side the fish left on: it went past the fish.
                if self._bar_v * side < -0.15 * width:
                    self.overshoots += 1
                else:
                    self.slow += 1
        self._was_inside = inside
        self._held = held
        self.last_t = t
        if self.kind is None and t - self.t0 >= CLASSIFY_AFTER_S and len(self._speeds) >= 5:
            self.kind = self.classify()

    def classify(self) -> str:
        speed, turns = self.fish_stats()
        if turns >= ERRATIC_TURNS:
            return "erratic"
        if speed >= FAST_SPEED:
            return "fast"
        return "calm"

    def fish_stats(self) -> tuple[float, float]:
        if not self._speeds:
            return 0.0, 0.0
        s = sorted(self._speeds)
        span = max(1e-3, self.last_t - (self.t0 or self.last_t))
        return s[len(s) // 2], self._turns / span

    def report(self) -> ReelReport:
        span = max(1e-3, self.last_t - (self.t0 or self.last_t))
        speed, turns = self.fish_stats()
        fracs = sorted(self._bar_fracs)
        return ReelReport(
            reel_s=span, frames=self.frames, inside_frac=self.inside_frames / max(1, self.frames),
            overshoots=self.overshoots, slow=self.slow, outside_s=self.outside_s,
            toggles_per_s=self.toggles / max(1e-3, self.inside_s), fish_speed=speed, fish_turns=turns,
            kind=self.kind or self.classify(), bar_frac=fracs[len(fracs) // 2] if fracs else 0.0)


# ------------------------------------------------------------------ learned values
@dataclass
class ReelTune:
    """Learned reel values for one kind of fish, kept relative to the profile's settings."""
    sens_factor: float = 1.0
    pred_offset: float = 0.0
    dead_factor: float = 1.0
    reels: int = 0
    success: float = -1.0          # moving average of caught (1) or lost (0); -1 until the first reel
    best: dict | None = None       # the values with the best success so far
    since_best: int = 0

    def values(self) -> dict:
        return {"sens_factor": self.sens_factor, "pred_offset": self.pred_offset, "dead_factor": self.dead_factor}


@dataclass
class CastTune:
    pause_s: float = 0.07
    casts: int = 0
    perfect: int = 0
    shift_s: float = 0.0           # let go this much later than worked out, from how this rod's casts came out


@dataclass
class FishLog:
    """What has been seen of one fish species with this rod."""
    caught: int = 0
    lost: int = 0
    heaviest_kg: float = 0.0
    speed: float = 0.0             # moving average of fish speed (for telling fish apart later)
    turns: float = 0.0
    kinds: dict = field(default_factory=dict)


@dataclass
class RodState:
    key: str
    reel: dict = field(default_factory=lambda: {k: ReelTune() for k in FISH_KINDS})
    cast: CastTune = field(default_factory=CastTune)
    fish: dict = field(default_factory=dict)
    colors: dict = field(default_factory=dict)     # measured during calibration
    bar_frac: float = 0.0
    push: float = 0.0              # how hard holding pushes this rod's bar right (track widths / s^2)
    fall: float = 0.0              # how hard letting go pulls it left
    delay: float = 0.0             # seconds from a press to the bar on screen reacting to it
    physics_samples: int = 0
    bar_colors: list = field(default_factory=list)   # the reel bar's own colors, from a scan
    look: dict = field(default_factory=dict)         # the rod's reel look (core/reellook.py), as saved
    power_look: dict = field(default_factory=dict)   # the cast power bar's look (core/castlook.py)
    shake_look: dict = field(default_factory=dict)   # the shake button's look (core/castlook.py)
    zone_color: str = ""                             # the Perfect zone's color, agreed on by several casts
    preset: dict = field(default_factory=dict)       # {"from", "source", "checked"} if started from a preset
    calibrated_at: float = 0.0
    updated_at: float = 0.0

    def to_json(self) -> dict:
        return {
            "reel": {k: vars(v) for k, v in self.reel.items()},
            "cast": vars(self.cast),
            "fish": {k: vars(v) for k, v in self.fish.items()},
            "colors": self.colors, "bar_frac": self.bar_frac,
            "push": self.push, "fall": self.fall, "delay": self.delay, "physics_samples": self.physics_samples,
            "bar_colors": self.bar_colors, "look": self.look, "preset": self.preset,
            "power_look": self.power_look, "shake_look": self.shake_look, "zone_color": self.zone_color,
            "calibrated_at": self.calibrated_at, "updated_at": self.updated_at,
        }

    @classmethod
    def from_json(cls, key: str, d: dict) -> RodState:
        st = cls(key)
        for k in FISH_KINDS:
            raw = (d.get("reel") or {}).get(k)
            if isinstance(raw, dict):
                st.reel[k] = _load(ReelTune, raw)
        if isinstance(d.get("cast"), dict):
            st.cast = _load(CastTune, d["cast"])
        for name, raw in (d.get("fish") or {}).items():
            if isinstance(raw, dict) and isinstance(name, str):
                st.fish[name[:60]] = _load(FishLog, raw)
        if len(st.fish) > MAX_FISH:
            # Before names had to be real fish, every misread catch message added an entry.
            keep = sorted(st.fish.items(), key=lambda kv: -(kv[1].caught + kv[1].lost))[:MAX_FISH]
            st.fish = dict(keep)
        if isinstance(d.get("colors"), dict):
            st.colors = {k: v for k, v in d["colors"].items() if isinstance(k, str) and isinstance(v, str)}
        st.bar_frac = _num(d.get("bar_frac"), 0.0)
        st.push = _num(d.get("push"), 0.0)
        st.fall = _num(d.get("fall"), 0.0)
        st.delay = _num(d.get("delay"), 0.0)
        st.physics_samples = int(_num(d.get("physics_samples"), 0))
        if isinstance(d.get("bar_colors"), list):
            st.bar_colors = [c for c in d["bar_colors"] if isinstance(c, str) and _is_hex(c)][:3]
        if isinstance(d.get("look"), dict):
            from fisch_macro.core.reellook import ReelLook
            look = ReelLook.from_json(d["look"])          # checked value by value
            st.look = look.to_json() if look else {}
            if look is None and d["look"]:
                st.bar_colors, st.bar_frac = [], 0.0      # scanned from the same readings
        from fisch_macro.core.castlook import PowerLook, ShakeLook
        power = PowerLook.from_json(d.get("power_look"))      # checked value by value
        st.power_look = power.to_json() if power else {}
        shake = ShakeLook.from_json(d.get("shake_look"))
        st.shake_look = shake.to_json() if shake else {}
        zc = d.get("zone_color")
        st.zone_color = zc if isinstance(zc, str) and _is_hex(zc) else ""
        pre = d.get("preset")
        if isinstance(pre, dict) and isinstance(pre.get("from"), str):
            st.preset = {"from": pre["from"][:120], "source": "bundled" if pre.get("source") == "bundled" else "file",
                         "checked": pre.get("checked") is True}
        st.calibrated_at = _num(d.get("calibrated_at"), 0.0)
        st.updated_at = _num(d.get("updated_at"), 0.0)
        st.clamp()
        return st

    def clamp(self) -> None:
        """Keeps every learned value inside its bounds, also after a hand edit of learned.json."""
        for t in self.reel.values():
            t.sens_factor = _clamp(t.sens_factor, *SENS_FACTOR)
            t.dead_factor = _clamp(t.dead_factor, *DEAD_FACTOR)
            t.pred_offset = _clamp(t.pred_offset, *PRED_OFFSET)
            if not isinstance(t.best, dict):
                t.best = None
        self.cast.pause_s = _clamp(self.cast.pause_s, *PAUSE_S)
        self.cast.shift_s = _clamp(self.cast.shift_s, *SHIFT_S)
        for name in ("push", "fall"):
            v = getattr(self, name)
            setattr(self, name, _clamp(v, *PUSH_RANGE) if v else 0.0)
        self.delay = _clamp(self.delay, DELAYS[0], DELAYS[-1]) if self.delay else 0.0


def _is_hex(c: str) -> bool:
    return len(c) == 7 and c[0] == "#" and all(ch in "0123456789abcdefABCDEF" for ch in c[1:])


def _rgb(v) -> tuple[int, int, int] | None:
    """A color given as "#RRGGBB" or three numbers from 0 to 255, as (r, g, b). None: not a color."""
    if isinstance(v, str):
        return (int(v[1:3], 16), int(v[3:5], 16), int(v[5:7], 16)) if _is_hex(v) else None
    try:
        r, g, b = (int(c) for c in v)
    except (TypeError, ValueError, OverflowError):
        return None
    return (r, g, b) if all(0 <= c <= 255 for c in (r, g, b)) else None


def _num(v, default: float) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else default


def _load(kind, raw: dict):
    obj = kind()
    for k, default in vars(kind()).items():
        if k not in raw:
            continue
        v = raw[k]
        if isinstance(default, (int, float)) and not isinstance(default, bool):
            setattr(obj, k, type(default)(_num(v, default)))
        elif isinstance(default, dict) or default is None:
            setattr(obj, k, v if isinstance(v, dict) else default)
    return obj


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


class RodTuner:
    """Learned values for one profile + rod combination, used by the engine during a session.
    Safe to call from the fishing thread: every change goes through a lock."""

    def __init__(self, store: LearningStore, profile_name: str, profile: dict, calibrating: bool = False):
        self.store = store
        self.profile_name = profile_name
        self.profile = profile
        learning = profile.get("learning", {})
        self.mode = learning.get("mode", "learn")          # learn, locked, off
        self.rate = CALIBRATION_RATE if calibrating else RATES.get(learning.get("speed", "normal"), 0.06)
        self.calibrating = calibrating
        self.state = store.state(profile_name, combo_key(profile))
        self.samples: dict[str, list] = {}

    @property
    def lock(self) -> threading.RLock:
        return self.store.lock

    @property
    def learning(self) -> bool:
        return self.mode == "learn" or self.calibrating

    # -------------------------------------------------------------- reading
    def reel_params(self, kind: str | None) -> dict:
        """Reel settings to use for this kind of fish (None: not known yet), already within bounds."""
        reel = self.profile.get("reel", {})
        base = {"sensitivity": reel.get("sensitivity", 0.5), "prediction": reel.get("prediction", 0.2),
                "dead_zone_px": reel.get("dead_zone_px", 8)}
        if self.mode == "off" or kind not in FISH_KINDS:
            if self.mode != "off" and kind is None:
                # Not known yet: start from the average of the kinds that have been learned.
                with self.lock:
                    seen = [t for t in self.state.reel.values() if t.reels]
                    if seen:
                        return self._apply(base, ReelTune(
                            sum(t.sens_factor for t in seen) / len(seen),
                            sum(t.pred_offset for t in seen) / len(seen),
                            sum(t.dead_factor for t in seen) / len(seen)))
            return base
        with self.lock:
            return self._apply(base, self.state.reel[kind])

    @staticmethod
    def _apply(base: dict, t: ReelTune) -> dict:
        return {"sensitivity": round(_clamp(base["sensitivity"] * t.sens_factor, 0.05, 3.0), 3),
                "prediction": round(_clamp(base["prediction"] + t.pred_offset, 0.0, 1.0), 3),
                "dead_zone_px": round(_clamp(base["dead_zone_px"] * t.dead_factor, 1.0, 60.0), 1)}

    def perfect_pause_s(self, default: float) -> float:
        if self.mode == "off":
            return default
        with self.lock:
            return self.state.cast.pause_s if self.state.cast.casts else default

    # -------------------------------------------------------------- learning
    def learn_reel(self, rep: ReelReport, caught: bool) -> list[str]:
        """Adjusts the values for this kind of fish. Returns plain-language notes on what changed."""
        notes: list[str] = []
        if rep.frames < 10 or not self.learning:
            return notes
        with self.lock:
            t = self.state.reel[rep.kind]
            t.reels += 1
            t.success = (1.0 if caught else 0.0) if t.success < 0 else \
                (1 - SUCCESS_EMA) * t.success + SUCCESS_EMA * (1.0 if caught else 0.0)
            t.since_best += 1
            rate = self.rate * (2 if not caught else 1)
            per_s = 1 / max(1.0, rep.reel_s)
            over, slow = rep.overshoots * per_s, rep.slow * per_s
            label = KIND_LABELS[rep.kind].lower()
            if over > 0.08 and over > 1.5 * slow:
                t.sens_factor = _clamp(t.sens_factor * (1 - rate), *SENS_FACTOR)
                t.pred_offset = _clamp(t.pred_offset + rate / 2, *PRED_OFFSET)
                notes.append(f"Overshot {rep.overshoots}x: calmer reel for {label}")
            elif slow > 0.08 and slow > 1.5 * over:
                t.sens_factor = _clamp(t.sens_factor * (1 + rate), *SENS_FACTOR)
                notes.append(f"Too slow {rep.slow}x: quicker reel for {label}")
            if rep.inside_frac >= 0.85 and rep.toggles_per_s > 8:
                t.dead_factor = _clamp(t.dead_factor * (1 + rate), *DEAD_FACTOR)
                notes.append(f"Twitchy while on the fish: wider dead zone for {label}")
            elif rep.inside_frac < 0.6 and t.dead_factor > 1.0:
                t.dead_factor = _clamp(t.dead_factor * (1 - rate), *DEAD_FACTOR)

            # Safety: remember the best values, and go back to them if things got worse.
            if t.reels >= 4:
                if t.best is None or t.success >= t.best.get("success", 0):
                    t.best = {**t.values(), "success": t.success}
                    t.since_best = 0
                elif t.since_best >= ROLLBACK_MIN_REELS and t.success < t.best["success"] - ROLLBACK_DROP:
                    t.sens_factor = _clamp(t.best["sens_factor"], *SENS_FACTOR)
                    t.pred_offset = _clamp(t.best["pred_offset"], *PRED_OFFSET)
                    t.dead_factor = _clamp(t.best["dead_factor"], *DEAD_FACTOR)
                    t.since_best = 0
                    notes.append(f"Catches dropped, went back to the best values for {label}")
            if rep.bar_frac:
                self.state.bar_frac = rep.bar_frac if not self.state.bar_frac else \
                    0.8 * self.state.bar_frac + 0.2 * rep.bar_frac
            self.state.updated_at = time.time()
        self.store.save_soon()
        return notes

    def cast_shift(self) -> float:
        with self.lock:
            return 0.0 if self.mode == "off" else self.state.cast.shift_s

    def learn_cast_shift(self, late_s: float) -> str:
        """A cast let go at the worked out moment came out this many seconds late (early: below 0)."""
        if not self.learning:
            return ""
        with self.lock:
            c = self.state.cast
            c.shift_s = _clamp(c.shift_s - 0.4 * late_s, *SHIFT_S)
            shift = c.shift_s
        self.store.save_soon()
        return (f"The cast was {abs(late_s) * 1000:.0f} ms {'late' if late_s > 0 else 'early'}: letting go "
                f"{abs(shift) * 1000:.0f} ms {'later' if shift > 0 else 'sooner'} than worked out from now on")

    def learn_cast(self, perfect: bool | None, trigger: str) -> str:
        """trigger: "pause" (let go when the fill stopped rising) or "drop" (let go once it started
        dropping). A miss after "drop" means letting go was late; after "pause" it was early."""
        if perfect is None or not self.learning:
            return ""
        note = ""
        with self.lock:
            c = self.state.cast
            c.casts += 1
            c.perfect += int(perfect)
            if not perfect:
                step = 0.01 if self.rate < 0.1 else 0.02
                if trigger == "drop":
                    c.pause_s = _clamp(c.pause_s - step, *PAUSE_S)
                    note = f"Cast was late: letting go sooner ({c.pause_s * 1000:.0f} ms)"
                elif trigger == "pause":
                    c.pause_s = _clamp(c.pause_s + step, *PAUSE_S)
                    note = f"Cast was early: waiting a bit longer ({c.pause_s * 1000:.0f} ms)"
            self.state.updated_at = time.time()
        self.store.save_soon()
        return note

    def record_fish(self, name: str, kg: float | None, caught: bool, rep: ReelReport | None) -> None:
        name = (name or "").strip()[:60]
        if not name:
            return
        with self.lock:
            if name not in self.state.fish and len(self.state.fish) >= MAX_FISH:
                return
            f = self.state.fish.setdefault(name, FishLog())
            if caught:
                f.caught += 1
            else:
                f.lost += 1
            if kg:
                f.heaviest_kg = max(f.heaviest_kg, float(kg))
            if rep is not None and rep.frames >= 10:
                n = f.caught + f.lost
                f.speed += (rep.fish_speed - f.speed) / n
                f.turns += (rep.fish_turns - f.turns) / n
                f.kinds[rep.kind] = f.kinds.get(rep.kind, 0) + 1
        self.store.save_soon()

    # -------------------------------------------------------------- bar physics and scan
    def bar_model(self) -> BarModel:
        """How this rod's bar moves, as measured on earlier reels (defaults the first time)."""
        with self.lock:
            st = self.state
            if self.mode == "off" or not st.physics_samples:
                return BarModel()
            return BarModel(st.push or DEFAULT_PUSH, st.fall or DEFAULT_FALL, st.delay or DEFAULT_DELAY)

    def learn_physics(self, model: BarModel) -> str:
        """Keeps what this reel measured about the bar. Measuring is not guessing, so it is kept
        even when learning is locked; it is only skipped when self-tuning is off."""
        if self.mode == "off" or model.samples < 2:
            return ""
        with self.lock:
            st = self.state
            if not st.physics_samples:
                st.push, st.fall = model.push, model.fall
            else:
                w = min(0.5, model.samples / (model.samples + st.physics_samples))
                st.push += (model.push - st.push) * w
                st.fall += (model.fall - st.fall) * w
            st.delay = model.delay if not st.delay else st.delay + 0.3 * (model.delay - st.delay)
            st.physics_samples = min(10_000, st.physics_samples + model.samples)
            st.clamp()
            st.updated_at = time.time()
            note = f"Bar measured: holding pushes {st.push:.2f}, letting go pulls {st.fall:.2f}, " \
                   f"a press shows after {st.delay * 1000:.0f} ms"
        self.store.save_soon()
        return note

    def bar_colors(self) -> list[str]:
        with self.lock:
            if self.state.bar_frac >= BAR_SCAN_MAX:
                return []       # that scan read the whole track as the bar: its colors are the scene's
            return list(self.state.bar_colors)

    def save_bar_scan(self, colors: list[str], bar_frac: float) -> None:
        """A scan of this rod's reel bar: its colors and how wide it is."""
        if bar_frac >= BAR_SCAN_MAX:
            return              # the whole track read as the bar: not a scan of the bar
        with self.lock:
            if colors:
                self.state.bar_colors = [c for c in colors if _is_hex(c)][:3]
            if bar_frac > 0:
                self.state.bar_frac = bar_frac
            self.state.updated_at = time.time()
        self.store.save_soon()

    # -------------------------------------------------------------- reel look
    def reel_look(self):
        """This rod's learned reel look (core/reellook.py), or None before calibration."""
        from fisch_macro.core.reellook import ReelLook
        with self.lock:
            raw = dict(self.state.look)
        look = ReelLook.from_json(raw) if raw else None
        return look if look is not None and look.ready else None

    def drop_look(self) -> None:
        """Forgets this rod's learned reel look (it was learned on the wrong thing)."""
        with self.lock:
            self.state.look = {}
            self.state.updated_at = time.time()
        self.store.save_soon()

    def save_look(self, look) -> None:
        with self.lock:
            self.state.look = look.to_json()
            self.state.updated_at = time.time()
        self.store.save_soon()

    def save_cast_looks(self, power: dict | None = None, shake: dict | None = None) -> None:
        """The learned power bar and shake button looks (core/castlook.py)."""
        with self.lock:
            if power:
                self.state.power_look = dict(power)
            if shake:
                self.state.shake_look = dict(shake)
            self.state.updated_at = time.time()
        self.store.save_soon()

    def save_zone_color(self, color: str) -> None:
        """The Perfect zone's color, measured cleanly on several casts (core/castlook.py)."""
        if not _is_hex(color):
            return
        with self.lock:
            self.state.zone_color = color
            self.state.updated_at = time.time()
        self.store.save_soon()

    # -------------------------------------------------------------- calibration
    def sample(self, what: str, value) -> None:
        """Calibration: collects measured colors, as (r, g, b) or "#RRGGBB". They are all kept as
        (r, g, b): the two mixed could not be compared, which crashed the end of a calibration and
        lost its colors. Anything that is not a color is left out."""
        if self.calibrating:
            value = _rgb(value)
            if value is None:
                log.debug("Calibration: left out a measurement of %s that is not a color", what)
                return
            with self.lock:
                self.samples.setdefault(what, []).append(value)

    def finish_calibration(self) -> dict[str, str]:
        """Median of each sampled color. Returns {setting path: "#RRGGBB"} to save in the profile."""
        out: dict[str, str] = {}
        with self.lock:
            for path, values in self.samples.items():
                if not path.startswith(("detection.", "casting.")) or len(values) < 3:
                    continue
                chans = list(zip(*values))
                med = [sorted(c)[len(c) // 2] for c in chans]
                out[path] = "#{:02X}{:02X}{:02X}".format(*med[:3])
            self.state.colors.update(out)
            self.state.calibrated_at = time.time()
        self.store.save_soon()
        return out


class LearningStore:
    """learned.json: every profile's learned values. Written in the background, a little at a time."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.data: dict[str, dict[str, RodState]] = {}
        self._dirty = False
        self._timer: threading.Timer | None = None
        self.load()

    def load(self) -> None:
        with self.lock:
            self.data = {}
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8")) if self.path.is_file() else {}
            except (OSError, ValueError) as exc:
                log.warning("Could not read learned.json (%s); starting fresh. The old file is kept as "
                            "learned.json.bad.", exc)
                try:
                    self.path.replace(self.path.with_suffix(".json.bad"))
                except OSError:
                    pass
                raw = {}
            for prof, combos in (raw.get("profiles") or {}).items():
                if not isinstance(combos, dict):
                    continue
                self.data[prof] = {k: RodState.from_json(k, v) for k, v in combos.items() if isinstance(v, dict)}

    def state(self, profile: str, key: str) -> RodState:
        with self.lock:
            return self.data.setdefault(profile, {}).setdefault(key, RodState(key))

    def peek(self, profile: str, key: str) -> RodState | None:
        with self.lock:
            return self.data.get(profile, {}).get(key)

    def reset(self, profile: str, key: str | None = None) -> None:
        """Forgets the learned values (for one rod combination, or all of a profile's)."""
        with self.lock:
            if key is None:
                self.data.pop(profile, None)
            else:
                self.data.get(profile, {}).pop(key, None)
        self.save()

    def rename_profile(self, old: str, new: str) -> None:
        with self.lock:
            if old in self.data:
                self.data[new] = self.data.pop(old)
        self.save()

    def save_soon(self) -> None:
        with self.lock:
            self._dirty = True
            if self._timer is None:
                self._timer = threading.Timer(2.0, self.save)
                self._timer.daemon = True
                self._timer.start()

    def save(self) -> None:
        with self.lock:
            self._timer = None
            self._dirty = False
            doc = {"version": VERSION,
                   "profiles": {p: {k: s.to_json() for k, s in combos.items()} for p, combos in self.data.items()}}
            text = json.dumps(doc, indent=1, sort_keys=True)
        tmp = self.path.with_suffix(".tmp")
        try:
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            log.warning("Could not save learned.json: %s", exc)

    def flush(self) -> None:
        with self.lock:
            timer, dirty = self._timer, self._dirty
        if timer:
            timer.cancel()
        if dirty or timer:
            self.save()

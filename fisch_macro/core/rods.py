"""Rod and enchant data, and how they turn into suggested macro settings.

The data lives in fisch_macro/data/rods.json and enchants.json so it can be
updated by hand when the game adds rods. See docs/rods.md.

The suggestions are starting points worked out from the stats the wiki
lists. They will be tuned once the fishing loop is tested in game.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from functools import lru_cache

from fisch_macro.paths import resource_dir

STAT_KEYS = ("lure_speed", "luck", "control", "resilience", "progress_speed")


BASE_BAR = 0.30       # the reel bar is 30% of the track at 0 control (official wiki)
MAX_LURE = 99         # lure speed above 99% has no extra effect (official wiki)


def _f(value) -> float:
    return math.inf if value == "inf" else float(value)


@dataclass(frozen=True)
class Rod:
    name: str
    lure_speed: float
    luck: float
    control: float
    resilience: float
    progress_speed: float
    max_kg: float | None
    slashes: bool = False
    big_shake_button: bool = False
    wiki: str = ""


@dataclass(frozen=True)
class Enchant:
    name: str
    category: str
    slot: str
    lure_speed: float
    luck: float
    control: float
    resilience: float
    progress_speed: float
    effect: str
    affects_reel: bool = False


@dataclass
class Combined:
    rod: Rod
    enchants: list[Enchant]
    lure_speed: float = 0
    luck: float = 0
    control: float = 0
    resilience: float = 0
    progress_speed: float = 0
    max_kg: float | None = None
    infusion: int = 0
    notes: list[str] = field(default_factory=list)


@dataclass
class Suggestion:
    values: dict[str, object]
    reasons: list[str]


@lru_cache(maxsize=1)
def _raw(name: str) -> dict:
    return json.loads((resource_dir() / "data" / name).read_text(encoding="utf-8"))


def _stats(d: dict) -> dict:
    d = dict(d)
    for key in STAT_KEYS:
        d[key] = _f(d[key])
    return d


@lru_cache(maxsize=1)
def rods() -> list[Rod]:
    return [Rod(**_stats(r)) for r in _raw("rods.json")["rods"]]


@lru_cache(maxsize=4)
def enchants(slot: str | None = None) -> list[Enchant]:
    items = [Enchant(**_stats(e)) for e in _raw("enchants.json")["enchants"]]
    return [e for e in items if slot is None or e.slot in (slot, "both")]


def sources() -> dict[str, str]:
    return {"rods": _raw("rods.json")["_source"], "enchants": _raw("enchants.json")["_source"],
            "rods_retrieved": _raw("rods.json")["_retrieved"],
            "enchants_retrieved": _raw("enchants.json")["_retrieved"]}


def find_rod(name: str) -> Rod:
    for r in rods():
        if r.name == name:
            return r
    for r in rods():
        if r.name == "Flimsy Rod":
            return r
    return rods()[0]


def find_enchant(name: str) -> Enchant | None:
    if not name:
        return None
    for e in enchants():
        if e.name == name:
            return e
    return None


INFUSION_MIN, INFUSION_MAX = -5, 30


def infuse(value: float, percent: float) -> float:
    """A rod base stat after Mella's infusion: every affected stat changes by the same percentage."""
    return value * (1 + percent / 100)


def combine(rod_name: str, enchant: str = "", secondary: str = "", infusion: float = 0) -> Combined:
    """The rod's stats with its infusion (base stats only, as on the wiki) plus both enchants."""
    rod = find_rod(rod_name)
    picked = [e for e in (find_enchant(enchant), find_enchant(secondary)) if e]
    pct = max(INFUSION_MIN, min(INFUSION_MAX, int(infusion or 0)))
    out = Combined(rod, picked, infusion=pct)
    for key in STAT_KEYS:
        base = infuse(getattr(rod, key), pct)
        setattr(out, key, base + sum(getattr(e, key) for e in picked))
    for key in ("lure_speed", "luck", "resilience", "progress_speed"):
        if not math.isinf(getattr(out, key)):
            setattr(out, key, round(getattr(out, key), 2))
    out.control = round(out.control, 3)
    out.max_kg = None if rod.max_kg is None else infuse(rod.max_kg, pct)
    if pct:
        word = "improved" if pct > 0 else "hindered"
        out.notes.append(f"Mella's infusion {word} {rod.name}'s base stats by {pct:+d}% (enchants are not infused).")
    if rod.slashes:
        out.notes.append(f"{rod.name} slashes or stuns the fish while reeling.")
    if rod.big_shake_button:
        out.notes.append(f"{rod.name} has a bigger shake button.")
    for e in picked:
        if e.affects_reel:
            out.notes.append(f"{e.name} changes the reel minigame: {e.effect}")
    return out


def bar_fraction(control: float) -> float:
    """Width of your reel bar as a fraction of the track."""
    return max(0.05, min(1.0, BASE_BAR + control))


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def suggest(c: Combined) -> Suggestion:
    """Turns combined rod stats into setting values for the casting, shake and reel groups."""
    reasons: list[str] = []
    values: dict[str, object] = {}

    # Lure speed: lure time is Tbase * (1 - lure/100), capped at 99% (official wiki).
    lure = min(c.lure_speed, MAX_LURE)
    factor = (1 - lure / 100) if lure >= 0 else (1 + min(-lure, 400) / 100)
    wait = int(round(_clamp(60 * factor, 10, 300) / 5) * 5)
    values["casting.max_wait_s"] = wait
    capped = " (anything above 99% does nothing extra)" if c.lure_speed > MAX_LURE else ""
    reasons.append(f"Lure speed {_fmt(c.lure_speed)}%{capped}: wait up to {wait} s for a bite.")

    values["shake.click_delay_ms"] = 20 if c.rod.big_shake_button else 30
    if c.rod.big_shake_button:
        reasons.append("Bigger shake button: clicks can come a little sooner.")

    # Control: the bar is 30% of the track plus control. A wider bar tolerates more drift.
    bar = bar_fraction(c.control)
    dead = int(round(_clamp(8 * bar / BASE_BAR, 2, 40)))
    values["reel.dead_zone_px"] = dead

    # Resilience: higher means the fish moves less, so the bar can react more gently.
    res = _clamp(c.resilience, -100, 100)
    sens = 0.5 * (1 - res / 200) * (BASE_BAR / bar) ** 0.5
    values["reel.sensitivity"] = round(round(_clamp(sens, 0.1, 2.0) / 0.05) * 0.05, 2)

    jumpy = c.resilience < 0 or bar < BASE_BAR
    values["reel.controller"] = "pd" if jumpy else "proportional"
    values["reel.prediction"] = 0.4 if jumpy else 0.2
    reasons.append(
        f"Control {c.control:+g} gives a bar {round(bar * 100)}% of the track; resilience {_fmt(c.resilience)}%: "
        f"{'PD controller with more prediction, since the fish is harder to hold' if jumpy else 'proportional controller'}, "
        f"sensitivity {values['reel.sensitivity']}, dead zone {dead} px.")

    # Progress speed: how fast the reel fills. Faster fill means a shorter timeout is safe.
    prog = _clamp(c.progress_speed, -50, 400)
    reel_timeout = int(round(_clamp(45 / (1 + prog / 100), 15, 180) / 5) * 5)
    values["reel.timeout_s"] = reel_timeout
    if c.progress_speed:
        reasons.append(f"Progress speed {_fmt(c.progress_speed)}%: reel timeout {reel_timeout} s.")
    return Suggestion(values, reasons)


def _fmt(value: float) -> str:
    if math.isinf(value):
        return "+inf" if value > 0 else "-inf"
    return f"{value:+g}"

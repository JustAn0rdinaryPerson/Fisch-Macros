"""Rod and enchant data, and how they turn into suggested macro settings.

The data lives in fisch_macro/data/rods.json and enchants.json so it can be
updated by hand when the game adds rods. See docs/rods.md.

The suggestions are starting points worked out from the stats the wiki
lists. They will be tuned once the fishing loop is tested in game.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache

from fisch_macro.paths import resource_dir

STAT_KEYS = ("lure_speed", "luck", "control", "resilience", "progress_speed")


@dataclass(frozen=True)
class Rod:
    name: str
    lure_speed: float
    luck: float
    control: float
    resilience: float
    progress_speed: float
    max_kg: float | None
    ability: str
    big_shake_button: bool = False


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
    reel_note: str = ""


@dataclass
class Combined:
    rod: Rod
    enchants: list[Enchant]
    lure_speed: float = 0
    luck: float = 0
    control: float = 0
    resilience: float = 0
    progress_speed: float = 0
    notes: list[str] = field(default_factory=list)


@dataclass
class Suggestion:
    values: dict[str, object]
    reasons: list[str]


@lru_cache(maxsize=1)
def _raw(name: str) -> dict:
    return json.loads((resource_dir() / "data" / name).read_text(encoding="utf-8"))


def rods() -> list[Rod]:
    return [Rod(**r) for r in _raw("rods.json")["rods"]]


def enchants(slot: str | None = None) -> list[Enchant]:
    items = [Enchant(**e) for e in _raw("enchants.json")["enchants"]]
    return [e for e in items if slot is None or e.slot == slot]


def sources() -> dict[str, str]:
    return {"rods": _raw("rods.json")["_source"], "enchants": _raw("enchants.json")["_source"],
            "rods_retrieved": _raw("rods.json")["_retrieved"],
            "enchants_retrieved": _raw("enchants.json")["_retrieved"]}


def find_rod(name: str) -> Rod:
    for r in rods():
        if r.name == name:
            return r
    return rods()[0]


def find_enchant(name: str) -> Enchant | None:
    if not name:
        return None
    for e in enchants():
        if e.name == name:
            return e
    return None


def combine(rod_name: str, enchant: str = "", secondary: str = "") -> Combined:
    rod = find_rod(rod_name)
    picked = [e for e in (find_enchant(enchant), find_enchant(secondary)) if e]
    out = Combined(rod, picked)
    for key in STAT_KEYS:
        setattr(out, key, getattr(rod, key) + sum(getattr(e, key) for e in picked))
    out.control = round(out.control, 3)
    for e in picked:
        if e.reel_note:
            out.notes.append(f"{e.name}: {e.reel_note}")
    if rod.ability:
        out.notes.insert(0, f"{rod.name}: {rod.ability}")
    return out


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def suggest(c: Combined) -> Suggestion:
    """Turns combined rod stats into setting values for the casting, shake and reel groups."""
    reasons: list[str] = []
    values: dict[str, object] = {}

    # Lure speed: how fast fish bite. Faster lure means a shorter wait is enough.
    lure = max(c.lure_speed, -90)
    wait = round(_clamp(60 / (1 + lure / 100), 15, 300) / 5) * 5
    values["casting.max_wait_s"] = int(wait)
    reasons.append(f"Lure speed {c.lure_speed:+g}%: wait up to {wait} s for a bite.")

    # Shake: the wiki says lure speed above 99% skips shaking.
    if c.lure_speed >= 100:
        values["shake.timeout_s"] = 3
        reasons.append("Lure speed is 100% or more, so this rod skips shaking: shake timeout set to 3 s.")
    else:
        values["shake.timeout_s"] = 15
        if c.rod.big_shake_button:
            values["shake.click_delay_ms"] = 20
            reasons.append("This rod has a bigger shake button, so clicks can be a little quicker.")

    # Control: size of your reel bar. A bigger bar can tolerate a wider dead zone.
    dead = int(round(_clamp(8 * (1 + c.control * 3), 2, 40)))
    values["reel.dead_zone_px"] = dead

    # Resilience: higher means the fish moves less, so the bar can react more gently.
    res = _clamp(c.resilience, -100, 100)
    sens = 0.5 * (1 - res / 200) * (1 - _clamp(c.control, -0.5, 0.5) * 0.6)
    values["reel.sensitivity"] = round(_clamp(sens, 0.1, 2.0) / 0.05) * 0.05
    values["reel.sensitivity"] = round(values["reel.sensitivity"], 2)

    jumpy = c.resilience < 0 or c.control < 0
    values["reel.controller"] = "pd" if jumpy else "proportional"
    values["reel.prediction"] = 0.4 if jumpy else 0.2
    reasons.append(
        f"Control {c.control:+g} and resilience {c.resilience:+g}%: "
        f"{'PD controller with more prediction, since the fish is harder to hold' if jumpy else 'proportional controller'}, "
        f"sensitivity {values['reel.sensitivity']}, dead zone {dead} px.")

    # Progress speed: how fast the reel fills. Faster fill means a shorter timeout is safe.
    reel_timeout = int(round(_clamp(45 / (1 + max(c.progress_speed, -50) / 100), 15, 180) / 5) * 5)
    values["reel.timeout_s"] = reel_timeout
    if c.progress_speed:
        reasons.append(f"Progress speed {c.progress_speed:+g}%: reel timeout {reel_timeout} s.")
    return Suggestion(values, reasons)

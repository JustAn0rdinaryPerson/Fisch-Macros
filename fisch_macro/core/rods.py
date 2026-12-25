"""Rod and enchant data, and how they turn into suggested macro settings.

The data lives in fisch_macro/data/rods.json and enchants.json so it can be
updated by hand when the game adds rods. See docs/rods.md.

The suggestions are starting points worked out from the stats the wiki
lists. They will be tuned once the fishing loop is tested in game.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from functools import lru_cache

from fisch_macro.core import passives
from fisch_macro.paths import resource_dir

STAT_KEYS = ("lure_speed", "luck", "control", "resilience", "progress_speed")


BASE_BAR = 0.30       # the reel bar is 30% of the track at 0 control (official wiki)
MAX_LURE = 99         # lure speed above 99% has no extra effect (official wiki)


# Sovereign enchants fill both enchant slots (the rod becomes Keeperbound). Next to one, each of the
# Statue of Sovereignty's three affix pillars can add one affix (official wiki, Enchanting page).
PILLARS = ("twisted", "quest", "limited")
PILLAR_NAMES = {"twisted": "Twisted pillar", "quest": "Quest pillar", "limited": "Limited pillar"}


def _f(value) -> float:
    if value == "inf":
        return math.inf
    if value == "-inf":
        return -math.inf
    return float(value)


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
    pillar: str = ""      # affixes only: twisted, quest or limited
    event: str = ""       # limited enchants: the event they belong to (only "Fischmas" so far)

    @property
    def sovereign(self) -> bool:
        return self.slot == "sovereign"

    @property
    def fills_both(self) -> bool:
        """Takes the primary and the secondary slot, so no other enchant fits: the Sovereign enchants, and the
        ones the wiki lists as "Primary & Secondary" (Northstar and Eldritch)."""
        return self.slot in ("both", "sovereign")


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

    @property
    def keeperbound(self) -> bool:
        """The rod has a Sovereign enchant (which takes both enchant slots)."""
        return any(e.sovereign for e in self.enchants)

    @property
    def bar(self) -> float:
        """Width of the reel bar as a share of the track, from the combined control."""
        return bar_fraction(self.control)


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


@lru_cache(maxsize=8)
def enchants(slot: str | None = None) -> list[Enchant]:
    """Every enchant, or those that fit one slot: primary, secondary, sovereign or affix. An enchant that fills
    both slots (Northstar, Eldritch) is picked as the main one, so it counts as primary and never as secondary."""
    items = [Enchant(**_stats(e)) for e in _raw("enchants.json")["enchants"]]
    if slot == "primary":
        return [e for e in items if e.slot in ("primary", "both")]
    return [e for e in items if slot is None or e.slot == slot]


def main_enchants() -> list[Enchant]:
    """What the main enchant picker offers: primary enchants, then the Sovereign ones."""
    return enchants("primary") + enchants("sovereign")


def affixes(pillar: str) -> list[Enchant]:
    return [e for e in enchants("affix") if e.pillar == pillar]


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


def pick(enchant: str = "", secondary: str = "", affix_names=()) -> tuple[list[Enchant], list[str]]:
    """The enchants a rod really has, from what the profile names, and notes about any that were left out.

    A normal rod: a primary enchant plus a secondary one, or one enchant that fills both slots (Northstar,
    Eldritch). A Keeperbound rod: one Sovereign enchant (it takes both slots, so a secondary enchant is switched
    off) plus up to one affix from each of the three pillars.
    """
    main, second = find_enchant(enchant), find_enchant(secondary)
    notes: list[str] = []
    if main is None and second is not None and second.slot == "both":
        notes.append(f"{second.name} takes both enchant slots, so it counts as the main enchant.")
        main, second = second, None
    if main is not None and main.slot not in ("primary", "both", "sovereign"):
        notes.append(f"{main.name} can't be a main enchant, so it was left out.")
        main = None
    if main is not None and main.sovereign:
        picked = [main]
        if second is not None:
            notes.append(f"{main.name} is a Sovereign enchant: it takes both enchant slots, so {second.name} "
                         "is switched off (the rod is Keeperbound).")
        used: set[str] = set()
        for name in affix_names:
            a = find_enchant(name)
            if a is None:
                continue
            if a.slot != "affix" or a.pillar in used:
                notes.append(f"{a.name} doesn't fit a free affix pillar, so it was left out.")
                continue
            used.add(a.pillar)
            picked.append(a)
        return picked, notes
    picked = [main] if main is not None else []
    if second is not None:
        if main is not None and main.fills_both:
            notes.append(f"{main.name} takes both enchant slots, so {second.name} is switched off.")
        elif second.slot == "secondary":
            picked.append(second)
        elif second.slot == "both":
            notes.append(f"{second.name} takes both enchant slots, so it can't go next to {main.name} and was left "
                         f"out. If it is on your rod, pick it as the main enchant.")
        else:
            notes.append(f"{second.name} can't be a secondary enchant, so it was left out.")
    if any(find_enchant(n) for n in affix_names):
        notes.append("Affixes only work next to a Sovereign enchant, so they were left out.")
    return picked, notes


def affix_names(r: dict) -> list[str]:
    """The affixes a profile's rod settings name, in pillar order."""
    return [str(r.get(f"affix_{p}", "") or "") for p in PILLARS]


def combine_profile(r: dict) -> Combined:
    """combine() for a profile's "rod" settings."""
    return combine(r.get("name", ""), r.get("enchant", ""), r.get("secondary_enchant", ""),
                   r.get("infusion", 0), affix_names(r))


def enchant_names(r: dict) -> list[str]:
    """The names of the enchants a profile's rod really uses, main enchant first."""
    picked, _ = pick(r.get("enchant", ""), r.get("secondary_enchant", ""), affix_names(r))
    return [e.name for e in picked]


@lru_cache(maxsize=4096)
def strength(rod_name: str, enchant: Enchant) -> float:
    """How strong this enchant is on this rod: 1.5 for Fischmas enchants on Santa's Wishkeeper, else 1."""
    return passives.active(rod_name).boosts.get(enchant.event, 1.0) if enchant.event else 1.0


@lru_cache(maxsize=4096)
def on_rod(rod_name: str, enchant: Enchant) -> Enchant:
    """The enchant with the stats it gives on this rod, after passives that change enchants."""
    power = strength(rod_name, enchant)
    control = enchant.control * power * passives.active(rod_name).rules.get("enchant_control", 1.0)
    if power == 1 and control == enchant.control:
        return enchant
    return replace(enchant, control=control, **{k: getattr(enchant, k) * power for k in STAT_KEYS if k != "control"})


def combine(rod_name: str, enchant: str = "", secondary: str = "", infusion: float = 0,
            affix_names=()) -> Combined:
    """The rod's stats with its infusion (base stats only, as on the wiki) plus every enchant it has:
    primary + secondary, or a Sovereign enchant + its affixes. Rod passives that always change enchants or stats
    count here too (Fischmas enchants on Santa's Wishkeeper...); passives that come and go only count in the
    Enchant finder (core/gear.py)."""
    rod = find_rod(rod_name)
    picked, pick_notes = pick(enchant, secondary, affix_names)
    pct = max(INFUSION_MIN, min(INFUSION_MAX, int(infusion or 0)))
    out = Combined(rod, picked, infusion=pct)
    passive = passives.active(rod.name, enchants=tuple(e.name for e in picked))
    here = [on_rod(rod.name, e) for e in picked]
    own = passives.enchant_stats(rod.name, tuple(e.name for e in picked))
    for key in STAT_KEYS:
        base = infuse(getattr(rod, key), pct) * own
        setattr(out, key, base + sum(getattr(e, key) for e in here))
    if "control_to_progress" in passive.rules and out.control < passives.HARD_CONTROL:
        out.progress_speed += (passives.HARD_CONTROL - out.control) * passive.rules["control_to_progress"]
        out.control = passives.HARD_CONTROL
    out.control = min(out.control, passive.rules.get("control_max", math.inf))
    if "set_progress" in passive.rules:
        out.progress_speed = passive.rules["set_progress"]
    for key in ("lure_speed", "luck", "resilience", "progress_speed"):
        if math.isnan(getattr(out, key)):     # +inf and -inf together: the rod's own stat wins
            setattr(out, key, infuse(getattr(rod, key), pct))
        if not math.isinf(getattr(out, key)):
            setattr(out, key, round(getattr(out, key), 2))
    out.control = round(out.control, 3)
    out.max_kg = None if rod.max_kg is None else infuse(rod.max_kg, pct)
    if any("infinite max kg" in e.effect.lower() for e in picked):
        out.max_kg = None
    out.notes.extend(pick_notes)
    if pct:
        word = "improved" if pct > 0 else "hindered"
        out.notes.append(f"Mella's infusion {word} {rod.name}'s base stats by {pct:+d}% (enchants are not infused).")
    for e in picked:
        power = strength(rod.name, e)
        if power != 1:
            out.notes.append(f"{rod.name}'s passive makes {e.name} {(power - 1) * 100:.0f}% stronger (a {e.event} enchant).")
    if "enchant_control" in passive.rules and any(e.control for e in picked):
        out.notes.append(f"{rod.name}'s passive counts control from enchants ×{passive.rules['enchant_control']:g}.")
    if own != 1:
        out.notes.append(f"{rod.name}'s passive multiplies its base stats by {own:g} with this enchant.")
    if "control_max" in passive.rules:
        out.notes.append(f"{rod.name}'s control stops at {passive.rules['control_max']:g}.")
    if "set_progress" in passive.rules:
        out.notes.append(f"{rod.name}'s progress speed is always {passive.rules['set_progress']:g}%, whatever the enchants.")
    if rod.slashes:
        out.notes.append(f"{rod.name} slashes or stuns the fish while reeling.")
    if math.isinf(rod.resilience) and rod.resilience < 0:
        out.notes.append(f"{rod.name} has -infinite resilience: resilience enchants and bait make no difference.")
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
    values["reel.controller"] = "smart"
    values["reel.prediction"] = 0.4 if jumpy else 0.2
    reasons.append(
        f"Control {c.control:+g} gives a bar {round(bar * 100)}% of the track; resilience {_fmt(c.resilience)}%: "
        f"smart controller{' with more prediction, since the fish is harder to hold' if jumpy else ''}, "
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

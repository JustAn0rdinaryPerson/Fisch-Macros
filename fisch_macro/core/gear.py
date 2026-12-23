"""Gear guide: the Enchant finder and the accessory list.

The Enchant finder ranks every enchant setup a rod can have (a main enchant plus a secondary one, or a
Sovereign enchant plus up to one affix per pillar) for what the player wants the rod for. It does NOT copy
anyone's "recommended enchants" lists (those go stale after patches): it works the ranking out from the
numbers in rods.json and enchants.json, so it stays right whenever that data is updated.

How a setup is scored
---------------------
Each setup is turned into a handful of "gains" over the bare rod, all in plain units:

    speed      % faster per catch, from lure speed (capped at 99%, like the game) and progress speed,
               using a simple catch-cycle model (see cycle_seconds)
    luck       added Luck %
    weight     added fish weight %
    mut_value  extra sell value % expected from mutations: chance x (the mutation's multiplier - 1)
    mutation   added chance % of a mutation (a fish has at most one, so this tops out at 100)
    shiny      added Shiny/Sparkling chance %
    xp         extra XP, as a % (x1.5 XP = 50)
    duplicate  chance % to catch a second fish
    control    added Control (the reel bar gets wider)
    resilience added Resilience %
    slash      the enchant slashes the fish for extra progress (1 = yes)
    freeze     the enchant freezes the fish (1 = yes)
    max_kg     the setup removes the weight limit (1 = yes)

Every gain is divided by a "typical good amount" (SCALE) and multiplied by how much the chosen goal cares
about it (GOALS). The total is the setup's score. Effects that only work in some weather or after streaks
are counted at about their average.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache

from fisch_macro.core import rods as R
from fisch_macro.paths import resource_dir

FEATURES = ("speed", "luck", "weight", "mut_value", "mutation", "shiny", "xp", "duplicate", "control", "resilience",
            "slash", "freeze", "max_kg")

FEATURE_NAMES = {
    "speed": "Catch speed", "luck": "Luck", "weight": "Fish weight", "mut_value": "Mutation value",
    "mutation": "Mutation chance",
    "shiny": "Shiny / Sparkling", "xp": "XP", "duplicate": "Duplicate fish", "control": "Control (bar size)",
    "resilience": "Resilience", "slash": "Slashes", "freeze": "Freezes", "max_kg": "No weight limit",
}

FEATURE_TIPS = {
    "speed": "How much quicker each catch is: lure speed (up to the game's 99% cap) plus progress speed.",
    "luck": "Luck makes rarer fish more likely, and rarer fish are worth more.",
    "weight": "Heavier fish sell for more and can break weight records.",
    "mut_value": "How much more a catch is worth on average from mutations (chance × the mutation's multiplier).",
    "mutation": "How often a catch comes out mutated, whatever the mutation is worth.",
    "shiny": "Shiny and Sparkling fish sell for more.",
    "xp": "More XP from each catch, for levelling up.",
    "duplicate": "A chance to land a second fish from the same catch.",
    "control": "A wider reel bar is easier to keep on the fish, for you and for the macro.",
    "resilience": "Higher resilience makes the fish fight less, so reeling is steadier.",
    "slash": "Slashing enchants stun the fish and add progress.",
    "freeze": "Freezing enchants hold the fish still for a moment.",
    "max_kg": "Removes the rod's weight limit, so huge fish don't break the line.",
}

# A typical good amount of each gain: one SCALE's worth counts as 1 point before the goal's weighting.
SCALE = {"speed": 20.0, "luck": 50.0, "weight": 30.0, "mut_value": 60.0, "mutation": 20.0, "shiny": 5.0, "xp": 50.0,
         "duplicate": 10.0, "control": 0.15, "resilience": 30.0, "slash": 1.0, "freeze": 1.0, "max_kg": 1.0}


@dataclass(frozen=True)
class Goal:
    key: str
    name: str
    blurb: str
    weights: dict


GOALS = [
    Goal("money", "Most money (high value fish)",
         "Rarer, heavier and mutated fish that sell for the most C$.",
         {"luck": 1.2, "weight": 1.0, "mut_value": 1.0, "shiny": 0.6, "duplicate": 0.8, "speed": 0.4,
          "control": 0.2, "max_kg": 0.3}),
    Goal("speed", "Fastest catches",
         "As many catches per hour as possible: quick bites and quick reels. Good for farming and the macro.",
         {"speed": 1.6, "slash": 0.4, "freeze": 0.2, "control": 0.4, "resilience": 0.2, "duplicate": 0.4}),
    Goal("luck", "Rare fish (luck)",
         "The best odds at legendary, mythical and secret fish, for the bestiary or rare hunts.",
         {"luck": 1.8, "speed": 0.3, "duplicate": 0.3, "control": 0.15}),
    Goal("big", "Biggest fish (weight records)",
         "Heavy fish and record weights, with a rod that won't snap on them.",
         {"weight": 1.6, "max_kg": 0.8, "resilience": 0.5, "control": 0.4, "luck": 0.3}),
    Goal("mutations", "Mutations and shinies",
         "More mutated, Shiny and Sparkling fish, for value or for collecting.",
         {"mutation": 1.4, "mut_value": 0.4, "shiny": 1.0, "duplicate": 0.4, "luck": 0.2, "speed": 0.2}),
    Goal("xp", "Levelling up (XP)",
         "The most XP per hour: XP boosts and fast catches.",
         {"xp": 1.5, "speed": 0.9, "control": 0.2}),
    Goal("easy", "Easy reeling (best for the macro)",
         "A big reel bar and a calm fish, so catches almost never escape.",
         {"control": 1.6, "resilience": 1.0, "speed": 0.4, "freeze": 0.6, "slash": 0.4}),
]
CUSTOM = "custom"


def goal(key: str) -> Goal:
    for g in GOALS:
        if g.key == key:
            return g
    return GOALS[0]


# ----------------------------------------------------------------------------- effects

# Effects whose numbers depend on luck or streaks, counted at about their average.
# Keys are gains (see FEATURES) plus "lure" and "progress" (added to the setup's stats).
AVERAGED = {
    "Abyssal": {"weight": 0.8 * 30 - 0.2 * 40},                       # 80% +30% weight, 20% -40%
    "Flashline": {"progress": 0.25 * 100 + 0.75 * 15},                 # 25% for +100%, else +15%
    "Momentum": {"lure": 20, "resilience": 20, "progress": 20},        # up to 40% while catches are perfect
    "Tenacity": {"lure": 8, "resilience": 8, "progress": 8},           # up to 15%
    "Breezed": {},                                                     # doubled in wind: base numbers only
    "Overclocked": {"progress": 5},                                    # forced progress speed
    "Swift Might": {"progress": 10},
    "Empyrean": {"progress": 10},
    "Vile": {"progress": 10},
    "Tropical": {"progress": 10},
    "Tropical (affix)": {"progress": 5},
    "Starforged Spirit": {"progress": 5},
    "Sub-Zero": {"weight": 1.32 * 10},                                 # x1.1 final weight on top of its +32%
    "Grim": {"progress": 15},                                          # +15% starting progress
    "Crested": {"resilience": 30},                                     # -30% fish movement speed
    "Crested (affix)": {"resilience": 15},
}

_PCT = r"([+-]?\d+(?:\.\d+)?)%"

# A "+X% mutation chance" boost raises the natural mutation chance, which is small, so it is counted as
# GENERIC_SHARE of X as a direct chance. GUESS_MULT stands in for a mutation the effect doesn't name.
GENERIC_SHARE = 0.1
GUESS_MULT = 5.0


@lru_cache(maxsize=1)
def _mutation_table() -> dict[str, float]:
    from fisch_macro.core import worth
    return {n.casefold(): m for n, m in worth.mutations("mutation")}


def _mutation_mult(names: str) -> float:
    """The average sell multiplier of the mutations an effect names ('Lovely, Sweet or Candy')."""
    words = re.sub(r"^(?:one of |a |an )", "", names.strip())
    parts = [p.strip() for p in re.split(r", | or ", words) if p.strip()]
    table = _mutation_table()
    found = [table[p.casefold()] for p in parts if p.casefold() in table]
    return sum(found) / len(found) if found else GUESS_MULT


def effect_gains(text: str) -> dict[str, float]:
    """Gains an effect text describes beyond the flat stats in the data (weight, mutations, XP...)."""
    t = text.replace("−", "-")
    low = t.lower()
    out: dict[str, float] = {}

    def add(key: str, value: float) -> None:
        out[key] = out.get(key, 0.0) + value

    for m in re.finditer(_PCT + r" fish weight", t):
        add("weight", float(m.group(1)))
    for m in re.finditer(_PCT + r" (?:natural |universal )?mutation chance", t, re.I):
        add("mutation", float(m.group(1)) * GENERIC_SHARE)
        add("mut_value", float(m.group(1)) * GENERIC_SHARE * (GUESS_MULT - 1))
    for m in re.finditer(_PCT + r" chance to all mutations", t, re.I):
        add("mutation", float(m.group(1)) * GENERIC_SHARE)
        add("mut_value", float(m.group(1)) * GENERIC_SHARE * (GUESS_MULT - 1))
    # "10% chance for Doomed", "45% chance for Lovely, Sweet or Candy", "25% Electric": one mutation's chance
    for m in re.finditer(r"\+?(\d+(?:\.\d+)?)% (?:base )?chance for (?!\+)((?:one of |a |an )?[A-Z][\w' ]*"
                         r"(?:, [A-Z][\w' ]*)*(?: or [A-Z][\w' ]*)?)", t):
        if "progress" in m.group(2).lower():
            continue
        chance = float(m.group(1))
        add("mutation", chance)
        add("mut_value", chance * (_mutation_mult(m.group(2)) - 1))
    for m in re.finditer(r"(\d+(?:\.\d+)?)% (Electric)\b", t):
        add("mutation", float(m.group(1)))
        add("mut_value", float(m.group(1)) * (_mutation_mult(m.group(2)) - 1))
    for m in re.finditer(_PCT + r" Shiny/Sparkling", t, re.I):
        add("shiny", float(m.group(1)))
    for m in re.finditer(r"x(\d+(?:\.\d+)?) XP", t):
        add("xp_mult", float(m.group(1)))
    for m in re.finditer(r"(\d+(?:\.\d+)?)% (?:\w+ )?duplicate chance|(\d+(?:\.\d+)?)% chance to duplicate", t):
        add("duplicate", float(m.group(1) or m.group(2)))
    for m in re.finditer(r"(\d+(?:\.\d+)?)% chance to catch a duplicate", t):
        add("duplicate", float(m.group(1)))
    for m in re.finditer(_PCT + r" (?:Forced|True) Progress Speed", t):
        add("progress", float(m.group(1)) * 0.5)     # counted at half: on top of normal progress
    if "slash" in low:
        out["slash"] = 1.0
    if "freeze" in low:
        out["freeze"] = 1.0
    if "infinite max kg" in low:
        out["max_kg"] = 1.0
    return out


@lru_cache(maxsize=256)
def enchant_extra(name: str) -> dict[str, float]:
    e = R.find_enchant(name)
    if e is None:
        return {}
    out = effect_gains(e.effect)
    if e.name == "Abyssal":
        out.pop("weight", None)       # the parsed numbers would count both outcomes; use the average
    for key, value in AVERAGED.get(e.name, {}).items():
        out[key] = out.get(key, 0.0) + value
    return out


# ----------------------------------------------------------------------------- catch speed

BITE_S = 30.0     # seconds the fish takes to bite at 0% lure speed (a rough game average)
REEL_S = 20.0     # seconds the reel takes at 0% progress speed
OTHER_S = 4.0     # cast and shake overhead per catch


def lure_factor(lure: float) -> float:
    if math.isinf(lure):
        return 0.01 if lure > 0 else 5.0
    lure = min(lure, R.MAX_LURE)
    return 1 - lure / 100 if lure >= 0 else 1 + min(-lure, 400) / 100


def reel_factor(progress: float) -> float:
    if math.isinf(progress):
        return 0.05 if progress > 0 else 3.0
    return 1 / max(0.33, 1 + progress / 100)


def cycle_seconds(lure: float, progress: float, slash: bool = False) -> float:
    """A rough length of one catch: wait for the bite, reel it in, and the cast and shake."""
    reel = REEL_S * reel_factor(progress) * (0.85 if slash else 1.0)
    return BITE_S * lure_factor(lure) + reel + OTHER_S


# ----------------------------------------------------------------------------- setups

@dataclass
class Setup:
    names: list[str]                 # main (or Sovereign) first, then secondary or affixes
    combined: R.Combined
    gains: dict[str, float]
    points: dict[str, float] = field(default_factory=dict)
    score: float = 0.0
    keeperbound: bool = False
    limited: bool = False            # uses a limited-time event enchant
    alts: list[str] = field(default_factory=list)   # enchants that could take the last one's place, same score

    @property
    def title(self) -> str:
        if not self.names:
            return "No enchants"
        text = " + ".join(self.names)
        return f"{text} (or {' or '.join(self.alts)})" if self.alts else text


def _finite_delta(new: float, old: float) -> float:
    if math.isinf(old):
        return 0.0
    if math.isinf(new):
        return 100.0 if new > 0 else -100.0
    return new - old


def _gains(rod: R.Rod, combined: R.Combined, enchants: list[R.Enchant]) -> dict[str, float]:
    extra: dict[str, float] = {}
    for e in enchants:
        for k, v in enchant_extra(e.name).items():
            if k == "xp_mult":
                extra[k] = extra.get(k, 1.0) * v
            elif k in ("slash", "freeze", "max_kg"):
                extra[k] = max(extra.get(k, 0.0), v)
            else:
                extra[k] = extra.get(k, 0.0) + v
    lure = combined.lure_speed + extra.get("lure", 0.0)
    prog = combined.progress_speed + extra.get("progress", 0.0)
    slash = bool(extra.get("slash")) and not rod.slashes
    base = cycle_seconds(rod.lure_speed, rod.progress_speed, rod.slashes)
    new = cycle_seconds(lure, prog, slash or rod.slashes)
    g = {
        "speed": (base / new - 1) * 100,
        "luck": _finite_delta(combined.luck, rod.luck),
        "weight": extra.get("weight", 0.0),
        "mutation": min(100.0, extra.get("mutation", 0.0)),
        "mut_value": extra.get("mut_value", 0.0) * min(1.0, 100.0 / max(100.0, extra.get("mutation", 0.0))),
        "shiny": extra.get("shiny", 0.0),
        "xp": (extra.get("xp_mult", 1.0) - 1) * 100,
        "duplicate": extra.get("duplicate", 0.0),
        "control": R.bar_fraction(combined.control) - R.bar_fraction(rod.control),
        "resilience": _finite_delta(combined.resilience + extra.get("resilience", 0.0), rod.resilience),
        "slash": 1.0 if slash else 0.0,
        "freeze": extra.get("freeze", 0.0),
        "max_kg": 1.0 if extra.get("max_kg") and rod.max_kg is not None else 0.0,
        "_progress_extra": extra.get("progress", 0.0),
    }
    g["resilience"] = max(-100.0, min(100.0, g["resilience"]))
    g["luck"] = max(-200.0, min(400.0, g["luck"]))
    return g


def score(gains: dict[str, float], weights: dict[str, float]) -> tuple[float, dict[str, float]]:
    points = {}
    for key in FEATURES:
        w = weights.get(key, 0.0)
        v = gains.get(key, 0.0)
        if not v:
            continue
        p = v / SCALE[key]
        if p > 0:
            p = p if p <= 3 else 3 + math.log1p(p - 3)    # very big numbers count a bit less each
        # Downsides always count a little, even for things the goal doesn't care about.
        weight = w if p > 0 else max(w, 0.15)
        if weight:
            points[key] = p * weight
    return sum(points.values()), points


def _is_limited(e: R.Enchant) -> bool:
    return e.category == "limited" or e.pillar == "limited"


def setups(rod_name: str, infusion: float = 0, include_limited: bool = False,
           include_sovereign: bool = True) -> list[tuple[list[str], list[R.Enchant]]]:
    """Every enchant combination the rod can carry."""
    def ok(e: R.Enchant) -> bool:
        return include_limited or not _is_limited(e)

    out: list[tuple[list[str], list[R.Enchant]]] = [([], [])]
    mains = [e for e in R.enchants("primary") if ok(e)]
    seconds = [e for e in R.enchants("secondary") if ok(e)]
    for m in mains:
        out.append(([m.name], [m]))
        for s in seconds:
            if s.name != m.name:
                out.append(([m.name, s.name], [m, s]))
    if include_sovereign:
        pillars = [[None] + [a for a in R.affixes(p) if ok(a)] for p in R.PILLARS]
        for sov in R.enchants("sovereign"):
            for a in pillars[0]:
                for b in pillars[1]:
                    for c in pillars[2]:
                        picked = [sov] + [x for x in (a, b, c) if x is not None]
                        out.append(([x.name for x in picked], picked))
    return out


def rank(rod_name: str, weights: dict[str, float], infusion: float = 0, include_limited: bool = False,
         include_sovereign: bool = True, top: int = 10) -> list[Setup]:
    """The best enchant setups for this rod and these goal weights, best first."""
    rod = R.find_rod(rod_name)
    results: list[Setup] = []
    for names, picked in setups(rod_name, infusion, include_limited, include_sovereign):
        main = names[0] if names else ""
        if picked and picked[0].sovereign:
            combined = R.combine(rod.name, main, "", infusion, names[1:])
        else:
            combined = R.combine(rod.name, main, names[1] if len(names) > 1 else "", infusion)
        gains = _gains(rod, combined, picked)
        total, points = score(gains, weights)
        results.append(Setup(names, combined, gains, points, total, bool(picked) and picked[0].sovereign,
                             any(_is_limited(e) for e in picked)))
    results.sort(key=lambda s: (-s.score, len(s.names), s.title))
    return varied(results, top)


def varied(results: list[Setup], top: int, per_main: int = 2) -> list[Setup]:
    """The best setups, leaving out ones that only add an enchant that does nothing for the goal, and at
    most per_main setups with the same main enchant, so the list shows real alternatives."""
    kept: list[Setup] = []
    mains: dict[str, int] = {}
    for s in results:
        if any(set(k.names) < set(s.names) and s.score - k.score < 0.02 for k in kept):
            continue
        twin = next((k for k in kept if len(k.names) == len(s.names) and k.names[:-1] == s.names[:-1]
                     and abs(k.score - s.score) < 0.005), None)
        if twin is not None:
            twin.alts.append(s.names[-1])
            continue
        main = s.names[0] if s.names else ""
        if mains.get(main, 0) >= per_main:
            continue
        mains[main] = mains.get(main, 0) + 1
        kept.append(s)
        if len(kept) >= top:
            break
    return kept


def evaluate(rod_name: str, names: list[str], weights: dict[str, float], infusion: float = 0) -> Setup:
    """Scores one particular setup (for example the enchants already on the player's rod)."""
    rod = R.find_rod(rod_name)
    main = names[0] if names else ""
    first = R.find_enchant(main)
    if first is not None and first.sovereign:
        combined = R.combine(rod.name, main, "", infusion, names[1:])
    else:
        combined = R.combine(rod.name, main, names[1] if len(names) > 1 else "", infusion)
    picked = combined.enchants
    gains = _gains(rod, combined, picked)
    total, points = score(gains, weights)
    return Setup([e.name for e in picked], combined, gains, points, total, combined.keeperbound,
                 any(_is_limited(e) for e in picked))


def describe_gain(key: str, value: float) -> str:
    """'+50% Luck', '-0.10 Control', '35% faster catches' ..."""
    if key == "speed":
        return f"{abs(value):.0f}% {'faster' if value > 0 else 'slower'} catches"
    if key == "control":
        return f"reel bar {value * 100:+.0f}% of the track"
    if key in ("slash", "freeze", "max_kg"):
        return {"slash": "slashes the fish", "freeze": "freezes the fish", "max_kg": "no weight limit"}[key]
    if key == "xp":
        return f"{value:+.0f}% XP"
    if key == "mut_value":
        return f"about {value:+.0f}% sell value from mutations"
    if key == "mutation":
        return f"{value:+.0f}% mutation chance"
    return f"{value:+.0f}% {FEATURE_NAMES[key].lower()}"


def reasons(s: Setup, limit: int = 4) -> tuple[list[str], list[str]]:
    """The setup's biggest plus points and its downsides, in words."""
    good = sorted(((p, k) for k, p in s.points.items() if p > 0), reverse=True)[:limit]
    bad = sorted((p, k) for k, p in s.points.items() if p < 0)
    return ([describe_gain(k, s.gains[k]) for _p, k in good], [describe_gain(k, s.gains[k]) for _p, k in bad])


RELIC = {
    "regular": "Enchant Relic", "exalted": "Exalted Relic", "cosmic": "Cosmic Relic",
    "twisted": "Twisted Relic", "sovereign": "Sovereign Relic (rod becomes Keeperbound)",
    "quest": "a quest reward relic", "limited": "a limited-time event relic", "miscellaneous": "a special relic",
}

# Enchants that come from a relic of their own instead of their category's usual one.
SPECIAL_RELIC = {
    "Sub-Zero": "Sub-Zero Relic (Keeper Warden's quest in the Frozen Furnace; rod becomes Keeperbound)",
    "Calor Vitae": "Reliquia Caloris Vivi (Horatio's quest in the Frozen Furnace)",
}


def how_to_get(name: str) -> str:
    e = R.find_enchant(name)
    if e is None:
        return ""
    if e.slot == "affix":
        return f"affix from the Statue of Sovereignty's {R.PILLAR_NAMES.get(e.pillar, e.pillar).lower()}"
    return SPECIAL_RELIC.get(e.name) or RELIC.get(e.category, "a relic")


# ----------------------------------------------------------------------------- accessories

@dataclass(frozen=True)
class Accessory:
    name: str
    type: str
    rarity: str
    available: bool
    event: str
    obtain: str
    effect: tuple[str, ...]
    wiki: str = ""

    @property
    def effect_text(self) -> str:
        return "\n".join(self.effect)

    @property
    def helps_fishing(self) -> bool:
        return bool(fishing_gains(self))


@lru_cache(maxsize=1)
def _acc_raw() -> dict:
    return json.loads((resource_dir() / "data" / "accessories.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def accessories() -> list[Accessory]:
    out = []
    for a in _acc_raw()["accessories"]:
        a = dict(a)
        a["effect"] = tuple(a["effect"])
        out.append(Accessory(**a))
    return out


def accessory_types() -> list[str]:
    return sorted({a.type for a in accessories()})


def accessories_source() -> tuple[str, str]:
    raw = _acc_raw()
    return raw["_source"], raw["_retrieved"]


def fishing_gains(a: Accessory) -> dict[str, float]:
    """What an accessory adds to fishing, in the same gains the Enchant finder scores."""
    text = "; ".join(a.effect)
    g = effect_gains(text)
    for m in re.finditer(_PCT + r" Luck", text):
        g["luck"] = g.get("luck", 0.0) + float(m.group(1))
    for m in re.finditer(_PCT + r" Resilience", text):
        g["resilience"] = g.get("resilience", 0.0) + float(m.group(1))
    if re.search(r"\+\d+% Progress Speed", text) and "progress" not in g:
        m = re.search(r"\+(\d+)% Progress Speed", text)
        g["progress"] = float(m.group(1)) * (0.5 if "diminish" in text or "Winter" in text else 1.0)
    if "bait" in text.lower():
        g["bait"] = 1.0
    if "progress" in g:
        g["speed"] = (cycle_seconds(0, 0) / cycle_seconds(0, g.pop("progress")) - 1) * 100
    g.pop("xp_mult", None)
    return {k: v for k, v in g.items() if v}


def best_accessories(weights: dict[str, float], available_only: bool = True, top: int = 3
                     ) -> list[tuple[Accessory, float, dict[str, float]]]:
    """The accessories (gloves, mostly) that help this goal most, best first."""
    out = []
    for a in accessories():
        if available_only and not a.available:
            continue
        g = fishing_gains(a)
        if not g:
            continue
        total, _points = score(g, weights)
        if total > 0:
            out.append((a, total, g))
    out.sort(key=lambda t: -t[1])
    return out[:top]

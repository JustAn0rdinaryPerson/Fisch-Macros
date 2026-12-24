"""Catch chances: how likely each fish is on one catch, from the official Fisch Wiki's chance data.

The fish, their base chances, preferences, pictures and spots come from the wiki's current fish data (its
Bucket:Fish and Bucket:Fish_availability tables). The maths, rods, bait and enchants come from the wiki's Fish
Chance Calculator (MediaWiki:FischTools.js and MediaWiki:FischTools-Data.json), rebuilt here in Python. The wiki
has since stopped updating that calculator, so its rules are the latest published ones.

How one catch is picked, in short:
1. A few things take a fixed share first: fish with a fixed global chance, rod passives that boost one fish,
   an admin event's fish, and fixed pools such as Enchant Relics.
2. Whatever share is left goes to the location's pool. Each fish there has a weight: its base chance, changed
   by luck (luck lowers Trash and Common fish and raises rare ones, on a log scale), weather, season, time of
   day, preferred bait and abundance spots, then capped. A fish's chance is its weight over the pool's total.

Luck is the rod's luck + the bait's universal luck + enchant luck + extra luck, times the server/weather
multiplier. Values are what the wiki publishes; the game can change them in an update.
"""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from functools import lru_cache

from fisch_macro.core import rods
from fisch_macro.paths import resource_dir

TIME_PENALTY = 0.25
SEASON_FACTOR = 1.2
SEASON_PENALTY = 0.9
WEATHER_FACTOR = 1.35
LUCK_FAVORING = ("Legendary", "Mythical", "Exotic", "Secret", "Apex")
LUCK_UNFAVORING = ("Trash", "Common")
WEATHERS = ("Clear", "Foggy", "Rain", "Windy", "Stormy", "Aurora Borealis", "Eclipse", "Starfall", "Rainbow",
            "Frost Moon", "Jack-o-Moon", "Tropical Sun", "Sovereign Surge", "Sovereign Storm", "Sovereign Reckoning")
SEASONS = ("Spring", "Summer", "Autumn", "Winter")
TIMES = ("Day", "Night")
WEATHER_LUCK = {"Aurora Borealis": 9, "Rainbow": 10, "Frost Moon": 12}
LUCKY_POOL_LUCK = 55
MAX_SAFE = 9007199254740991          # the wiki's "infinite" weight


@lru_cache(maxsize=1)
def data() -> dict:
    return json.loads((resource_dir() / "data" / "catch_chances.json").read_text(encoding="utf-8"))


def pools() -> list[dict]:
    """Every fishing pool, everyday ones first, then limited-time ones, each group sorted by name."""
    return sorted(data()["pools"], key=lambda p: (bool(p.get("limited")), p["display"].casefold()))


def pool(name: str) -> dict | None:
    return next((p for p in data()["pools"] if p["name"] == name), None)


def rod_names() -> list[str]:
    return sorted(data()["rods"], key=str.casefold)


def bait_names() -> list[str]:
    return sorted(data()["bait"], key=str.casefold)


def admin_events() -> list[str]:
    return sorted((n for n in data()["admin"] if n.isascii()), key=str.casefold)


def limited_events() -> list[str]:
    """Every limited-time event the wiki's data knows, running or not."""
    return sorted(set(data()["lim"]) | set(data().get("lim_dates", {})) | {"Lucky Event", "Fischgiving", "Anniversary"})


def running_events(now: float | None = None) -> list[str]:
    """Limited-time events running right now, by the start and end dates on the wiki. Holiday and past events
    are left out of the calculator while they aren't on."""
    from datetime import datetime, timezone
    now = time.time() if now is None else now
    out = []
    for name, (start, end) in data().get("lim_dates", {}).items():
        t0 = datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp()
        t1 = datetime.fromisoformat(end.replace("Z", "+00:00")).timestamp()
        if t0 <= now <= t1:
            out.append(name)
    return sorted(out)


# Spots and admin events tied to a holiday or a past event (birthday, Halloween, Christmas, New Year,
# Valentine's, St Patrick's, Easter). The calculator hides them; the data keeps them.
HOLIDAY_WORDS = ("fischfright", "fischmas", "new years", "birthday", "lovestorm", "lucky event", "anniversary",
                 "christmas", "ghastly", "egg horde", "winter village", "shamrock", "easter", "sweetheart",
                 "patriotic", "fischfest", "fischgiving", "valentide")


def is_holiday(name: str) -> bool:
    n = name.casefold()
    return any(w in n for w in HOLIDAY_WORDS)


def event_on(name: str, now: float | None = None) -> bool:
    """Whether a holiday spot or admin event belongs to a limited-time event that is running right now
    ("Fischmas Miracle" while Fischmas 3 is on)."""
    words = [w for w in HOLIDAY_WORDS if w in name.casefold()]
    return any(w in event.casefold() for event in running_events(now) for w in words)


def everyday_pools(now: float | None = None) -> list[dict]:
    """Spots you can fish in now: limited-time and holiday spots only while their event is on."""
    return [p for p in pools()
            if event_on(p["name"], now) or not (p.get("limited") or is_holiday(p["name"]))]


def everyday_admin_events(now: float | None = None) -> list[str]:
    return [n for n in admin_events() if event_on(n, now) or not is_holiday(n)]


def event_switches(now: float | None = None) -> list[str]:
    """Running events that change the everyday spots (the others only have their own spots, so need no switch)."""
    return [n for n in running_events(now) if n in data()["lim"] or n == "Lucky Event"]


def location_path(pool_name: str) -> list[str]:
    """'Cultist Lair/The Sanctum/Leviathan Hunt' -> ['Cultist Lair', 'The Sanctum', 'Leviathan Hunt']."""
    return [part for part in pool_name.split("/") if part]


def passive_states(rod: str) -> list[str]:
    """The rod passive's states that change luck or strength, e.g. ["Active"] or ["1 Frog Active", ...]."""
    out = []
    for stats in data()["rods"].get(rod, {}).get("p", []):
        for prop, _op, values in stats.get("c", []):
            if prop == "passiveState":
                out += [v for v in values if v not in out]
    return out


def current_season(now: float | None = None) -> str:
    """Fisch's season right now: the wiki's rule, a new season every 9.6 hours of real time."""
    now = time.time() if now is None else now
    return SEASONS[int(now * 1000 // (60 * 576 * 1000)) % 4]


@dataclass
class Conditions:
    pool: str = "Ocean"
    rod: str = ""
    enchant: str = ""
    secondary_enchant: str = ""
    bait: str = ""
    weather: str = "Clear"
    time: str = "Day"
    season: str = "Spring"
    server_luck: float = 0          # the server luck multiplier, e.g. 2 for x2 (0 or 1 = none)
    extra_luck: float = 0           # flat luck from potions, totems, status effects... in %
    abundance: str = ""             # the fish whose abundance spot you are fishing in
    admin_event: str = ""
    limited_events: list[str] = field(default_factory=list)
    passive_state: str = ""         # the rod passive's state, e.g. "Active"
    lucky_pool: bool = False
    fishing_luck_event: bool = False   # the "Fishing Luck" mini-event
    fireflies: bool = False         # Night of the Fireflies
    hunt_depleted: bool = False     # the hunt's target was already caught
    mastery: bool = False           # rod mastery completed
    holiday_fish: bool = True       # False leaves out the holiday fish that can bite anywhere (Limited rarity)

    def as_dict(self) -> dict:
        return {"pool": self.pool, "rod": self.rod, "enchant": self.enchant,
                "secondaryEnchant": self.secondary_enchant, "bait": self.bait, "weather": self.weather,
                "time": self.time, "season": self.season, "limitedEvents": list(self.limited_events),
                "passiveState": self.passive_state, "masteryCompleted": self.mastery, "otherConditions": []}


@dataclass
class FishChance:
    name: str
    rarity: str
    chance: float                   # 0..1 per catch
    weight: float | None = None     # its weight in the pool (None for fixed-chance catches)
    capped: bool = False
    known: bool = True              # False for admin event items the data has no details for

    @property
    def one_in(self) -> float:
        return 1 / self.chance if self.chance > 0 else math.inf


def _check(conds: list | None, c: dict) -> bool:
    for prop, op, values in conds or []:
        target = c.get(prop)
        if op in ("any", None):
            if target not in values:
                return False
        elif op == "not":
            if target in values:
                return False
        elif op == "contains_any":
            if not any(v in (target or []) for v in values):
                return False
        elif op == "contains_none":
            if any(v in (target or []) for v in values):
                return False
    return True


class Calculator:
    """Works out catch chances for one set of conditions. Mirrors the wiki tool's rod calculator."""

    def __init__(self, cond: Conditions):
        self.cond = cond
        self.c = cond.as_dict()
        d = data()
        self.fish: dict[str, dict] = d["fish"]
        self.rod = d["rods"].get(cond.rod, {"l": 0, "w": None})
        self.rod_boost = next((s for s in self.rod.get("p", []) if _check(s.get("c"), self.c)), {})
        self.enchants = [d["ench"][n] for n in (cond.enchant, cond.secondary_enchant)
                         if n in d["ench"] and _check(d["ench"][n].get("c"), self.c)]
        bait = d["bait"].get(cond.bait)
        self.bait_universal, self.bait_preferred = (v * self.rod.get("bait", 1) for v in (bait or [0, 0]))
        # A spot that is itself an abundance spot (Roslit Volcano, Keepers Altar...) always has its abundance.
        here = (pool(cond.pool) or {}).get("abundance", {})
        self.abundance = cond.abundance if cond.abundance in here else ""
        if not self.abundance and (pool(cond.pool) or {}).get("force_abundance") and here:
            self.abundance = next(iter(here))
        if cond.rod == "Resourceful Rod":
            self.bait_universal *= 2
            self.bait_preferred *= 2

    # --- luck ---------------------------------------------------------------------------------------
    def enchant_luck(self) -> float:
        """Luck from the enchants, as strong as they are on this rod (Fischmas ones on Santa's Wishkeeper: x1.5)."""
        total = 0.0
        for name in (self.cond.enchant, self.cond.secondary_enchant):
            e = data()["ench"].get(name)
            if e and _check(e.get("c"), self.c):
                known = rods.find_enchant(name)
                total += e.get("luck", 0) * (rods.strength(self.cond.rod, known) if known else 1.0)
        return total

    def base_luck(self) -> float:
        luck = (self.rod.get("l") or 0) + (self.bait_universal if self.cond.bait else 0) + self.cond.extra_luck
        luck += self.enchant_luck()
        if self.cond.lucky_pool:
            luck += LUCKY_POOL_LUCK
        luck += self.rod_boost.get("luck", 0)
        if "Lucky Event" in self.cond.limited_events:
            luck *= 2
        return luck

    def multiplier(self) -> float:
        cond = WEATHER_LUCK.get(self.cond.weather, 1)
        if self.cond.fishing_luck_event:
            cond += 0.5
        server = self.cond.server_luck or 0
        if server == 1:
            server = 0
        return max(cond + server, 1)

    def max_weight(self) -> float:
        w = self.rod.get("w")
        strength = math.inf if w is None or w >= MAX_SAFE else w
        strength += sum(e.get("strength", 0) for e in self.enchants) + self.rod_boost.get("strength", 0)
        for e in self.enchants:
            if e.get("strength_percent"):
                strength *= e["strength_percent"] / 100 + 1
        return strength

    @staticmethod
    def divisor(f: dict) -> float:
        div = f.get("divisor") or 1
        return div * 25 if f["rarity"] == "Secret" else div

    def final_luck(self, f: dict, base: float, mult: float) -> float:
        bc = f["base_chance"]
        luck = base
        if luck > 0:
            luck = math.log(luck / bc)
        elif luck < 0:
            luck = -math.log(-luck / bc)
        if self.rod_boost.get("luck_multiply"):
            luck *= self.rod_boost["luck_multiply"] + 1
        luck *= mult
        div = self.divisor(f)
        luck /= div
        total = base * mult
        luck += math.sqrt(div) * total ** 2 / (10 ** 7.5 * 4 * mult * math.sqrt(bc))
        return luck

    def prefers_bait(self, f: dict) -> bool:
        return bool(self.cond.bait) and self.cond.bait in f.get("bait", [])

    def targeted_luck(self, f: dict, mult: float) -> float:
        if not self.prefers_bait(f) or self.bait_preferred <= 0:
            return 0.0
        div = self.divisor(f)
        luck = math.log(self.bait_preferred * div / (f["base_chance"] * 0.1)) * mult
        return luck / div

    # --- weights ------------------------------------------------------------------------------------
    def cap(self, name: str, f: dict) -> float:
        cap = 200.0
        if self.cond.rod == "Magnet Rod" and f.get("crate"):
            cap += 10000
        spot = self._abundance(name)
        if spot:
            cap += spot
        if self.prefers_bait(f):
            cap += 100
        return cap

    def _abundance(self, name: str) -> float | None:
        if self.abundance != name:
            return None
        return (pool(self.cond.pool) or {}).get("abundance", {}).get(name)

    def weight(self, name: str, pool_fish: list[str]) -> tuple[float, bool]:
        """The fish's weight in the pool and whether it hit the cap."""
        f = self.fish[name]
        if f.get("min_kg", 0) > self.max_weight():
            return 0.0, False
        bc = f["base_chance"]
        if bc <= 0 and not f.get("turkey"):
            return 0.0, False
        chance = bc / (f.get("divisor") or 1)
        if f["rarity"] == "Secret":
            chance /= 25
        if f.get("turkey"):
            chance = sum(self.fish[n]["base_chance"] for n in pool_fish if n in self.fish) * 0.0085
            if self.cond.pool == "Maple Meadow":
                chance *= 0.07
        base, mult = self.base_luck(), self.multiplier()
        luck = self.final_luck(f, base, mult) if bc > 0 else 0.0
        if luck > 0:
            if f["rarity"] in LUCK_UNFAVORING or (f["rarity"] not in LUCK_FAVORING and bc > 40):
                chance -= luck * 10
            else:
                chance += luck
        if bc > 0:
            targeted = self.targeted_luck(f, mult)
            if targeted > 0:
                chance += targeted
        if self.cond.weather in f.get("weather", []):
            chance *= WEATHER_FACTOR
        seasons = f.get("seasons", [])
        if self.cond.season in seasons:
            chance *= SEASON_FACTOR
            if self.cond.rod == "Seasons Rod":
                chance *= 1.4
        elif seasons:
            chance *= SEASON_PENALTY
        if self.abundance == name:
            spot = self._abundance(name)
            if spot:
                chance += spot
            else:
                chance *= 1.7
        if self.cond.rod == "Magnet Rod" and f.get("crate"):
            chance += 10000
        if f.get("time"):
            if self.cond.time != f["time"] and self.cond.rod != "Nocturnal Rod" and not self.rod.get("any_time"):
                chance *= TIME_PENALTY
            if f["time"] == "Night" and self.cond.fireflies:
                chance *= 2
        if self.prefers_bait(f):
            chance *= 1.1
        if "Ancient Isle" in self.cond.pool and f["rarity"] == "Legendary":
            chance *= 1.5
        often = self.rod.get("x") or {}         # rods that make a fish or a rarity bite more often
        chance *= often.get(name, 1) * often.get(f["rarity"], 1)
        cap = self.cap(name, f)
        return min(max(chance, 0.0), cap), chance >= cap

    def within_pool(self, fish_names: list[str], share: float) -> dict[str, tuple[float, float, bool]]:
        """{fish: (chance, weight, capped)} for one pool that gets `share` of all catches."""
        weights: dict[str, tuple[float, bool]] = {}
        for name in fish_names:
            if name in weights or name not in self.fish:
                continue
            weights[name] = self.weight(name, fish_names)
        total = sum(w for w, _c in weights.values())
        if total <= 0 and weights and all(self.fish[n]["base_chance"] <= 0 for n in weights):
            # Fixed pools of fish with no base chance (Him, the emoji fish...): the wiki tool caps them all
            # alike, so they share the pool evenly.
            return {n: (share / len(weights), 0.0, False) for n in weights}
        return {n: ((w / total * share) if total > 0 else 0.0, w, capped) for n, (w, capped) in weights.items()}

    def pool_fish(self, p: dict) -> list[str]:
        fish = list(p["fish"])
        lim = data()["lim"]
        for event in self.cond.limited_events:
            for change in lim.get(event, []):
                if p["name"] in change["on"]:
                    fish = [f for f in fish if f not in change.get("rm", [])] + change.get("add", [])
        return fish

    def run(self) -> list[FishChance]:
        d = data()
        p = pool(self.cond.pool)
        if p is None:
            return []
        totals: dict[str, float] = {}
        weights: dict[str, tuple[float, bool]] = {}
        unknown: set[str] = set()
        left = 1.0
        strength = self.max_weight()

        for name, f in self.fish.items():          # fish with a fixed chance anywhere
            g = f.get("global_chance")
            if g and f.get("min_kg", 0) <= strength and (self.cond.holiday_fish or f["rarity"] != "Limited"):
                totals[name] = totals.get(name, 0) + g / 100 * left
                left *= 1 - g / 100
        for name, boost in (self.rod.get("any") or {}).items():     # a fish the rod catches anywhere (Dave Rod's Rock)
            totals[name] = totals.get(name, 0) + boost * left
            left -= boost * left
        for name, boost in (self.rod.get("fb") or {}).items():
            if name in p["fish"]:
                totals[name] = totals.get(name, 0) + boost * left
                left -= boost * left
        event = d["admin"].get(self.cond.admin_event) if self.cond.admin_event else None
        if event:
            total = sum(event.values())
            if total > 0:
                share = min(total / 100, 1)
                for name, w in event.items():
                    if w > 0:
                        totals[name] = totals.get(name, 0) + w / total * share
                        if name not in self.fish:
                            unknown.add(name)
                left = max(left - share, 0)
        for fixed in d["fixed"]:
            if not _check(fixed.get("c"), self.c):
                continue
            share = fixed["ch"] * left
            for name, (ch, _w, _cap) in self.within_pool(fixed["f"], share).items():
                totals[name] = totals.get(name, 0) + ch
            left -= share

        # Catches with a set chance at their own spots (Divine Secrets, relics...): 1 in N per catch, first.
        for name in dict.fromkeys(self.pool_fish(p)):
            f = self.fish.get(name, {})
            pc = f.get("pool_chance")
            if pc and f.get("min_kg", 0) <= strength and (self.cond.holiday_fish or not f.get("event")):
                share = min(pc, 1) * left
                totals[name] = totals.get(name, 0) + share
                left -= share

        main = self.within_pool([n for n in self.pool_fish(p) if not self.fish.get(n, {}).get("pool_chance")], left)
        # The old wiki data had no Moby of its own at the Moby migration: Moby took 15% of the Blue Whale's share.
        if p["name"].endswith("Migration/Moby") and "Blue Whale" in main and "Moby" not in main:
            ch, w, cap = main["Blue Whale"]
            main["Moby"] = (ch * 0.15, 0.0, False)
            main["Blue Whale"] = (ch * 0.85, w, cap)
        hunt = p.get("hunt_fish") or []
        if hunt and self.cond.hunt_depleted:
            others = [n for n in main if n not in hunt and n != "Moby"]
            freed = sum(main[n][0] for n in hunt if n in main)
            for n in others:
                ch, w, cap = main[n]
                main[n] = (ch + freed / len(others), w, cap)
            for n in hunt:
                if n in main:
                    main[n] = (0.0, main[n][1], False)
        for name, (ch, w, cap) in main.items():
            totals[name] = totals.get(name, 0) + ch
            weights[name] = (w, cap)

        total = sum(totals.values())
        if 0 < total < 1 and not any(ch > 0 for ch, _w, _c in main.values()):
            # Nothing at this spot bites by weight, only fixed-chance catches: they share every catch.
            totals = {n: ch / total for n, ch in totals.items()}
        out = []
        for name, ch in totals.items():
            f = self.fish.get(name)
            w, cap = weights.get(name, (None, False))
            out.append(FishChance(name, f["rarity"] if f else "Event", ch, w, cap, known=f is not None))
        out.sort(key=lambda r: -r.chance)
        return out


def chances(cond: Conditions) -> list[FishChance]:
    return Calculator(cond).run()


def within(chance: float, casts: int) -> float:
    """The chance to get it at least once in `casts` catches."""
    if chance <= 0 or casts <= 0:
        return 0.0
    if chance >= 1:
        return 1.0
    return 1 - (1 - chance) ** casts


def catches_for(chance: float, sure: float = 0.5) -> float:
    """How many catches give a `sure` (0..1) chance to get it at least once."""
    if chance <= 0:
        return math.inf
    if chance >= 1:
        return 1
    return math.ceil(math.log(1 - sure) / math.log(1 - chance))


def fish_info(name: str) -> dict | None:
    return data()["fish"].get(name)


def all_fish() -> list[str]:
    """Every fish and item the chance data knows, sorted by name."""
    return sorted(data()["fish"], key=str.casefold)


def spots_of(name: str) -> list[str]:
    """Every spot where a fish can bite now (holiday and limited-time spots only while their event is on)."""
    return [p["name"] for p in everyday_pools() if name in p["fish"]]

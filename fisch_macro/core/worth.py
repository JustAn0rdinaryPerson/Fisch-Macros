"""What a caught fish sells for, from the official Fisch Wiki's fish prices (data/fish.json).

The wiki's rule (Fish page, Value): a fish's value scales linearly with its weight, and is rounded up
twice. price per kg = base value / base weight; base price = ceil(price per kg x weight); final value
= ceil(base price x mutation x each attribute). A fish has at most one mutation (data/mutations.json);
attributes such as Shiny and Sparkling stack on top.

The catch message names the fish with its mutation in front ("Shiny Albino Carp"), so a name that is not
a fish on its own is split into known mutation words and the fish. Values are what the merchant pays,
before event or weather boosts.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache

from fisch_macro.paths import resource_dir

RARE = ("Legendary", "Mythical", "Exotic", "Secret", "Relic", "Fragment", "Gemstone", "Limited", "Limited+",
        "Apex", "Extinct", "Special", "Divine Secret")
_SPACES = re.compile(r"\s+")


@dataclass(frozen=True)
class Fish:
    name: str
    rarity: str
    base_kg: float
    base_value: float
    xp: float = 0.0              # XP for catching it

    @property
    def per_kg(self) -> float:
        return self.base_value / self.base_kg if self.base_kg else 0.0


@dataclass
class Priced:
    fish: Fish | None            # None when the name isn't a known fish
    name: str                    # the fish's own name, without mutations
    kg: float | None
    mutations: list[str] = field(default_factory=list)
    value: int | None = None     # C$, None when it can't be worked out

    @property
    def rarity(self) -> str:
        return self.fish.rarity if self.fish else ""

    @property
    def rare(self) -> bool:
        return self.rarity in RARE

    @property
    def label(self) -> str:
        return " ".join(self.mutations + [self.name])


def _key(text: str) -> str:
    return _SPACES.sub(" ", str(text)).strip().casefold()


@lru_cache(maxsize=1)
def _fish() -> dict[str, Fish]:
    d = json.loads((resource_dir() / "data" / "fish.json").read_text(encoding="utf-8"))
    return {_key(f["name"]): Fish(f["name"], f["rarity"], float(f["base_kg"]), float(f["base_value"]),
                                  float(f.get("xp") or 0))
            for f in d["fish"] if f.get("base_kg") and f.get("base_value") is not None}


@lru_cache(maxsize=1)
def _mutations() -> dict[str, tuple[str, str, float]]:
    d = json.loads((resource_dir() / "data" / "mutations.json").read_text(encoding="utf-8"))
    return {_key(m["name"]): (m["name"], m["kind"], float(m["multiplier"])) for m in d["mutations"]}


def all_fish() -> list[Fish]:
    """Every fish with a known price, sorted by name."""
    return sorted(_fish().values(), key=lambda f: f.name.casefold())


def mutations(kind: str) -> list[tuple[str, float]]:
    """[(name, multiplier)] for one kind ("mutation" or "attribute"), sorted by name."""
    return sorted(((n, m) for n, k, m in _mutations().values() if k == kind), key=lambda x: x[0].casefold())


def find_fish(name: str) -> Fish | None:
    return _fish().get(_key(name))


def search(text: str, limit: int = 5) -> list[Fish]:
    """Fish whose name contains the text, best match first."""
    k = _key(text)
    if not k:
        return []
    exact = _fish().get(k)
    hits = [f for key, f in _fish().items() if k in key and f is not exact]
    hits.sort(key=lambda f: (not _key(f.name).startswith(k), len(f.name)))
    return ([exact] if exact else []) + hits[:limit - (1 if exact else 0)]


def mutation(name: str) -> tuple[str, str, float] | None:
    """(name, "mutation" or "attribute", multiplier), or None."""
    return _mutations().get(_key(name))


def split_name(full: str) -> tuple[list[str], str]:
    """'Shiny Albino Carp' -> (['Shiny', 'Albino'], 'Carp'). Picks the longest fish name at the end whose
    front part is all known mutations; falls back to the whole text as the name."""
    words = _SPACES.sub(" ", str(full)).strip().split(" ")
    for start in range(len(words)):
        tail = " ".join(words[start:])
        if find_fish(tail):
            muts = parse_mutations(words[:start])
            if muts is not None:
                return muts, find_fish(tail).name
    return [], " ".join(words)


def parse_mutations(words: list[str]) -> list[str] | None:
    """Splits words into known mutation names (some have several words). None if any word isn't one."""
    out, i = [], 0
    while i < len(words):
        for j in range(len(words), i, -1):
            m = mutation(" ".join(words[i:j]))
            if m:
                out.append(m[0])
                i = j
                break
        else:
            return None
    return out


def value(fish: Fish, kg: float, mutations: list[str] = ()) -> int:
    """Sell value in C$ with the wiki's rounding."""
    base = math.ceil(round(fish.per_kg * kg, 6))
    mult = 1.0
    for name in mutations:
        m = mutation(name)
        if m:
            mult *= m[2]
    return max(0, math.ceil(round(base * mult, 6)))


def price(full_name: str, kg: float | None) -> Priced:
    """Prices a catch as read from the catch message."""
    muts, name = split_name(full_name or "")
    fish = find_fish(name)
    p = Priced(fish, name, kg, muts)
    if fish and kg is not None and kg > 0:
        p.value = value(fish, kg, muts)
    return p


def money(v: float | None) -> str:
    """12345 -> 'C$12,345'."""
    return "unknown" if v is None else f"C${int(round(v)):,}"

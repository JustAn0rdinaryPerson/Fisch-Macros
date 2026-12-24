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
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

from fisch_macro.paths import resource_dir

RARE = ("Legendary", "Mythical", "Exotic", "Secret", "Relic", "Fragment", "Gemstone", "Limited", "Limited+",
        "Apex", "Extinct", "Special", "Divine Secret")
_SPACES = re.compile(r"\s+")
_SIZES = {"big", "giant", "huge", "small", "tiny"}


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
def mutation_priorities() -> dict[str, float]:
    """{mutation name in small letters: priority} for mutations whose priority isn't 0."""
    d = json.loads((resource_dir() / "data" / "mutations.json").read_text(encoding="utf-8"))
    return {_key(m["name"]): float(m["priority"]) for m in d["mutations"] if m.get("priority")}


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


def mutation_names() -> list[str]:
    """Every mutation and attribute name from the wiki (Shiny, Big, Hexed...), longest first."""
    return sorted((n for n, _k, _m in _mutations().values()), key=len, reverse=True)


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


# Size words the game may put in front of a fish's name. They don't change the price (the weight already does).
SIZE_WORDS = ("Big", "Giant", "Huge", "Small", "Tiny")


def _compact(text: str) -> str:
    """Letters and digits only, lower case, accents dropped: what OCR mistakes are measured on."""
    text = unicodedata.normalize("NFKD", str(text))
    return "".join(c for c in text.casefold() if c.isalnum() and not unicodedata.combining(c) and c.isascii())


def _bigrams(text: str) -> set[str]:
    return {text[i:i + 2] for i in range(len(text) - 1)}


@lru_cache(maxsize=1)
def _fish_keys() -> list[tuple[str, set[str], Fish]]:
    return [(k, _bigrams(k), f) for f in _fish().values() if len(k := _compact(f.name)) >= 3]


@lru_cache(maxsize=4096)
def _prefix_cost_cached(text: str):
    return _prefix_cost(text)


@lru_cache(maxsize=1)
def _prefix_words() -> list[tuple[str, str]]:
    """(compact form, name) of every mutation and size word, longest first."""
    words = [(_compact(name), name) for name, _kind, _m in _mutations().values()]
    words += [(_compact(w), w) for w in SIZE_WORDS]
    return sorted((w for w in words if w[0]), key=lambda w: -len(w[0]))


def _lev(a: str, b: str, limit: int) -> int:
    """Edit distance between a and b, or limit + 1 once it is sure to be more than limit."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        if min(cur) > limit:
            return limit + 1
        prev = cur
    return prev[-1]


def _allowed(n: int) -> int:
    """How many OCR mistakes a word of n letters may have and still count as that word."""
    return 0 if n <= 4 else 1 if n <= 7 else max(2, n // 4)


def _front(text: str) -> tuple[int, list[str], int] | None:
    """What is in front of the fish's name: mutations, after up to 4 stray characters OCR picked up
    from the scene (each costs a mistake). None when it's more than that, like another fish's name."""
    for skip in range(0, min(4, len(text)) + 1):
        hit = _prefix_cost_cached(text[skip:])
        if hit is not None:
            return hit[0] + skip, hit[1], skip
    return None


def _prefix_cost(text: str) -> tuple[int, list[str]] | None:
    """Splits compact text into mutation and size words, allowing a few OCR mistakes: (misread letters,
    mutation names without the size words). None if it can't."""
    if not text:
        return 0, []
    best: dict[int, tuple[int, list[str]]] = {0: (0, [])}
    for i in range(len(text)):
        if i not in best:
            continue
        cost, names = best[i]
        for key, name in _prefix_words():
            for j in range(max(i + 1, i + len(key) - 1), min(len(text), i + len(key) + 1) + 1):
                d = _lev(text[i:j], key, _allowed(len(key)))
                if d <= _allowed(len(key)) and (j not in best or best[j][0] > cost + d):
                    best[j] = (cost + d, names + [name])
    hit = best.get(len(text))
    return None if hit is None else (hit[0], [n for n in hit[1] if n not in SIZE_WORDS])


def identify(text: str) -> tuple[list[str], Fish] | None:
    """The mutations and fish in a name as OCR read it, forgiving a few misread letters and lost spaces:
    'Crystäl Corydoras' -> ([], Crystal Corydoras), 'Prism Dihnoffd Discus' -> (['Prism'], Diamond Discus).
    None when no fish name is close enough."""
    hit = _identify_cached(str(text))
    return None if hit is None else (list(hit[0]), hit[1])


# Matching a misread name against every fish costs tens of milliseconds, and the same catches are
# priced again and again (each catch line, the #fish-worth board every 15 s, the summary when you
# stop). Without this, an overnight run of 2,500 catches spent minutes re-matching the same names:
# the app froze when stopped, and the work starved the fishing loop more as the night went on.
@lru_cache(maxsize=8192)
def _identify_cached(text: str) -> tuple[tuple[str, ...], Fish] | None:
    hit = _identify(text)
    return None if hit is None else (tuple(hit[0]), hit[1])


def _identify(text: str) -> tuple[list[str], Fish] | None:
    muts, name = split_name(text)
    if find_fish(name):
        return [m for m in muts if m not in SIZE_WORDS], find_fish(name)
    c = _compact(text)
    if len(c) < 3:
        return None
    grams = _bigrams(c)
    # Only the fish that share most letter pairs with the text are measured properly.
    near = sorted(_fish_keys(), key=lambda e: -len(e[1] & grams) / max(1, len(e[1])))[:40]
    best = None
    for key, _g, fish in near:
        limit = _allowed(len(key))
        for junk in range(0, 3):            # OCR can run "at" into the name: "Queenfishta"
            body = c[:len(c) - junk]
            for n in range(max(3, len(key) - limit), min(len(body), len(key) + limit) + 1):
                d = _lev(body[-n:], key, limit) + junk
                if d > limit:
                    continue
                front = _front(body[:-n])
                if front is None or d + front[2] > limit:
                    continue                # more in front than mutations: some other fish
                # Fewest misread letters overall; on a tie the longer fish name ("Prismatic Parrotfish",
                # not the Prismatic mutation on a Parrotfish).
                rank = (d + front[0], -len(key))
                if best is None or rank < best[0]:
                    best = (rank, fish, front[1])
    if best is None:
        return None
    return best[2], best[1]


def clean_name(text: str) -> str:
    """The catch's name as the game spells it ("Prismize Quartzfin Queenfish"), or the text as read."""
    hit = identify(text)
    return " ".join(hit[0] + [hit[1].name]) if hit else str(text).strip()


def split_name(full: str) -> tuple[list[str], str]:
    """'Shiny Albino Carp' -> (['Shiny', 'Albino'], 'Carp'). Picks the longest fish name at the end whose
    front part is all known mutations; falls back to the whole text as the name."""
    words = _SPACES.sub(" ", str(full)).strip().split(" ")
    for start in range(len(words)):
        tail = " ".join(words[start:])
        if find_fish(tail):
            muts = parse_mutations([w for w in words[:start] if w.casefold() not in _SIZES])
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
    if fish is None and full_name:
        hit = identify(full_name)          # a name read with OCR mistakes in it
        if hit:
            muts, fish = hit
            name = fish.name
    p = Priced(fish, name, kg, muts)
    if fish and kg is not None and kg > 0:
        p.value = value(fish, kg, muts)
    return p


def money(v: float | None) -> str:
    """12345 -> 'C$12,345'."""
    return "unknown" if v is None else f"C${int(round(v)):,}"

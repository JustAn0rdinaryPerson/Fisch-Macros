"""What to do next for the Bestiary and the Rod Journal: how to get each missing fish or rod, and where to start.

Fish come from the catch data the Catch chance calculator uses (core/chance.py: where each fish bites, and its
bait, weather, time of day, season and rarity). Rods come from data/rod_guide.json (the wiki's Bucket:Rods:
how it's obtained, price, level and the character who gives it).

"Where to start" ranks Bestiary pages by how many missing fish you could tick off easily: a common fish with
no bait, weather, time or season needs counts nearly 1, a mythical one that only bites at night in the rain
in winter counts far less. Rods are ranked cheapest and easiest first: no level or a low level, then price.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

from fisch_macro.core import chance
from fisch_macro.core import progress as P

# How easy a fish of each rarity is to catch, roughly (1 = bites all the time).
RARITY_EASE = {"Trash": 1.0, "Common": 1.0, "Uncommon": 0.85, "Unusual": 0.75, "Rare": 0.6, "Legendary": 0.4,
               "Mythical": 0.25, "Exotic": 0.12, "Relic": 0.3, "Gemstone": 0.3, "Fragment": 0.3, "Seed": 0.4}
STAYS_INSIDE = "It would rather stay inside..."
EASY = 0.6          # a missing fish at least this easy counts as an easy one


# ---------------------------------------------------------------------------------------------- fish
def _prefs(info: dict) -> dict[str, str]:
    weather = [("no weather (stays inside)" if w == STAYS_INSIDE else w) for w in info.get("weather", [])]
    return {"bait": ", ".join(info.get("bait", [])), "weather": ", ".join(weather),
            "time": info.get("time") or "", "season": ", ".join(info.get("seasons", []))}


def ease(name: str) -> float:
    """0 to 1: how easy the fish is to catch on purpose (rarity, and how many conditions it needs)."""
    info = chance.fish_info(name) or {}
    base = RARITY_EASE.get(info.get("rarity", ""), 0.3)
    needs = sum(1 for v in _prefs(info).values() if v)
    if info.get("pool_chance"):
        base *= 0.3
    return round(base / (1 + 0.15 * needs), 4)


def places(name: str, limit: int = 4) -> list[str]:
    """Where it bites, as "Place > Spot", the first few."""
    spots = chance.spots_of(name)
    return [" > ".join(chance.location_path(s)) for s in spots[:limit]]


def fish_hint(name: str) -> str:
    """One short line for the list: what the fish needs ("Night · Rain · Worm"), or "Any time"."""
    info = chance.fish_info(name)
    if not info:
        return "See the wiki"
    p = _prefs(info)
    bits = [p["time"], p["weather"], p["season"], p["bait"] and f"bait: {p['bait']}"]
    bits = [b for b in bits if b]
    return " · ".join(bits) if bits else "Any time, any bait"


def fish_steps(name: str, page: str = "") -> list[str]:
    """How to catch it, line by line, for the details under the list."""
    info = chance.fish_info(name)
    lines = []
    where = places(name)
    more = len(chance.spots_of(name)) - len(where)
    if where:
        lines.append("Where: " + ", ".join(where) + (f" and {more} more" if more > 0 else "") + ".")
    elif page:
        lines.append(f"Where: around {page} (its Bestiary page).")
    if not info:
        lines.append("The wiki has no catch details for it yet: look it up on the Fisch Wiki.")
        return lines
    p = _prefs(info)
    lines.append(f"Rarity: {info.get('rarity', 'unknown')}.")
    needs = [f"bait {p['bait']}" if p["bait"] else "", f"{p['weather']} weather" if p["weather"] else "",
             f"at {p['time'].lower()}" if p["time"] else "", f"in {p['season']}" if p["season"] else ""]
    needs = [n for n in needs if n]
    lines.append("Best: " + ", ".join(needs) + "." if needs else "No special bait, weather, time or season.")
    if info.get("pool_chance"):
        lines.append(f"Very rare: about 1 in {1 / info['pool_chance']:,.0f} catches where it bites.")
    if info.get("min_kg") and info["min_kg"] >= 500:
        lines.append(f"Heavy: at least {info['min_kg']:,g} kg, so bring a rod that can hold it.")
    return lines


@dataclass
class PageStart:
    page: str
    missing: list[str]
    easy: list[str]
    score: float
    reward: str


def bestiary_start(book: P.ProgressBook, top: int = 5) -> list[PageStart]:
    """The Bestiary pages to work on first: most easy missing fish first, then pages nearly done."""
    out = []
    for page in P.bestiary():
        if page.limited:
            continue
        missing = [f.name for f in page.counted if not book.caught(f.name)]
        if not missing:
            continue
        scores = {n: ease(n) for n in missing}
        easy = sorted([n for n in missing if scores[n] >= EASY], key=lambda n: -scores[n])
        # Pages nearly done get a push: finishing them gives the page reward.
        bonus = 1.5 if len(missing) <= 3 else 0.0
        out.append(PageStart(page.name, sorted(missing, key=lambda n: -scores[n]), easy,
                             round(sum(scores.values()) + bonus, 3), page.reward))
    out.sort(key=lambda s: (-len(s.easy), -s.score, s.page))
    return out[:top]


# ---------------------------------------------------------------------------------------------- rods
@lru_cache(maxsize=1)
def rod_guides() -> dict[str, dict]:
    path = P.resource_dir() / "data" / "rod_guide.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("rods", {})
    except (OSError, ValueError):
        return {}


def rod_guide(name: str) -> dict:
    return rod_guides().get(name, {})


def _money(g: dict) -> str:
    price = g.get("price")
    if price in (None, 0):
        return "free" if price == 0 else ""
    cur = g.get("currency", "C$")
    return f"{price:,} {cur}" if isinstance(price, int) else f"{price} {cur}"


def rod_hint(name: str) -> str:
    """One short line for the list: how it's obtained and what it costs."""
    g = rod_guide(name)
    if not g:
        return "See the wiki"
    how = g.get("source") or (f"Quest: {g['npc']}" if g.get("npc") else "")
    if how in ("Purchasing", "Purchasable"):
        how = "Buy"
    bits = [how, _money(g), f"Level {g['level']}+" if g.get("level") else ""]
    return " · ".join(b for b in bits if b) or "See the wiki"


def rod_steps(name: str, page: str = "") -> list[str]:
    g = rod_guide(name)
    lines = []
    if page and page != "Limited":
        lines.append(f"Rod Journal page: {page}.")
    if not g:
        lines.append("The wiki has no details for it yet: look it up on the Fisch Wiki.")
        return lines
    src = g.get("source", "")
    if src in ("Purchasing", "Purchasable"):
        lines.append(f"Buy it for {_money(g)}." if _money(g) else "Buy it.")
    elif src == "Crafting":
        lines.append("Craft it" + (f" (costs {_money(g)})" if _money(g) else "") + ".")
    elif src:
        lines.append(f"Needs: {src}" + (f", then {_money(g)}" if _money(g) else "") + ".")
    if g.get("npc"):
        lines.append(f"Comes from {g['npc']}'s quest.")
    if g.get("level"):
        lines.append(f"Needs level {g['level']}.")
    if g.get("hint"):
        lines.append(f"Wiki tip: {g['hint']}")
    return lines


def _rod_cost(name: str) -> tuple:
    """Sort key: easiest first. Plain buys with no level, then by level, then by price; quests and
    "100% Bestiary" rods last."""
    g = rod_guide(name)
    src = g.get("source", "")
    price = g.get("price") if isinstance(g.get("price"), int) else 10 ** 9
    level = g.get("level") or 0
    kind = 0 if src in ("Purchasing", "Purchasable") else 1 if src == "Crafting" else 3 if "Bestiary" in src else 2
    if not g:
        kind = 4
    return (kind, level, price, name)


def rods_start(book: P.ProgressBook, top: int = 6) -> list[tuple[str, str]]:
    """Missing rods that count, easiest first, with their short hint."""
    missing = [r.name for page in P.journal() if not page.limited for r in page.rods if not book.owned(r.name)]
    missing = [n for n in missing if n != P.MASTERLINE]
    missing.sort(key=_rod_cost)
    return [(n, rod_hint(n)) for n in missing[:top]]

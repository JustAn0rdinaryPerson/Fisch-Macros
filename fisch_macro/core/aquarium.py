"""Personal Aquarium: what a fish earns per hour, and the items the aquarium gives.

Rules and numbers from the official Fisch Wiki's Personal Aquarium Calculator
(Tools:Personal Aquarium Calculator, MediaWiki:AquariumCalcV2.js). Earnings scale with weight on a curve
(heavier than the base weight helps less and less), mutations and Shiny/Sparkling are softened when combined,
each duplicate of the same fish earns 25% less, fish food adds a bonus, and Alpha doubles it. Offline, the
aquarium earns a quarter. Values are what the wiki publishes; the game can change them.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from fisch_macro.core import worth

FOODS = {   # name: (money multiplier, XP multiplier)
    "Guppies' Best": (1.05, 1.1),
    "Fish Chow": (1.15, 1.08),
    "Splash Snacks": (1.06, 1.06),
}
ZERO_MONEY_MUTATIONS = ("Putrid",)        # the wiki: a Putrid fish earns no C$ in the aquarium
SKIPPED_MUTATIONS = ("Surreal",)          # not offered by the wiki calculator
ITEMS_PER_HOUR = 12
OFFLINE_SHARE = 0.25

# Item: weight. The chance of an item is its weight over the total.
REWARDS = {
    "Sundial Totem": 5, "Clearcast Totem": 5, "Tempest Totem": 5, "Smokescreen Totem": 3, "Meteor Totem": 3,
    "Eclipse Totem": 1, "Magic Thread": 1, "Luck Potion": 1.25, "Lure Speed Potion": 1.25,
    "All Season Potion": 1.25, "Glitched Potion": 0.25, "Ancient Thread": 0.5, "Mutation Totem": 0.21,
    "Shiny Totem": 0.2, "Sparkling Totem": 0.2, "Dripstone Collapse Totem": 0.2, "Kraken Hunt Totem": 0.2,
    "Megalodon Hunt Totem": 0.2, "Scylla Hunt Totem": 0.2, "Colossal Dragon Hunt Totem": 0.2,
    "Blue Moon Totem": 0.2, "Starfall Totem": 0.2, "Shark Whistle": 0.2, "Bloop Whistle": 0.1,
    "Lunar Thread": 0.1, "Kraken Egg": 0.1, "Megalodon Egg": 0.1, "Orca Egg": 0.1, "Whale Egg": 0.1,
    "Thalass Essence": 0.05, "Tide Essence": 0.05, "Requis Essence": 0.05, "Cursed Nuke": 0.001,
    "Garbage": 8.88, "Bagel": 8.4, "Worm": 8, "Mist Worms": 5, "Coral": 5, "Phantom Leech": 5,
    "Glass Beetle": 5, "Neuro Slug": 4, "Toxic Jelly Core": 4, "Deep Coral": 4, "Shark Head": 3,
    "Nightmare Larva": 3, "Golden Worm": 2, "Glowworm": 0.5, "Enchant Relic": 2.09, "Amethyst": 0.7,
    "Ruby": 0.5, "Opal": 0.3, "Exalted Relic": 0.25, "Lapis Lazuli": 0.2, "Cosmic Relic": 0.05,
    "Twisted Relic": 0.05, "Song of the Deep": 0.01, "Moonstone": 0.01, "Bloop Cosmetic Crate": 0.01,
}
# How many of the rolled item each aquarium drop gives, by the fish's rarity.
AMOUNT_BY_RARITY = {
    "trash": 1, "common": 2, "uncommon": 2, "seed": 2, "unusual": 3, "extinct": 3, "apex": 3, "rare": 4,
    "special": 4, "legendary": 5, "limited": 5, "secret": 5, "mythic": 6, "mythical": 6, "exotic": 7,
    "gemstone": 8, "relic": 9, "fragment": 10, "divine secret": 12,
}


def weight_multiplier(ratio: float) -> float:
    """Weight over base weight -> earnings multiplier (linear below the base weight, a slowing curve above)."""
    if ratio < 1:
        return ratio
    return max(ratio - (ratio - 1) ** (math.log(2) / math.log(2.1)), 1)


def _dampened_mutation(mutation: float, shiny: bool, sparkling: bool) -> float:
    if mutation > 1 and not shiny and not sparkling:
        return mutation - 0.1 * (mutation - 1) ** (math.log(20) / math.log(9))
    return mutation


def _combined(special: float, mutation: float, shiny: bool, sparkling: bool) -> float:
    count = (mutation > 1) + shiny + sparkling
    if count < 2:
        return special
    return special - (special - 1) ** (math.log(20) / math.log(9)) / 5


def food_multiplier(foods: list[str], kind: int = 0) -> float:
    """kind 0 = money, 1 = XP."""
    return math.prod(FOODS[f][kind] for f in foods if f in FOODS)


def earnings(fish: worth.Fish, kg: float, mutation: str = "", duplicates: int = 0, foods: list[str] = (),
             shiny: bool = False, sparkling: bool = False, glitched: bool = False, alpha: bool = False) -> int:
    """C$ per hour while you are online, the wiki's way."""
    if glitched or mutation in ZERO_MONEY_MUTATIONS or not fish.base_kg:
        return 0
    m = worth.mutation(mutation) if mutation else None
    mult = m[2] if m else 1.0
    weight = weight_multiplier(kg / fish.base_kg)
    special = _dampened_mutation(mult, shiny, sparkling) * (1.5 if shiny else 1) * (1.5 if sparkling else 1)
    p = math.ceil(round(weight * fish.base_value, 9))
    p *= _combined(special, mult, shiny, sparkling)
    p *= 0.75 ** max(duplicates, 0)
    p *= food_multiplier(list(foods))
    p /= 4
    if alpha:
        p *= 2
    return math.ceil(round(p, 9))


def xp_per_hour(fish: worth.Fish) -> float:
    """The wiki calculator: a fish's catch XP / 5 per hour (fish food is not counted)."""
    return fish.xp / 5


@dataclass
class Reward:
    item: str
    chance: float           # 0..1 per drop
    per_hour: float         # average amount per hour


def rewards(rarity: str) -> list[Reward]:
    """Items the aquarium gives for a fish of this rarity (12 drops an hour, more items for rarer fish)."""
    total = sum(REWARDS.values())
    amount = AMOUNT_BY_RARITY.get(rarity.casefold(), 0)
    return [Reward(item, w / total, w / total * ITEMS_PER_HOUR * amount) for item, w in REWARDS.items()]


def best_fish(mutation: str = "", weight_ratio: float = 1.0, by: str = "money", exclude: set[str] = frozenset(),
              limit: int = 25) -> list[tuple[worth.Fish, float, int, float]]:
    """[(fish, kg, C$ per hour, XP per hour)] best first, with every fish at base weight x weight_ratio."""
    out = []
    for f in worth.all_fish():
        if f.rarity.casefold() in exclude:
            continue
        kg = f.base_kg * weight_ratio
        out.append((f, kg, earnings(f, kg, mutation), xp_per_hour(f)))
    out.sort(key=lambda r: -(r[3] if by == "xp" else r[2]))
    return out[:limit]

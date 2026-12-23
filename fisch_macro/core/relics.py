"""Which relics a refill may use: always unstarred ones, and by default only plain, Big and Glitched ones.

A relic's tile names its mutations above "Enchant Relic", some in colors that are hard to read. So unless
every relic is fine, a tile only counts when each word on it is known and the lines sit in the middle of
the tile, as they do when none was missed. Stars are looked at in refill.star, whatever is set here.
"""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

from fisch_macro.core import worth
from fisch_macro.core.invui import norm

GLITCHED = "Glitched"                   # from glitch potions; not on the wiki's Mutations page
USUAL = ("glitched", "big")             # fine unless you avoid them
_LOOKS = str.maketrans("q8l1", "gbii")   # letters the text reader mixes up: "Biq" is "Big"


@lru_cache(maxsize=1)
def names() -> list[str]:
    """Everything that can be avoided: the wiki's mutations and attributes, Glitched and the sizes."""
    every = {*worth.mutation_names(), GLITCHED, "Big", "Giant"}
    return sorted(every, key=str.casefold)


def pick(values) -> list[str]:
    """Only the names in names(), in their proper spelling and order."""
    if isinstance(values, str):
        values = values.split(",")
    wanted = {str(v).strip().casefold() for v in values or ()}
    return [n for n in names() if n.casefold() in wanted]


def _same(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


@lru_cache(maxsize=1)
def _known() -> frozenset[str]:
    return frozenset(norm(part) for name in names() for part in name.split())


@lru_cache(maxsize=2048)
def _word(text: str) -> str:
    """The word of a known mutation that a word on screen is, allowing a misread letter or two, or ""."""
    text = norm(text).translate(_LOOKS)
    alike, best = max((_same(text, k.translate(_LOOKS)), k) for k in _known())
    return best if alike >= 0.75 else ""


@dataclass(frozen=True)
class Rule:
    every: bool = False                 # any relic, except the avoided mutations
    avoid: tuple[str, ...] = ()

    @classmethod
    def from_settings(cls, use: str, avoid) -> "Rule":
        return cls(use == "any", tuple(pick(avoid or [])))

    @property
    def careful(self) -> bool:
        """Every word on a tile has to be read."""
        return not self.every or bool(self.avoid)

    def allows(self, word: str) -> bool:
        """This word in front of the relic's name is fine."""
        if not self.careful:
            return True
        text = norm(word)
        if any(_same(text, norm(part)) >= 0.65 for name in self.avoid for part in name.split()):
            return False
        known = _word(word)
        return bool(known) and (self.every or known in USUAL)

    def refuses(self, word: str) -> bool:
        """This word is surely a mutation that isn't allowed (it may also be something else on screen)."""
        return self.careful and bool(_word(word)) and not self.allows(word)

"""Rod interactions: what a rod itself does on the reel, by kind (a slash, a whirlpool, a black hole,
falling stars, a charge meter ...), from data/rod_interactions.json.

They are the rod's doing, never a boss's: the boss tracker (core/bosses.py) names what it sees by the
rod's interactions first, logs it as a rod interaction, and leaves it out of the boss's attacks."""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

from fisch_macro.core import bosses
from fisch_macro.paths import resource_dir

SIZE_OFF = 0.03           # a drop this close to what the interaction takes is that interaction


@dataclass(frozen=True)
class Interaction:
    kind: str                         # slash, whirlpool, black hole ...
    does: str                         # what it does, in a sentence or two
    gain: tuple[float, ...] = ()      # shares of the progress bar it gives at once
    lose: tuple[float, ...] = ()      # ... and takes
    causes: tuple[str, ...] = ()      # what it does to the bar: squeeze, lock or reverse (bosses.KINDS)
    looks: tuple[tuple[float, float, float], ...] = ()   # its colors around the reel (OpenCV hue, sat, val)

    def explains(self, event: str, amount: float = 0.0) -> bool:
        """Could this be what the boss tracker just saw (one of bosses.KINDS)?"""
        if event == "hit":
            return any(abs(amount - x) <= SIZE_OFF for x in self.lose)
        return event in self.causes


@lru_cache(maxsize=1)
def catalog() -> dict[str, tuple[Interaction, ...]]:
    try:
        raw = json.loads((resource_dir() / "data" / "rod_interactions.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {rod: tuple(Interaction(str(i["kind"]), str(i["does"]), tuple(i.get("gain", ())), tuple(i.get("lose", ())),
                                   tuple(i.get("causes", ())), tuple(tuple(c) for c in i.get("looks", ())))
                       for i in items)
            for rod, items in raw["rods"].items()}


def for_rod(rod: str) -> tuple[Interaction, ...]:
    key = (rod or "").strip().casefold()
    return next((v for k, v in catalog().items() if k.casefold() == key), ())


def looks(rod: str) -> list[bosses.Warning]:
    """The colors the rod's interactions show around the reel: never a boss's warning."""
    return [bosses.Warning(zone, *color, 0, bosses.ROD_LOOK_MIN)
            for i in for_rod(rod) for color in i.looks for zone in ("above", "below", "left", "right")]

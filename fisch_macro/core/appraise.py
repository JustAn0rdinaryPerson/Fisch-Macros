"""Auto Appraise: appraises the fish you're holding again and again until it gets what you want.

Needs Fisch's Appraise Fish button in the inventory (the Appraise Anywhere gamepass). You hold the
fish first (open the inventory with `, search it and click it), then press Start. Each round:

1. Read and press Appraise Fish in the inventory.
2. Read the "Appraise for 23C$" box: stop if that would go over your coin limit (Cancel is pressed),
   otherwise press Confirm.
3. Read the note at the lower right ("Appraised Carrot Minnow / Weight Appraised 2.7kg") and stop
   once the fish has a mutation you asked for, or weighs at least what you asked for.

It also stops after the most tries you allow, when a button isn't where it should be, when Roblox
isn't the focused window, or when you press Stop. Every button is read before it is clicked (see
core/invui.py), so it never clicks blind.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable

from fisch_macro.core import invui

log = logging.getLogger("fisch_macro")

FOCUS_WAIT_S = 10.0          # after Start: time to click into Roblox
RESULT_WAIT_S = 3.0          # how long to wait for the note at the lower right to change
POLL_S = 0.25

_COST = re.compile(r"for\s*([\d][\d,.]*)\s*([kKmM]?)\s*C", re.IGNORECASE)
_KG = re.compile(r"([\d]+(?:[.,]\d+)?)\s*k\s*g", re.IGNORECASE)


@lru_cache(maxsize=1)
def _pool_data() -> dict:
    from fisch_macro.paths import resource_dir
    return json.loads((resource_dir() / "data" / "appraisal.json").read_text(encoding="utf-8"))


def pool() -> list[tuple[str, float]]:
    """The mutations the Appraiser can give and their base chance per appraisal in percent, most
    likely first (wiki, Appraiser page). Seasonal ones only appear in their season and aren't listed."""
    return [(m["name"], float(m["chance"])) for m in _pool_data()["mutations"]]


def attributes() -> list[str]:
    """Attributes the Appraiser can add (Shiny, Sparkling)."""
    return list(_pool_data()["attributes"])


def choices() -> list[str]:
    """Everything Stop on can pick: the attributes, then the mutations in the pool."""
    return attributes() + [name for name, _ in pool()]


def pick(values) -> list[str]:
    """Only the names in choices(), in their proper spelling and order. Takes a list, or older
    comma-separated text ("scorched, shiny"); anything the Appraiser can't give is dropped."""
    if isinstance(values, str):
        values = values.split(",")
    wanted = {str(v).strip().casefold() for v in values or ()}
    return [c for c in choices() if c.casefold() in wanted]


@dataclass
class Goal:
    mutations: list[str] = field(default_factory=list)   # stop on any of these (case ignored)
    min_kg: float = 0.0                                   # stop at this weight or more (0 = off)
    max_tries: int = 50
    max_coins: int = 0                                    # 0 = no limit

    @classmethod
    def from_settings(cls, get: Callable[[str], object]) -> "Goal":
        muts = pick(get("appraise.mutations") or [])
        return cls(muts, float(get("appraise.min_kg") or 0), int(get("appraise.max_tries") or 1),
                   int(get("appraise.max_coins") or 0))

    def describe(self) -> str:
        parts = []
        if self.mutations:
            parts.append(" or ".join(self.mutations))
        if self.min_kg:
            parts.append(f"{self.min_kg:g} kg or more")
        return " or ".join(parts) or "nothing (no goal set)"


@dataclass
class Result:
    mutations: list[str]
    kg: float | None
    text: str


def parse_cost(text: str) -> int | None:
    """The price in "Appraise for 23C$" (also 1.2K, 3M), or None."""
    m = _COST.search(text or "")
    if not m:
        return None
    try:
        value = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    return int(round(value * {"k": 1_000, "m": 1_000_000}.get(m.group(2).lower(), 1)))


def _fish_names() -> list[str]:
    from fisch_macro.core import worth
    return sorted((f.name for f in worth.all_fish()), key=len, reverse=True)


def _has(text: str, word: str) -> bool:
    return re.search(rf"(?<![a-z]){re.escape(word.lower())}(?![a-z])", text) is not None


def parse_result(text: str, names: list[str], fish: list[str] | None = None) -> Result:
    """The mutations named and the weight in the note at the lower right. The fish's own name is
    taken out first, so a fish called "Carrot Minnow" doesn't count as the Carrot mutation."""
    low = f" {(text or '').lower()} "
    for f in (fish if fish is not None else _fish_names()):
        if _has(low, f):
            low = low.replace(f.lower(), " ", 1)
            break
    found = []
    for name in names:                       # longest first, so a long name isn't split up
        if _has(low, name):
            found.append(name)
            low = low.replace(name.lower(), " ")
    kg = None
    m = list(_KG.finditer(text or ""))
    if m:
        try:
            kg = float(m[-1].group(1).replace(",", "."))
        except ValueError:
            kg = None
    return Result(found, kg, low.strip())


def reached(goal: Goal, result: Result) -> str:
    """Why the goal is reached, or "". Goal words are looked for in the note with the fish's name
    taken out, so words that aren't wiki mutations (Big, Giant...) work too."""
    for want in goal.mutations:
        if any(m.casefold() == want.casefold() for m in result.mutations) or _has(f" {result.text} ", want):
            return f"got {want}"
    if goal.min_kg and result.kg is not None and result.kg >= goal.min_kg:
        return f"weighs {result.kg:g} kg"
    return ""


class Appraiser:
    """Runs the rounds on its own thread. on_progress(dict) after each round; on_done(reason)."""

    def __init__(self, inv: invui.Inventory, goal: Goal, names: list[str], fish: list[str] | None = None,
                 on_progress: Callable[[dict], None] = lambda info: None,
                 on_done: Callable[[str], None] = lambda reason: None,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 focused: Callable[[], bool] = lambda: True):
        self.inv, self.goal, self.names, self.fish = inv, goal, names, fish
        self.on_progress, self.on_done = on_progress, on_done
        self.sleep, self.clock, self.focused = sleep, clock, focused
        self._stop = threading.Event()
        self.tries = 0
        self.spent = 0
        self.last: Result | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run_safely, name="appraise", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def join(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def _run_safely(self) -> None:
        try:
            reason = self.run()
        except Exception:  # never leave it half way without saying so
            log.exception("Auto Appraise hit an error and stopped")
            reason = "it hit an error (see the log)"
        log.info("Auto Appraise stopped: %s (%d tries, %d C$)", reason, self.tries, self.spent)
        self.on_done(reason)

    def run(self) -> str:
        if not self.goal.mutations and not self.goal.min_kg:
            return "no goal set: pick mutations or a weight first"
        log.info("Auto Appraise: going for %s, at most %d tries%s", self.goal.describe(), self.goal.max_tries,
                 f" and {self.goal.max_coins} C$" if self.goal.max_coins else "")
        end = self.clock() + FOCUS_WAIT_S
        while not self.focused():
            if self._stop.is_set():
                return "stopped by you"
            if self.clock() >= end:
                return f"Roblox wasn't the focused window within {FOCUS_WAIT_S:.0f} s"
            self.sleep(POLL_S)
        if not self.inv.open():
            return "couldn't open the inventory (is Roblox focused, and do you have Appraise Anywhere?)"
        while self.tries < self.goal.max_tries:
            if self._stop.is_set():
                return "stopped by you"
            if not self.focused():
                return "Roblox stopped being the focused window"
            before = self.inv.text("result")
            if not self.inv.press("buttons", "Appraise"):
                return "the Appraise Fish button wasn't seen"
            box = self.inv.text("confirm")
            cost = parse_cost(box)
            if self.inv.find("confirm", "Confirm") is None:
                return "no Confirm box came up (are you holding a fish?)"
            if self.goal.max_coins and cost is not None and self.spent + cost > self.goal.max_coins:
                self.inv.press("confirm", "Cancel")
                return f"the next try ({cost} C$) would go over your {self.goal.max_coins} C$ limit"
            if self._stop.is_set():
                self.inv.press("confirm", "Cancel")
                return "stopped by you"
            if not self.inv.press("confirm", "Confirm"):
                return "Confirm couldn't be pressed"
            self.tries += 1
            self.spent += cost or 0
            result = self._wait_result(before)
            self.last = result
            self.on_progress({"tries": self.tries, "spent": self.spent, "text": result.text,
                              "mutations": result.mutations, "kg": result.kg})
            why = reached(self.goal, result)
            if why:
                return f"done: {why}"
        return f"tried {self.goal.max_tries} times without getting {self.goal.describe()}"

    def _wait_result(self, before: str) -> Result:
        end = self.clock() + RESULT_WAIT_S
        text = ""
        while self.clock() < end:
            text = self.inv.text("result")
            if text and text != before and "apprais" in text.lower():
                break
            self.sleep(POLL_S)
        return parse_result(text, self.names, self.fish)

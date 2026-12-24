"""Rod passives as numbers: what each rod's own ability adds to a catch, and how it changes enchants.

The data is fisch_macro/data/rod_passives.json, written from tools/wiki-data/rod_passives.psv (the notes at the top
of that file explain every effect). It comes from the Ability box of each rod's page on the official wiki.

A rod has effects that are always on and "states" that are only on some of the time: a time of day, a season, a buff
from perfect catches, or a mode the player switches to. Without a picked state everything counts at its share of the
time, so a passive that works at Night counts half. Picking a state counts that one in full and the others not at all.

Passives that can't be turned into a number are not guessed: they are named in the state's note, which the app shows.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field, replace
from functools import lru_cache

from fisch_macro.paths import resource_dir

MODE = "mode: "
WITH_ENCHANT = "enchant: "
MOVE_S = 2.0          # seconds between fish movements, for "chance per fish movement" slashes (an estimate)
HARD_CONTROL = -0.15  # control can't go below this (Duskwire's passive uses what is past it)

# Effects that add up, and effects that multiply.
ADDED = ("lure", "luck", "control", "resilience", "progress", "forced", "true", "weight", "xp", "dup", "timed", "shiny",
         "sparkling", "basevalue")
MULTIPLIED = ("luckx", "weightx", "xpx", "valuex", "statsx")
FLAGS = ("slash", "freeze", "noshiny", "noslash")
RULES = ("enchant_control", "control_max", "slashx", "set_progress", "control_to_progress")

SEASONS = ("Spring", "Summer", "Autumn", "Winter")
TIMES = ("Day", "Night")
WEATHERS = ("Clear", "Foggy", "Rain", "Windy", "Stormy", "Aurora Borealis", "Eclipse", "Starfall", "Rainbow")


@dataclass
class Effects:
    """A set of effects, ready for the maths. tick is reel progress in % per second, start is one-time progress."""
    add: dict[str, float] = field(default_factory=dict)
    mult: dict[str, float] = field(default_factory=dict)
    muts: dict[str, float] = field(default_factory=dict)
    tick: float = 0.0
    start: float = 0.0
    kg_inf: bool = False
    flags: frozenset = frozenset()
    rules: dict[str, float] = field(default_factory=dict)
    boosts: dict[str, float] = field(default_factory=dict)     # {event: how strong its enchants are here}

    def get(self, key: str) -> float:
        return self.mult.get(key, 1.0) if key in MULTIPLIED else self.add.get(key, 0.0)

    def plus(self, other: "Effects", share: float = 1.0) -> "Effects":
        """These effects with another set on top that is on for `share` of the time."""
        add, mult, muts = dict(self.add), dict(self.mult), dict(self.muts)
        for k, v in other.add.items():
            add[k] = add.get(k, 0.0) + v * share
        for k, v in other.mult.items():
            mult[k] = mult.get(k, 1.0) * (1 + (v - 1) * share)
        for k, v in other.muts.items():
            muts[k] = muts.get(k, 0.0) + v * share
        sure = share >= 0.5         # yes/no effects count when they are on at least half the time
        return Effects(add, mult, muts, self.tick + other.tick * share, self.start + other.start * share,
                       self.kg_inf or (other.kg_inf and sure), self.flags | other.flags if sure else self.flags,
                       {**self.rules, **other.rules} if sure else self.rules,
                       {**self.boosts, **other.boosts} if sure else self.boosts)


@dataclass(frozen=True)
class State:
    name: str                       # "" = always on
    share: float
    effects: tuple[str, ...]
    note: str = ""

    @property
    def mode(self) -> bool:
        return self.name.startswith(MODE)

    @property
    def enchant(self) -> str:
        """The enchant this state needs ("" for most)."""
        return self.name[len(WITH_ENCHANT):] if self.name.startswith(WITH_ENCHANT) else ""

    @property
    def label(self) -> str:
        return self.name[len(MODE):] if self.mode else self.name

    @property
    def parsed(self) -> Effects:
        return parse_effects(self.effects)


def _numbers(text: str) -> list[float]:
    return [float(x) for x in text.split(":")]


@lru_cache(maxsize=1024)
def parse_effects(parts: tuple[str, ...]) -> Effects:
    """Turns ("weight=65", "mut:Merry=10", "every=3:10") into Effects. Raises ValueError on anything it doesn't know."""
    e = Effects()
    flags = set()
    for part in parts:
        key, eq, value = part.partition("=")
        if key.startswith("mut:"):
            names = key[4:].split("/")
            for n in names:
                e.muts[n] = e.muts.get(n, 0.0) + float(value) / len(names)
        elif key.startswith("boost:"):
            e.boosts[key[6:]] = float(value)
        elif key == "timed":                       # seconds per extra fish -> extra fish per second, so they add up
            e.add[key] = e.add.get(key, 0.0) + 1 / float(value)
        elif key in ADDED:
            e.add[key] = e.add.get(key, 0.0) + float(value)
        elif key in MULTIPLIED:
            e.mult[key] = e.mult.get(key, 1.0) * float(value)
        elif key in RULES:
            e.rules[key] = float(value)
        elif key == "kg" and value == "inf":
            e.kg_inf = True
        elif key == "start":
            amount, chance = (*_numbers(value), 100.0)[:2]
            e.start += amount * chance / 100
        elif key == "move":
            chance, amount = _numbers(value)
            e.tick += chance / 100 * amount / MOVE_S
        elif key == "every":
            seconds, amount, chance = (*_numbers(value), 100.0)[:3]
            e.tick += amount * chance / 100 / seconds
        elif key in FLAGS and not eq:
            flags.add(key)
        else:
            raise ValueError(f"unknown passive effect: {part}")
    return replace(e, flags=frozenset(flags))


@lru_cache(maxsize=1)
def _raw() -> dict:
    return json.loads((resource_dir() / "data" / "rod_passives.json").read_text(encoding="utf-8"))


def retrieved() -> str:
    return _raw()["_retrieved"]


@lru_cache(maxsize=512)
def states(rod: str) -> tuple[State, ...]:
    return tuple(State(s["state"], s["share"], tuple(s["effects"]), s.get("note", ""))
                 for s in _raw()["rods"].get(rod, []))


def choices(rod: str) -> list[tuple[str, str]]:
    """(label, state name) for a picker: the average first, then each state. A rod whose passive has modes has no
    average, since one mode is always on: its modes come first. Empty when there is nothing to pick."""
    found = [s for s in states(rod) if s.name and not s.enchant]
    modes = [(s.label, s.name) for s in found if s.mode]
    rest = [(s.label, s.name) for s in found if not s.mode]
    if not modes and not rest:
        return []
    return (modes or [("On average", "")]) + rest


@lru_cache(maxsize=2048)
def active(rod: str, state: str = "", enchants: tuple[str, ...] = ()) -> Effects:
    """Everything the rod's passive does, on average or in one picked state, with these enchants on it."""
    out = Effects()
    all_states = states(rod)
    first_mode = next((s.name for s in all_states if s.mode), "")
    picked = next((s for s in all_states if s.name and s.name == state), None)
    mode = picked.name if picked is not None and picked.mode else first_mode
    for s in all_states:
        if not s.name:
            out = out.plus(s.parsed)
        elif s.enchant:
            if s.enchant in enchants:
                out = out.plus(s.parsed)
        elif s.mode:
            if s.name == mode:
                out = out.plus(s.parsed)
        elif picked is None or picked.mode:
            out = out.plus(s.parsed, s.share)
        elif s is picked:
            out = out.plus(s.parsed)
    return replace(out, muts={n: c for n, c in out.muts.items() if c > 0})


def enchant_stats(rod: str, enchants: tuple[str, ...]) -> float:
    """What the rod's base stats are multiplied by because of the enchant on it (Nevermoor with Sub-Zero: 1.2)."""
    return math.prod(s.parsed.get("statsx") for s in states(rod) if s.enchant and s.enchant in enchants)


@lru_cache(maxsize=4096)
def replaces_enchant(rod: str, enchant: str) -> bool:
    """The rod has its own version of this enchant's weight and mutations (Nevermoor and Sub-Zero)."""
    return any(s.enchant == enchant for s in states(rod))


# ----------------------------------------------------------------------------- in words

_ADD_WORDS = {
    "lure": "{:+g}% lure speed", "luck": "{:+g}% luck", "control": "{:+g} control", "resilience": "{:+g}% resilience",
    "progress": "{:+g}% progress speed", "forced": "{:+g}% forced progress speed", "true": "{:+g}% true progress speed",
    "weight": "{:+g}% fish weight", "xp": "{:+g}% XP", "dup": "about {:g} extra fish per 100 catches",
    "shiny": "{:+g}% Shiny chance", "sparkling": "{:+g}% Sparkling chance",
    "basevalue": "{:+g}% of the fish's base value in C$",
}
_MULT_WORDS = {"luckx": "×{:g} luck", "weightx": "×{:g} fish weight", "xpx": "×{:g} XP", "valuex": "×{:g} sell value",
               "statsx": "×{:g} rod stats"}
_FLAG_WORDS = {"slash": "slashes the fish", "freeze": "freezes or stuns the fish", "noshiny": "no Shiny or Sparkling fish",
               "noslash": "no slashes"}
_RULE_WORDS = {
    "enchant_control": "control from enchants counts ×{:g}", "control_max": "control stops at {:g}",
    "slashx": "slashes from enchants count ×{:g}", "set_progress": "progress speed is always {:+g}%",
    "control_to_progress": "control below -0.15 turns into progress speed",
}


def effect_words(part: str) -> str:
    key, _, value = part.partition("=")
    if key.startswith("mut:"):
        names = key[4:].split("/")
        if float(value) < 0:
            return f"{-float(value):g}% less {names[0]}"
        return f"{float(value):g}% chance of {' or '.join(names)}"
    if key.startswith("boost:"):
        return f"{key[6:]} enchants are {round((float(value) - 1) * 100):g}% stronger"
    if key == "timed":
        return f"an extra fish every {float(value):g} s"
    if key == "kg":
        return "no weight limit"
    if key == "start":
        amount, chance = (*_numbers(value), 100.0)[:2]
        return f"+{amount:g}% progress once per reel" + (f" ({chance:g}% chance)" if chance < 100 else "")
    if key == "move":
        chance, amount = _numbers(value)
        return f"{chance:g}% chance per fish movement for +{amount:g}% progress"
    if key == "every":
        seconds, amount, chance = (*_numbers(value), 100.0)[:3]
        odds = f"a {chance:g}% chance of " if chance < 100 else ""
        return f"{odds}+{amount:g}% progress every {seconds:g} s"
    for words in (_ADD_WORDS, _MULT_WORDS, _RULE_WORDS):
        if key in words:
            return words[key].format(float(value))
    return _FLAG_WORDS.get(key, part)


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def describe(rod: str, progress_speed: float = 0) -> list[str]:
    """The rod's passive in words, one line per state, and what of it isn't in the numbers."""
    lines, notes = [], []
    for s in states(rod):
        words = [effect_words(p) for p in s.effects]
        if not s.name and progress_speed:
            words.append(f"{progress_speed:+g}% progress speed (already in its stats)")
        if s.note and s.note not in notes:
            notes.append(s.note)
        if not words:
            continue
        text = ", ".join(words)
        if not s.name:
            lines.append(f"Always: {text}.")
        elif s.mode:
            lines.append(f"{s.label} mode: {text}.")
        elif s.enchant:
            lines.append(f"With {s.enchant}: {text}.")
        elif s.share <= 0:
            lines.append(f"{s.label} (only counted when you pick it): {text}.")
        else:
            lines.append(f"{s.label} (counted {s.share * 100:.0f}% of the time): {text}.")
    if not states(rod):
        if progress_speed:
            return [f"Always: {progress_speed:+g}% progress speed (already in its stats)."]
        return ["This rod has no passive on the wiki."]
    if progress_speed and not any(line.startswith("Always") for line in lines) and any(s.effects for s in states(rod)):
        lines.insert(0, f"Always: {progress_speed:+g}% progress speed (already in its stats).")
    if notes:
        lines.append("Not counted or estimated: " + " ".join(_capital(n) for n in notes))
    return lines


# ----------------------------------------------------------------------------- for the Catch chance calculator

def chance_stats(rows: list[dict], rod_luck: float) -> list[dict]:
    """A rod's luck and weight limit passives as the calculator's stat sets: [{luck, luck_multiply, strength, c}].
    The calculator uses the first set whose conditions fit, so each set also holds the always-on part."""
    always = Effects()
    for r in rows:
        if not r["state"]:
            always = always.plus(parse_effects(tuple(r["effects"])))

    def stats(e: Effects) -> dict:
        out: dict = {}
        luck = e.get("luck") + rod_luck * (e.get("statsx") - 1)
        if luck:
            out["luck"] = round(luck, 2)
        if e.get("luckx") != 1:
            out["luck_multiply"] = round(e.get("luckx") - 1, 3)
        if e.kg_inf:
            out["strength"] = 9007199254740991
        return out

    base = stats(always)
    out = []
    for r in rows:
        s = State(r["state"], r["share"], tuple(r["effects"]))
        mine = stats(always.plus(s.parsed))
        if not s.name or mine == base:
            continue
        if s.enchant:
            cond = ["enchant", "any", [s.enchant]]
        elif s.name in TIMES:
            cond = ["time", "any", [s.name]]
        elif s.name in SEASONS:
            cond = ["season", "any", [s.name]]
        elif s.name in WEATHERS:
            cond = ["weather", "any", [s.name]]
        else:
            cond = ["passiveState", "any", [s.label]]
        out.append({**mine, "c": [cond]})
    if base:
        out.append(base)
    return out


# ----------------------------------------------------------------------------- mutations

def share_out(chances: dict[str, float], value, priority) -> dict[str, float]:
    """Mutation chances after the game's 100% limit: a fish has one mutation, and when the chances add up to more
    than 100%, higher priority (then higher value) mutations keep theirs and the rest are cut (wiki, Mutations page)."""
    left = 100.0
    out: dict[str, float] = {}
    for name in sorted(chances, key=lambda n: (-priority(n), -value(n), n)):
        got = min(max(0.0, chances[name]), left)
        if got > 0:
            out[name] = got
            left -= got
    return out


def slash_tick(text: str) -> float:
    """Progress in % per second from the slashes an enchant's effect text describes (0 when it gives no numbers)."""
    tick = 0.0
    for m in re.finditer(r"(\d+(?:\.\d+)?)% chance per fish movement to slash for \+(\d+(?:\.\d+)?)%", text):
        tick += float(m.group(1)) / 100 * float(m.group(2)) / MOVE_S
    for m in re.finditer(r"(\d+(?:\.\d+)?)% chance per second to slash for \+(\d+(?:\.\d+)?)%", text):
        tick += float(m.group(1)) / 100 * float(m.group(2))
    return tick if math.isfinite(tick) else 0.0

"""Progress tracking: the Bestiary (fish caught), the Rod Journal (rods owned) and Rod Mastery quests.

What there is to collect comes from data/progress.json (built from the Fisch Wiki by
tools/import_wiki_data.py progress). What the player has done is kept only on their PC in
progress.json in the app's data folder, and can be ticked by hand or filled in by the Bestiary scan
(core/bookscan.py).

Rules from the wiki's Bestiary page: Secret, Apex, Divine Secret and Limited fish don't count toward
completion, and limited rods don't count toward the Rod Journal's 100%. 100% of both gives the
Masterline Rod. The Masterline Rod's own mastery quests are done by finishing a third, two thirds and
all of every other rod's quests, so those three are worked out instead of ticked.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from fisch_macro.paths import data_dir, resource_dir

log = logging.getLogger("fisch_macro")

MASTERLINE = "Masterline Rod"
MASTERLINE_SHARES = (1 / 3, 2 / 3, 1.0)       # its quests 1-3: a third, two thirds, all other quests
VERSION = 1


# ------------------------------------------------------------------ what there is to collect
@dataclass(frozen=True)
class Fish:
    name: str
    rarity: str
    counts: bool            # counts toward the page's completion


@dataclass(frozen=True)
class BestiaryPage:
    name: str
    fish: tuple[Fish, ...]
    limited: bool           # only event fish (the Limited Fish tab); never counts toward 100%
    reward: str

    @property
    def counted(self) -> tuple[Fish, ...]:
        return tuple(f for f in self.fish if f.counts)


@dataclass(frozen=True)
class Rod:
    name: str
    xp: int
    mastery: bool


@dataclass(frozen=True)
class JournalPage:
    name: str
    rods: tuple[Rod, ...]
    limited: bool


@dataclass(frozen=True)
class Quest:
    name: str
    task: str
    reward: str


@dataclass(frozen=True)
class Mastery:
    rod: str
    level: int
    grand: str
    quests: tuple[Quest, ...]


@lru_cache(maxsize=1)
def _data() -> dict:
    return json.loads((resource_dir() / "data" / "progress.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def bestiary() -> tuple[BestiaryPage, ...]:
    return tuple(BestiaryPage(p["name"], tuple(Fish(f["name"], f["rarity"], f["counts"]) for f in p["fish"]),
                              p["limited"], p.get("reward", "")) for p in _data()["bestiary"])


@lru_cache(maxsize=1)
def journal() -> tuple[JournalPage, ...]:
    return tuple(JournalPage(p["name"], tuple(Rod(r["name"], r["xp"], r["mastery"]) for r in p["rods"]),
                             p["limited"]) for p in _data()["journal"])


@lru_cache(maxsize=1)
def masteries() -> tuple[Mastery, ...]:
    return tuple(Mastery(m["rod"], m["level"], m["grand"],
                         tuple(Quest(q["name"], q["task"], q["reward"]) for q in m["quests"]))
                 for m in _data()["mastery"])


def mastery(rod: str) -> Mastery | None:
    return next((m for m in masteries() if m.rod == rod), None)


def source() -> tuple[str, str]:
    d = _data()
    return d.get("_source", ""), d.get("_retrieved", "")


def not_counted() -> list[str]:
    return list(_data().get("not_counted", []))


def all_fish_names() -> list[str]:
    seen, out = set(), []
    for page in bestiary():
        for f in page.fish:
            if f.name not in seen:
                seen.add(f.name)
                out.append(f.name)
    return out


def all_rod_names() -> list[str]:
    return [r.name for page in journal() for r in page.rods]


# ------------------------------------------------------------------ what the player has done
def progress_file() -> Path:
    return data_dir() / "progress.json"


def quest_key(rod: str, quest: str) -> str:
    return f"{rod}|{quest}"


_KEY = re.compile(r"[^a-z0-9]+")


def norm(text: str) -> str:
    return _KEY.sub("", str(text).casefold())


class ProgressBook:
    """The player's ticks: fish caught, rods owned and mastery quests done. Saved at once on every change.

    A tick can come from the player ("you") or from the Bestiary scan ("scan"). A scan never un-ticks
    something the player ticked by hand unless it actually saw it as not done.
    """

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else progress_file()
        self._lock = threading.Lock()
        self.fish: set[str] = set()
        self.rods: set[str] = set()
        self.quests: set[str] = set()
        self.scanned: dict[str, str] = {}       # "bestiary"/"rods" -> when the last scan finished
        self.page_percent: dict[str, float] = {}  # what the game's page footer said, by page name
        self.listeners: list = []
        self.load()

    # -- file
    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("not an object")
            self.fish = {str(x) for x in raw.get("fish", []) if isinstance(x, str)}
            self.rods = {str(x) for x in raw.get("rods", []) if isinstance(x, str)}
            self.quests = {str(x) for x in raw.get("quests", []) if isinstance(x, str)}
            self.scanned = {str(k): str(v) for k, v in dict(raw.get("scanned", {})).items()}
            self.page_percent = {str(k): float(v) for k, v in dict(raw.get("page_percent", {})).items()
                                 if isinstance(v, (int, float))}
        except (OSError, ValueError, TypeError) as exc:
            log.warning("Progress: %s couldn't be read (%s); starting empty and keeping the old file as .bad",
                        self.path.name, exc)
            try:
                self.path.replace(self.path.with_suffix(".json.bad"))
            except OSError:
                pass

    def save(self) -> None:
        with self._lock:
            text = json.dumps({
                "version": VERSION,
                "fish": sorted(self.fish), "rods": sorted(self.rods), "quests": sorted(self.quests),
                "scanned": self.scanned, "page_percent": self.page_percent,
            }, indent=1, ensure_ascii=False)
            tmp = self.path.with_suffix(".tmp")
            try:
                tmp.write_text(text, encoding="utf-8")
                tmp.replace(self.path)
            except OSError as exc:
                log.warning("Progress: couldn't save %s (%s)", self.path, exc)
        for fn in list(self.listeners):
            try:
                fn()
            except Exception:  # noqa: BLE001 - a closed window's callback must not stop saving
                log.debug("Progress listener failed", exc_info=True)

    # -- changes
    def set_fish(self, name: str, caught: bool, save: bool = True) -> None:
        (self.fish.add if caught else self.fish.discard)(name)
        if save:
            self.save()

    def set_rod(self, name: str, owned: bool, save: bool = True) -> None:
        (self.rods.add if owned else self.rods.discard)(name)
        if save:
            self.save()

    def set_quest(self, rod: str, quest: str, done: bool, save: bool = True) -> None:
        key = quest_key(rod, quest)
        (self.quests.add if done else self.quests.discard)(key)
        if save:
            self.save()

    def apply_scan(self, kind: str, seen: dict[str, bool], percents: dict[str, float] | None = None) -> int:
        """Takes what a scan saw: name -> True (caught/owned) or False (seen as not yet). Returns how many changed."""
        target = self.fish if kind == "bestiary" else self.rods
        changed = 0
        for name, done in seen.items():
            if done and name not in target:
                target.add(name)
                changed += 1
            elif not done and name in target:
                target.discard(name)
                changed += 1
        if percents:
            self.page_percent.update(percents)
        self.scanned[kind] = datetime.now().isoformat(timespec="seconds")
        self.save()
        return changed

    def reset(self, kind: str) -> None:
        if kind == "bestiary":
            self.fish.clear()
            self.page_percent.clear()
        elif kind == "rods":
            self.rods.clear()
        elif kind == "mastery":
            self.quests.clear()
        self.scanned.pop(kind, None)
        self.save()

    # -- reading
    def caught(self, name: str) -> bool:
        return name in self.fish

    def owned(self, name: str) -> bool:
        return name in self.rods

    def quest_done(self, rod: str, quest: str, index: int | None = None) -> bool:
        if rod == MASTERLINE and index is not None and index < len(MASTERLINE_SHARES):
            return self.masterline_share() >= MASTERLINE_SHARES[index] - 1e-9
        return quest_key(rod, quest) in self.quests

    def masterline_share(self) -> float:
        """How much of every other rod's mastery quests are done (0..1), which unlocks the Masterline quests."""
        total = done = 0
        for m in masteries():
            if m.rod == MASTERLINE:
                continue
            for q in m.quests:
                total += 1
                done += quest_key(m.rod, q.name) in self.quests
        return done / total if total else 0.0

    # -- totals
    def page_count(self, page: BestiaryPage) -> tuple[int, int]:
        counted = page.counted
        return sum(f.name in self.fish for f in counted), len(counted)

    def bestiary_total(self) -> tuple[int, int]:
        have = total = 0
        for page in bestiary():
            if page.limited:
                continue
            h, t = self.page_count(page)
            have, total = have + h, total + t
        return have, total

    def journal_count(self, page: JournalPage) -> tuple[int, int]:
        return sum(r.name in self.rods for r in page.rods), len(page.rods)

    def journal_total(self) -> tuple[int, int]:
        have = total = 0
        for page in journal():
            if page.limited:
                continue
            h, t = self.journal_count(page)
            have, total = have + h, total + t
        return have, total

    def mastery_count(self, m: Mastery) -> tuple[int, int]:
        return sum(self.quest_done(m.rod, q.name, i) for i, q in enumerate(m.quests)), len(m.quests)

    def mastery_total(self) -> tuple[int, int]:
        have = total = 0
        for m in masteries():
            h, t = self.mastery_count(m)
            have, total = have + h, total + t
        return have, total

    def missing_fish(self, page: BestiaryPage) -> list[Fish]:
        return [f for f in page.counted if f.name not in self.fish]

    def missing_rods(self) -> list[tuple[str, Rod]]:
        return [(p.name, r) for p in journal() if not p.limited for r in p.rods if r.name not in self.rods]


def percent(have: int, total: int) -> float:
    return 100.0 * have / total if total else 100.0

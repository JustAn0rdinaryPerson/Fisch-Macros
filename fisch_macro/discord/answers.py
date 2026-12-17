"""Answers to the bot's slash commands and plain questions, from this PC's own stats.

Reads the live session and history.db (read-only, on the bot's own thread). Every answer is plain
text for a Discord message; fish names read off the screen are escaped (api.plain).
"""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path

from fisch_macro.core import worth
from fisch_macro.discord.api import plain


@dataclass
class Live:
    stats: object | None = None      # SessionStats of the current or last session
    running: bool = False
    paused: bool = False
    rod: str = ""
    demo: bool = False


@dataclass
class Source:
    history_path: Path | None = None
    live: object = field(default=lambda: Live())     # callable returning Live
    include_demo: bool = False
    now: object = field(default=time.time)

    def rows(self, sql: str, args=()) -> list:
        if not self.history_path or not Path(self.history_path).exists():
            return []
        db = sqlite3.connect(f"file:{Path(self.history_path).as_posix()}?mode=ro", uri=True, timeout=5)
        try:
            return db.execute(sql, args).fetchall()
        except sqlite3.Error:
            return []
        finally:
            db.close()

    def demo_sql(self) -> str:
        return "" if self.include_demo else " AND demo = 0"


# ------------------------------------------------------------------ shared bits
def duration(seconds: float) -> str:
    m = int(seconds // 60)
    return f"{m // 60} h {m % 60} min" if m >= 60 else f"{m} min"


def catch_line(fish: str, kg) -> tuple[str, worth.Priced]:
    p = worth.price(fish, kg)
    name = plain(p.label or fish or "a fish", 80)
    weight = f" ({kg:g} kg)" if kg else ""
    val = f", {worth.money(p.value)}" if p.value is not None else ""
    return f"{name}{weight}{val}", p


def run_worth(records) -> tuple[int, int, list]:
    """(total C$, catches that couldn't be priced, [(value, fish, kg)] best first)."""
    total, unpriced, priced = 0, 0, []
    for r in records:
        if not r.ok:
            continue
        p = worth.price(r.fish, r.kg)
        if p.value is None:
            unpriced += 1
        else:
            total += p.value
            priced.append((p.value, r.fish, r.kg))
    priced.sort(key=lambda t: -t[0])
    return total, unpriced, priced


def _unpriced_note(n: int) -> str:
    return (f"\n-# {n} catch{'es' if n != 1 else ''} not counted: the fish's name or weight wasn't read."
            if n else "")


# ------------------------------------------------------------------ commands
def stats(src: Source) -> str:
    live = src.live()
    s = live.stats
    if s is None or not s.records:
        return "No fish yet this session." + (" The macro is fishing now." if live.running else "")
    state = "paused" if live.paused else "fishing" if live.running else "stopped"
    total, unpriced, _ = run_worth(s.records)
    hours = s.elapsed() / 3600
    lines = [f"**Session** ({state}{', demo' if live.demo else ''}): {duration(s.elapsed())}"
             + (f" with {plain(live.rod, 60)}" if live.rod else ""),
             f"Caught **{s.caught}**, lost {s.failed} ({s.success_rate:.0%} landed), {s.per_hour():.0f} per hour",
             f"Worth **{worth.money(total)}**" + (f" ({worth.money(total / hours)} per hour)" if hours > 0.05 else ""),
             f"Best streak {s.best_streak}, now {s.streak} in a row. Average reel {s.avg_reel_s:.1f} s"]
    return "\n".join(lines) + _unpriced_note(unpriced)


def worth_now(src: Source, top: int = 5) -> str:
    s = src.live().stats
    if s is None or not s.records:
        return "Nothing caught this run yet, so it's worth C$0."
    total, unpriced, priced = run_worth(s.records)
    lines = [f"**This run is worth {worth.money(total)}** ({s.caught} fish)"]
    if priced:
        lines.append("Most valuable:")
        for v, fish, kg in priced[:top]:
            lines.append(f"- {catch_line(fish, kg)[0]}")
    return "\n".join(lines) + _unpriced_note(unpriced)


def worth_board(stats_obj, running: bool) -> str:
    """The text of the always-updated message in #fish-worth."""
    total, unpriced, priced = run_worth(stats_obj.records)
    hours = stats_obj.elapsed() / 3600
    lines = [f"## Run total: {worth.money(total)}",
             f"{stats_obj.caught} fish in {duration(stats_obj.elapsed())}"
             + (f", {worth.money(total / hours)} per hour" if hours > 0.05 else ""),
             f"{'Still fishing' if running else 'Run ended'} · updated <t:{int(time.time())}:R>"]
    if priced:
        lines.append("Top catches: " + ", ".join(catch_line(f, k)[0] for _v, f, k in priced[:3]))
    return "\n".join(lines) + _unpriced_note(unpriced)


def _day_start(now: float) -> float:
    t = time.localtime(now)
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))


def today(src: Source) -> str:
    rows = src.rows("SELECT fish, kg, ok FROM catches WHERE at >= ? AND reason != 'shake timeout'"
                    + src.demo_sql(), (_day_start(src.now()),))
    caught = [r for r in rows if r[2]]
    if not rows:
        return "No fishing today yet."
    total, unpriced = 0, 0
    for fish, kg, _ok in caught:
        v = worth.price(fish, kg).value
        if v is None:
            unpriced += 1
        else:
            total += v
    return (f"**Today:** {len(caught)} fish caught, {len(rows) - len(caught)} got away. "
            f"Worth **{worth.money(total)}**." + _unpriced_note(unpriced))


def best(src: Source) -> str:
    rows = src.rows("SELECT fish, kg, at FROM catches WHERE ok = 1 AND fish != ''" + src.demo_sql())
    if not rows:
        return "No named catches in your history yet (fish names are read from the catch message)."
    priced = []
    for fish, kg, at in rows:
        v = worth.price(fish, kg).value
        priced.append((v if v is not None else -1, fish, kg, at))
    lines = ["**Most valuable catches:**"]
    for v, fish, kg, at in sorted(priced, key=lambda t: -t[0])[:5]:
        if v < 0:
            break
        lines.append(f"- {catch_line(fish, kg)[0]} on {time.strftime('%b %d', time.localtime(at))}")
    heavy = max((r for r in rows if r[1]), key=lambda r: r[1], default=None)
    if heavy:
        lines.append(f"**Heaviest:** {plain(heavy[0], 80)} at {heavy[1]:g} kg")
    return "\n".join(lines)


def fish_info(src: Source, name: str) -> str:
    name = " ".join(str(name).split())[:60]
    _muts, base = worth.split_name(name)
    hits = worth.search(base) or worth.search(name)
    f = hits[0] if hits else None
    key = f.name if f else base
    rows = src.rows("SELECT SUM(ok), SUM(1 - ok), MAX(CASE WHEN ok = 1 THEN kg END), MAX(at) FROM catches "
                    "WHERE fish LIKE ? ESCAPE '\\' AND reason != 'shake timeout'" + src.demo_sql(),
                    ("%" + key.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_"),))
    caught, lost, heaviest, last = rows[0] if rows else (None, None, None, None)
    lines = []
    if f:
        lines.append(f"**{plain(f.name, 80)}** ({f.rarity}): {worth.money(f.base_value)} at {f.base_kg:g} kg, "
                     f"about {worth.money(f.per_kg) if f.per_kg >= 1 else f'C${f.per_kg:.2f}'} per kg")
    else:
        lines.append(f"I don't know a fish called {plain(name, 60)}.")
        if len(hits) == 0 and len(base) > 2:
            close = worth.search(base[:4])
            if close:
                lines.append("Did you mean: " + ", ".join(plain(c.name, 40) for c in close[:4]) + "?")
    if caught:
        lines.append(f"You've caught it {int(caught)} time{'s' if caught != 1 else ''}"
                     + (f" (lost {int(lost)})" if lost else "")
                     + (f", heaviest {heaviest:g} kg" if heaviest else "")
                     + (f", last on {time.strftime('%b %d %H:%M', time.localtime(last))}" if last else "") + ".")
        if f and heaviest:
            lines.append(f"Your heaviest one sold for about {worth.money(worth.value(f, heaviest))} (no mutation).")
    elif f:
        lines.append("The macro hasn't caught one yet.")
    if f and len(hits) > 1:
        lines.append("-# Also matching: " + ", ".join(plain(h.name, 40) for h in hits[1:4]))
    return "\n".join(lines)


def price(src: Source, fish: str, kg: float | None = None, mutations: str = "") -> str:
    hits = worth.search(fish)
    if not hits:
        return f"I don't know a fish called {plain(fish, 60)}."
    f = hits[0]
    muts, unknown = [], []
    for word in (mutations or "").replace(",", " ").split():
        muts.append(word)
    parsed = worth.parse_mutations(muts) if muts else []
    if parsed is None:
        parsed = [m for m in muts if worth.mutation(m)]
        unknown = [m for m in muts if not worth.mutation(m)]
    weight = kg if kg else f.base_kg
    v = worth.value(f, weight, parsed)
    label = " ".join(parsed + [f.name])
    out = f"**{plain(label, 100)}** at {weight:g} kg sells for **{worth.money(v)}**"
    if parsed:
        mult = 1.0
        for m in parsed:
            mult *= worth.mutation(m)[2]
        out += f" (×{mult:g} from mutations)"
    if unknown:
        out += f"\n-# Skipped unknown mutation{'s' if len(unknown) > 1 else ''}: " + ", ".join(plain(u, 30) for u in unknown)
    return out + "\n-# Merchant price before event or weather boosts."


def sessions(src: Source, count: int = 5) -> str:
    count = max(1, min(int(count or 5), 10))
    rows = src.rows("SELECT started_at, active_s, rod, caught, failed, stop_reason FROM sessions WHERE 1=1"
                    + src.demo_sql() + " ORDER BY started_at DESC LIMIT ?", (count,))
    if not rows:
        return "No finished sessions yet."
    lines = ["**Recent sessions:**"]
    for started, active, rod, caught, failed, reason in rows:
        rate = caught / (active / 3600) if active > 10 else 0
        lines.append(f"- {time.strftime('%b %d %H:%M', time.localtime(started))}: {caught} caught, {failed} lost "
                     f"in {duration(active)} ({rate:.0f}/h)" + (f" with {plain(rod, 40)}" if rod else "")
                     + (f", stopped: {plain(reason, 60)}" if reason else ""))
    return "\n".join(lines)


def rods(src: Source) -> str:
    rows = src.rows("SELECT rod, SUM(ok), COUNT(*) FROM catches WHERE reason != 'shake timeout'" + src.demo_sql()
                    + " GROUP BY rod ORDER BY SUM(ok) DESC LIMIT 8")
    if not rows:
        return "No reels recorded yet."
    lines = ["**Rods:**"]
    for rod, ok, n in rows:
        lines.append(f"- {plain(rod or '(no rod set)', 50)}: {int(ok or 0)} caught of {n} reels "
                     f"({(ok or 0) / n:.0%})")
    live = src.live()
    if live.rod:
        lines.append(f"Using now: {plain(live.rod, 60)}")
    return "\n".join(lines)


def lost(src: Source) -> str:
    s = src.live().stats
    if s is None or not s.failed:
        return "Nothing got away this session."
    reasons: dict[str, int] = {}
    for r in s.records:
        if not r.ok:
            reasons[r.reason or "escaped"] = reasons.get(r.reason or "escaped", 0) + 1
    lines = [f"**{s.failed} got away this session:**"]
    for why, n in sorted(reasons.items(), key=lambda t: -t[1]):
        lines.append(f"- {plain(why, 60)}: {n}")
    return "\n".join(lines)


HELP = ("**I can answer:**\n"
        "/stats how this session is going · /worth what this run is worth · /today today's catches\n"
        "/best your most valuable fish · /fish <name> one fish · /price <fish> [kg] [mutations] a sell price\n"
        "/sessions recent sessions · /rods catch rate by rod · /lost why fish got away\n"
        "/ask <question> in plain words, like \"how much have I made today?\" or \"what's a Shiny Megalodon "
        "at 50000 kg worth?\"")


# ------------------------------------------------------------------ plain questions
_KG = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(?:kg|kilos?)\b", re.IGNORECASE)


def ask(src: Source, question: str) -> str:
    q = " ".join(str(question).split())[:200]
    low = q.lower()
    if not low:
        return HELP
    if re.search(r"\b(help|what can you|commands?)\b", low):
        return HELP
    fish = _fish_in(q)
    if fish and re.search(r"\b(worth|price|sell|value|cost|how much)\b", low):
        m = _KG.search(q)
        kg = float(m.group(1).replace(",", "")) if m else None
        before = q[:q.lower().find(fish.name.lower())] if fish.name.lower() in low else ""
        muts = [w for w in before.replace(",", " ").split() if worth.mutation(w)]
        return price(src, fish.name, kg, " ".join(muts))
    if fish:
        return fish_info(src, fish.name)
    if "today" in low:
        return today(src)
    if re.search(r"\b(best|most valuable|biggest|heaviest|record)\b", low):
        return best(src)
    if re.search(r"\b(lost|escap\w*|got away|fail\w*|miss\w*)\b", low):
        return lost(src)
    if re.search(r"\b(rods?)\b", low):
        return rods(src)
    if re.search(r"\b(sessions?|history|yesterday|last time|recent)\b", low):
        return sessions(src)
    if re.search(r"\b(worth|value|money|made|earn\w*|coins?|c\$|profit|cash)\b", low):
        return worth_now(src)
    if re.search(r"\b(stats?|how many|caught|catch\w*|rate|per hour|streak|going|status|running)\b", low):
        return stats(src)
    return "I'm not sure what you mean. " + HELP


# Fish named like everyday words: only counted when written with a capital letter ("a Rock" yes, "rock" no).
_COMMON = {"him", "log", "sun", "moon", "star", "string", "present", "ice", "rock", "cloud", "boot", "boots",
           "bone", "skull", "part", "nico", "dave", "frank", "ken", "moxie", "vanity", "hefty", "cookie", "taco",
           "mango", "banana", "fern", "seaweed", "coffin", "ghost", "obsidian", "basalt", "slag", "pearl", "bee",
           "butterfly", "dove", "fridge", "anchor", "lemonade", "candy cane", "snowball", "snowflake", "stone"}


def _fish_in(text: str):
    """The longest known fish name in the text (whole words), or None."""
    words = re.findall(r"[\w'\-.]+", text)
    best_hit = None
    for i in range(len(words)):
        for j in range(min(len(words), i + 5), i, -1):
            said = " ".join(words[i:j])
            f = worth.find_fish(said)
            if f and said.islower() and f.name.lower() in _COMMON:
                continue
            if f and (best_hit is None or len(f.name) > len(best_hit.name)):
                best_hit = f
                break
    return best_hit


# ------------------------------------------------------------------ dispatch
def answer(src: Source, name: str, options: dict) -> str:
    o = options or {}
    if name == "stats":
        return stats(src)
    if name == "worth":
        return worth_now(src)
    if name == "today":
        return today(src)
    if name == "best":
        return best(src)
    if name == "fish":
        return fish_info(src, o.get("name", ""))
    if name == "price":
        return price(src, o.get("fish", ""), o.get("kg"), o.get("mutations", ""))
    if name == "sessions":
        return sessions(src, o.get("count", 5))
    if name == "rods":
        return rods(src)
    if name == "lost":
        return lost(src)
    if name == "ask":
        return ask(src, o.get("question", ""))
    return HELP

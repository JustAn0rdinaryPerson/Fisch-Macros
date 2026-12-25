"""Rebuilds fisch_macro/data/rods.json, enchants.json, fish.json and mutations.json from the
pipe-separated tables in tools/wiki-data/.

Usage:
    python tools/import_wiki_data.py          (everything)
    python tools/import_wiki_data.py fish     (only fish.json and mutations.json, for fish prices)
    python tools/import_wiki_data.py chances  (only catch_chances.json, for the Catch chance calculator)
    python tools/import_wiki_data.py accessories  (only accessories.json, for Gear guide > Accessories)
    python tools/import_wiki_data.py progress  (only progress.json, for the Progress section)
    python tools/import_wiki_data.py passives  (only rod_passives.json: what each rod's passive does, in numbers)
    python tools/import_wiki_data.py rod-guide  (only rod_guide.json: how to get each rod, for Progress > Rods)

tools/wiki-data/wiki_fish.psv and wiki_locations.txt hold the wiki's current fish, catch chances, preferences,
pictures and spots (read from the wiki's Bucket:Fish and Bucket:Fish_availability). The older
tools/chance_*.psv tables (from MediaWiki:FischTools-Data.json) still supply what the buckets don't say.

tools/wiki-data/baits.psv (Bucket:Baits) and admin_events.psv (Bucket:Fish_availability) hold the wiki's current bait
luck and admin event fish; they replace the calculator's old numbers, as do the rods' luck and max kg in rods.psv.

tools/wiki-data/rods.psv columns:
    name | lure | luck | control | resilience | max_kg | progress_speed | slashes | big_shake_button | removed
tools/wiki-data/enchants.psv columns:
    name | category | lure | luck | control | resilience | progress_speed | affects_reel | effect
tools/wiki-data/fish.psv columns (the wiki's fish data: FishInfobox base_weight and base_value):
    name | rarity | base weight kg | value in C$ at the base weight
tools/wiki-data/accessories.psv columns (Accessories page; first line is the source):
    name | type | rarity | available now (1/0) | event | how to get | effect (parts split by "; ")
tools/wiki-data/bestiary.txt, rod_journal.txt and mastery.json (Progress section) come from the wiki's
Bucket:Fish (bestiary), Bucket:Rods (journal, entryxp) and the {{Rod Mastery}} template on each rod page, read
through the wiki's API in a browser. bestiary.txt: first line = rarity names; then one line per bestiary group:
    group | how many of its fish belong to an event | name~rarity index[u=unobtainable r=removed n=not a fish], ...
rod_journal.txt: journal page | name[~m = has a mastery]~XP for unlocking it, ...
tools/wiki-data/mutations.psv columns (Mutations page):
    name | kind (m = mutation, a = attribute) | value multiplier | priority (only if not 0)
tools/wiki-data/rod_passives.psv: see the notes at its top

Both tables were collected from the official Fisch Wiki (https://fischipedia.org): rod stats from each
rod page's infobox, enchant effects from the Enchanting page. "inf" means infinite. To update after a
game patch, edit the .psv (or the JSON directly) and run this script.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS / "wiki-data"
DATA = TOOLS.parent / "fisch_macro" / "data"
sys.path.insert(0, str(TOOLS.parent))       # for fisch_macro.core.passives, which reads the passive effects
WIKI = "https://fischipedia.org/wiki/"
SECONDARY = {"cosmic"}
# Sovereign enchants take both the primary and the secondary slot (the rod becomes Keeperbound). Next to
# one, the Statue of Sovereignty's three affix pillars can each add one affix (Enchanting page, Affixes).
AFFIX_PILLARS = {
    "Twisted": "twisted", "Crested (affix)": "twisted",
    "Sanctified": "quest", "Sifting": "quest", "Unshakeable": "quest",
}
# The Enchanting page's "Type" column for limited and quest enchants that are not primary-only. "Primary &
# Secondary" there means the enchant takes up both slots (see the Eldritch Relic page), not that it fits either.
SLOT_OVERRIDES = {
    "Peppermint": "secondary", "Ribboned": "secondary", "Vile": "secondary", "Beached": "secondary",
    "Eerie": "secondary", "Dune": "secondary", "Calor Vitae": "secondary", "Invincible": "secondary", "Crested": "secondary",
    "Northstar": "both", "Eldritch": "both",
}


def num(text: str):
    text = text.strip()
    if text.lower() in ("inf", "-inf"):
        return text.lower()
    value = float(text)
    return int(value) if value.is_integer() and abs(value) < 1e15 else value


def link(name: str) -> str:
    return WIKI + name.replace(" ", "_")


def rods() -> list[dict]:
    out = []
    for line in (ROOT / "rods.psv").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        name, lure, luck, control, res, max_kg, prog, slashes, shake, removed = line.split("|")
        if removed == "1":
            continue
        out.append({
            "name": name, "lure_speed": num(lure), "luck": num(luck), "control": num(control),
            "resilience": num(res), "progress_speed": num(prog),
            "max_kg": None if max_kg == "inf" else num(max_kg),
            "slashes": slashes == "1", "big_shake_button": shake == "1", "wiki": link(name),
        })
    return out


def enchants() -> list[dict]:
    out = []
    for line in (ROOT / "enchants.psv").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        name, cat, lure, luck, control, res, prog, reel, effect = line.split("|")
        if cat == "sovereign":
            slot = "sovereign"
        elif cat == "affix":
            slot = "affix"
        else:
            slot = SLOT_OVERRIDES.get(name, "secondary" if cat in SECONDARY else "primary")
        out.append({
            "name": name, "category": cat, "slot": slot,
            "pillar": AFFIX_PILLARS.get(name, "limited") if slot == "affix" else "",
            "lure_speed": num(lure), "luck": num(luck), "control": num(control), "resilience": num(res),
            "progress_speed": num(prog), "affects_reel": reel == "1", "effect": effect,
        })
        event = next((ev for ev, names in ENCHANT_EVENTS.items() if name in names), "")
        if event:
            out[-1]["event"] = event
    return out


def _rows(name: str) -> list[list[str]]:
    lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
    return [[c.strip() for c in ln.split("|")] for ln in lines if ln.strip() and not ln.startswith("#")]


def fish() -> list[dict]:
    xp = {name.lower(): num(v) for name, v in _rows("fish_xp.psv")}
    out, seen = [], set()
    for name, rarity, kg, value in _rows("fish.psv"):
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        f = {"name": name, "rarity": rarity, "base_kg": num(kg), "base_value": num(value)}
        if name.lower() in xp:
            f["xp"] = xp[name.lower()]
        out.append(f)
    return out


def mutations() -> list[dict]:
    out = []
    for n, k, m, *rest in _rows("mutations.psv"):
        row = {"name": n, "kind": "attribute" if k == "a" else "mutation", "multiplier": num(m)}
        if rest:
            row["priority"] = num(rest[0])
        out.append(row)
    return out


# The event some limited enchants belong to, for rods that make an event's enchants stronger (Enchanting page).
ENCHANT_EVENTS = {
    "Fischmas": ("Holiday", "Northstar", "Ribboned", "Santa", "Gingerbread", "Merry", "Peppermint", "Festive",
                 "Santa (affix)"),
}


def rod_passives() -> dict[str, list[dict]]:
    """tools/wiki-data/rod_passives.psv -> {rod: [{state, share, effects, note}, ...]}. Checked as it is read, so a
    typo there stops the import instead of quietly dropping an effect."""
    from fisch_macro.core.passives import parse_effects
    out: dict[str, list[dict]] = {}
    for name, state, share, effects, note in _rows("rod_passives.psv"):
        parts = [e.strip() for e in effects.split(";") if e.strip()]
        parse_effects(tuple(parts))
        row: dict = {"state": state, "share": float(share) if share else 1.0, "effects": parts}
        if note:
            row["note"] = note
        out.setdefault(name, []).append(row)
    unknown = set(out) - {r["name"] for r in rods()}
    if unknown:
        raise SystemExit(f"rod_passives.psv names rods that aren't in rods.psv: {sorted(unknown)}")
    return out


def write_passives(today: str) -> None:
    p = rod_passives()
    (DATA / "rod_passives.json").write_text(json.dumps({
        "_source": "Official Fisch Wiki (fischipedia.org), each rod page's Ability box. CC BY-SA.",
        "_retrieved": today,
        "_notes": "Rod passives as numbers, from tools/wiki-data/rod_passives.psv (its header explains every effect). "
                  "state: empty = always on. share: how much of the time it is on. See fisch_macro/core/passives.py.",
        "rods": p,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(p)} rods with passives")


def write_fish(today: str) -> None:
    f, m = fish(), mutations()
    (DATA / "fish.json").write_text(json.dumps({
        "_source": "Official Fisch Wiki (fischipedia.org), each fish page's infobox (base_weight, base_value). "
                   "CC BY-SA.",
        "_retrieved": today,
        "_notes": "base_value is the sell value in C$ of an unmutated fish at base_kg. Value scales linearly "
                  "with weight: price per kg = base_value / base_kg. See fisch_macro/core/worth.py. xp is "
                  "the XP for catching it (wiki Fish data).",
        "fish": f,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (DATA / "mutations.json").write_text(json.dumps({
        "_source": "Official Fisch Wiki (fischipedia.org), Mutations page. CC BY-SA.",
        "_retrieved": today,
        "_notes": "A fish has at most one mutation; attributes (Shiny, Sparkling, Alpha...) stack on top. The "
                  "sell value is multiplied by each.",
        "mutations": m,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(f)} fish, {len(m)} mutations and attributes")


def _extras(cells: list[str]) -> dict:
    out = {}
    for cell in cells:
        key, _, value = cell.partition("=")
        out[key] = value
    return out


def _names(text: str) -> list[str]:
    return [n for n in (x.strip() for x in text.split(",")) if n and n.upper() != "NONE!"]


def chance_fish() -> dict[str, dict]:
    """tools/wiki-data/chance_fish.psv -> {name: fish}. Only the fields the catch chance maths needs."""
    out = {}
    for row in _rows("chance_fish.psv"):
        name, rarity, base, min_kg, *rest = row
        ex = _extras(rest)
        f = {"rarity": rarity, "base_chance": num(base), "min_kg": num(min_kg)}
        for key, field in (("W", "weather"), ("S", "seasons"), ("B", "bait")):
            if ex.get(key):
                f[field] = _names(ex[key])
        if ex.get("T"):
            f["time"] = ex["T"]
        for key, field in (("H", "divisor"), ("G", "global_chance")):
            if ex.get(key):
                f[field] = num(ex[key])
        if ex.get("C"):
            f["crate"] = True
        if ex.get("K"):
            f["turkey"] = True
        out[name] = f
    return out


def chance_pools(fish_names: set[str]) -> list[dict]:
    """tools/wiki-data/chance_pools.psv -> pools. Abundance spots that name a mutation instead of a fish are left out."""
    out = []
    for row in _rows("chance_pools.psv"):
        name, display, fish_list, *flags = row
        pool = {"name": name, "display": display or name, "fish": [f for f in fish_list.split(";") if f]}
        for flag in flags:
            key, _, value = flag.partition("=")
            if key == "L":
                pool["limited"] = True
            elif key == "N":
                pool["no_wormhole"] = True
            elif key == "P":
                pool["lucky_pools"] = True
            elif key == "F":
                pool["force_abundance"] = True
            elif key == "H":
                pool["hunt_fish"] = [f for f in value.split(";") if f]
            elif key == "A":
                spots = {}
                for spot in value.split(";"):
                    fish, _, rest = spot.partition(":")
                    chance, _, kind = rest.partition(":")
                    if fish in fish_names and kind == "l" and fish not in spots:
                        spots[fish] = num(chance) if chance else None
                if spots:
                    pool["abundance"] = spots
        out.append(pool)
    return out


# Old spot names in chance_pools.psv -> the wiki's current names, so their flags (hunt fish, abundance...) carry over.
RENAMED_POOLS = {
    "Atlantis/Ancient Kraken Hunt": "Kraken Lair/Ancient Kraken Hunt", "Atlantis/Kraken Hunt": "Kraken Lair/Kraken Hunt",
    "Atlantis/Kraken Pool": "Kraken Lair", "Atlantis/Ethereal Abyss": "Ethereal Abyss",
    "Atlantis/Poseidon Temple": "Poseidon Temple", "Atlantis/Sunken Depths": "Sunken Depths",
    "Atlantis/Zeus's Rod Room": "Zeus's Sanctuary", "Narwhal Hunt/Beluga/First Sea": "Narwhal Migration/Beluga Hunt",
    "Narwhal Hunt/Magician Narwhal/First Sea": "Narwhal Migration/Magician Narwhal Hunt",
    "Narwhal Hunt/Narwhal/First Sea": "Narwhal Migration/Narwhal Hunt",
    "Whale Migration/Moby": "Blue Whale Migration/Moby", "Whale Migration/Normal": "Blue Whale Migration/Normal",
    "Fischfest": "Fischfest 1", "New Years": "New Years Countdown",
    "Lushgrove/Carrot Garden": "Mushgrove Swamp/Carrot Garden",
    "Ocean/Hidden Scallop Abundance": "Ocean/Scallop Abundance",
}
# Spots that only exist while a limited-time event runs (shown only while the event is on).
EVENT_SPOTS = ("Anniversary Pool", "Easter Cove", "Fischfest 1", "Fischfest 2", "FischFright 2026", "Fischmas 3",
               "Lovestorm Turtle Pool", "Supercharged Lovestorm Turtle Pool", "Sacred Lovestorm Turtle Pool",
               "New Years Countdown", "Patriotic Seas", "Shamrock Seas", "Sweetheart Shores", "Streamer Hideout", "Atlantean Storm")


def _list(text: str) -> list[str]:
    return [x for x in (v.strip() for v in text.split(",")) if x and x.upper() not in ("NONE", "NONE!")]


def _set_chance(text: str) -> float | None:
    """'1 in 2,000' -> 0.0005, '3%' -> 0.03."""
    text = text.replace(",", "").strip()
    m = re.fullmatch(r"1 in ([0-9.]+)", text)
    if m:
        return 1 / float(m.group(1))
    m = re.fullmatch(r"([0-9.]+)%", text)
    return float(m.group(1)) / 100 if m else None


def wiki_fish() -> tuple[dict[str, dict], dict[str, list[str]]]:
    """tools/wiki-data/wiki_fish.psv -> ({name: fish}, {spot: [fish, ...]}), the wiki's current data."""
    spots = (ROOT / "wiki_locations.txt").read_text(encoding="utf-8").splitlines()
    fish: dict[str, dict] = {}
    where: dict[str, list[str]] = {}
    for row in _rows("wiki_fish.psv"):
        (name, rarity, base, divisor, set_chance, _roamer, weather, time_, season, bait, image, unob, event,
         nonfish, _group, locs) = row
        f = {"rarity": rarity, "base_chance": num(base) if base else 0}
        if divisor:
            try:
                f["divisor"] = num(divisor)
            except ValueError:
                pass
        times = _list(time_)
        for key, value in (("weather", _list(weather)), ("seasons", _list(season)), ("bait", _list(bait))):
            if value:
                f[key] = value
        if len(times) == 1 and times[0] in ("Day", "Night"):
            f["time"] = times[0]
        f["image"] = image or f"{name}.png"
        if event:
            f["event"] = event
        if nonfish:
            f["item"] = True
        if unob:
            f["unobtainable"] = True
        fixed = _set_chance(set_chance) if set_chance else None
        names = [spots[int(i)] for i in locs.split(",") if i]
        if fixed and names:
            f["pool_chance"] = fixed
        fish[name] = f
        if unob:
            continue
        for spot in names:
            where.setdefault(spot, []).append(name)
    return fish, where


def _hunt_fish(spot: str, names: list[str]) -> list[str]:
    last = spot.split("/")[-1]
    for guess in (last.removesuffix(" Hunt"), last, spot.split("/")[0].removesuffix(" Migration").removesuffix(" Hunt")):
        if guess in names:
            return [guess]
    return []


def merged_chances() -> tuple[dict[str, dict], list[dict]]:
    """The wiki's current fish and spots, keeping what the old calculator data knew and the wiki's buckets don't
    say (crates, turkey rule, global chances, rod weight limits, each spot's hunt, abundance and Lucky Pool flags)."""
    old_fish = chance_fish()
    old_pools = {RENAMED_POOLS.get(p["name"], p["name"]): p for p in chance_pools(set(old_fish))}
    new_fish, where = wiki_fish()
    fish: dict[str, dict] = {}
    for name, f in new_fish.items():
        old = old_fish.get(name, {})
        keep = {k: old[k] for k in ("min_kg", "global_chance", "crate", "turkey") if k in old}
        if "divisor" not in f and "divisor" in old:
            keep["divisor"] = old["divisor"]
        fish[name] = {**f, **keep}
    for name, f in old_fish.items():            # fixed-chance catches only the old data has (emoji fish...)
        fish.setdefault(name, f)
    pools = []
    for spot in sorted(where, key=str.casefold):
        limited = spot.split("/")[0] in EVENT_SPOTS
        was = set(old_pools[spot]["fish"]) if spot in old_pools else set()
        # Event catches (Fischgiving turkeys, holiday fish...) only stay in a spot that only exists for an event,
        # or where the calculator already had them; everyday spots stay everyday.
        names = list(dict.fromkeys(n for n in where[spot] if limited or not fish[n].get("event") or n in was))
        if not names:
            continue
        old = old_pools.get(spot)
        p = {"name": spot, "display": spot.replace("/", " — "), "fish": names}
        if old:
            for key in ("limited", "no_wormhole", "lucky_pools", "force_abundance", "hunt_fish"):
                if key in old:
                    p[key] = old[key]
            spots = {n: c for n, c in old.get("abundance", {}).items() if n in names}
            if spots:
                p["abundance"] = spots
        else:
            if limited:
                p["limited"] = True
            hunt = _hunt_fish(spot, names) if spot.endswith(" Hunt") or "Migration" in spot else []
            if hunt:
                p["hunt_fish"] = hunt
            if hunt or "Hunt" in spot or "Migration" in spot:
                p["no_wormhole"] = True
            target = spot.split("/")[-1].removesuffix(" Abundance")
            if spot.endswith(" Abundance") and target in names:
                p["abundance"] = {target: None}
                p["force_abundance"] = True
        pools.append(p)
    return fish, pools


# What some rods do to which fish bites (each rod page's Ability box): fb = a fixed share of catches for a fish where it
# lives, any = the same anywhere, x = a fish or a rarity bites that many times as often, bait = bait effect multiplier,
# any_time = no penalty for the wrong time of day.
ROD_CATCHES = {
    "Firework Rod": {"fb": {"Eternal Frostwhale": 0.002}},
    "Crew Rod": {"x": {"Secret": 2}},
    "Cookie Caster": {"x": {"Sugar Cookie": 2, "Molasses Cookie": 2}},
    "Dave Rod": {"any": {"Rock": 1.0}},
    "Leprechaun Line": {"bait": 0.1},
    "Fangsplitter": {"any_time": True},
}


def current_extras() -> dict:
    """The old calculator's enchants and events, with the wiki's current rod luck, max kg and passives, bait luck and
    admin events in place of its frozen ones."""
    extra = json.loads((ROOT / "chance_extra.json").read_text(encoding="utf-8"))
    from fisch_macro.core.passives import chance_stats
    passives = rod_passives()
    for rod in rods():
        new = {"l": rod["luck"], "w": rod["max_kg"]}
        stats = chance_stats(passives.get(rod["name"], []), rod["luck"])
        if stats:
            new["p"] = stats
        extra["rods"][rod["name"]] = {**new, **ROD_CATCHES.get(rod["name"], {})}
    # Luck and weight limits of enchants the old calculator never had (Immortal Might, Paradise...).
    for e in enchants():
        if e["name"] in extra["ench"] or e["slot"] == "affix":
            continue
        entry = {"luck": e["luck"]} if e["luck"] else {}
        if "infinite max kg" in e["effect"].lower():
            entry["strength"] = 9007199254740991
        if entry:
            extra["ench"][e["name"]] = entry
    extra["bait"] = {name: [num(universal), num(preferred)] for name, universal, preferred in _rows("baits.psv")}
    extra["admin"] = {}
    for event, items in _rows("admin_events.psv"):
        extra["admin"][event] = {n: num(w) for n, _, w in (i.rpartition(":") for i in items.split(";"))}
    return extra


def write_chances(today: str) -> None:
    fish, pools = merged_chances()
    extra = current_extras()
    (DATA / "catch_chances.json").write_text(json.dumps({
        "_source": "Official Fisch Wiki (fischipedia.org): fish, catch chances, preferences and spots from the wiki's "
                   "Bucket:Fish and Bucket:Fish_availability data, bait from Bucket:Baits, rod luck and passives from each rod page; "
                   "luck rules and enchants from MediaWiki:FischTools-Data.json and MediaWiki:FischTools.js. CC BY-SA.",
        "_retrieved": today,
        "_notes": "See fisch_macro/core/chance.py for how these turn into catch chances. fish: image = the picture's "
                  "file name on the wiki, pool_chance = a fixed chance per catch at its spots. "
                  "rods: l = luck, w = max kg (null = infinite), p = passive stat sets with conditions, fb = fixed "
                  "fish boosts, any/x/bait/any_time = other catch passives (ROD_CATCHES in the importer). bait: [universal luck, preferred luck]. fixed: pools with a fixed chance per catch. "
                  "admin: admin event fish weights (their total, in %, is the event's share of catches). lim: "
                  "limited events that add fish to pools.",
        "fish": fish,
        "pools": pools,
        **extra,
    }, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{len(fish)} fish and {len(pools)} pools for the catch chance calculator")


def accessories() -> list[dict]:
    out = []
    for cells in _rows("accessories.psv"):
        name, kind, rarity, available, event, obtain, effect = cells
        out.append({"name": name, "type": kind, "rarity": rarity, "available": available == "1",
                    "event": event, "obtain": obtain, "effect": [p.strip() for p in effect.split(";") if p.strip()],
                    "wiki": link(name)})
    return out


def write_accessories(today: str) -> None:
    items = accessories()
    (DATA / "accessories.json").write_text(json.dumps({
        "_source": "Official Fisch Wiki (fischipedia.org), Accessories page and each accessory's page. CC BY-SA.",
        "_retrieved": today,
        "_notes": "available: the wiki marks it as obtainable now (event items are not, unless their event is on). "
                  "effect: the wiki's effect text, one part per line.",
        "accessories": items,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(items)} accessories")


# Progress section (Bestiary, Rod Journal, Rod Mastery).
# Bestiary groups the wiki files under a bigger in-game page (the wiki redirects them to that page).
BESTIARY_PARENT = {
    "Ethereal Abyss": "Atlantis", "Kraken Lair": "Atlantis", "Poseidon Temple": "Atlantis",
    "Sunken Depths": "Atlantis", "Zeus's Sanctuary": "Atlantis",
    "Lower Deep": "The Deep", "Outer Deep": "The Deep", "Gloomy Crevice": "The Deep",
}
# Not bestiary pages in the game: admin-only items and the old Second Sea fish.
BESTIARY_SKIP = {"Admin-Exclusive", "Second Sea", "(none)"}
# The Bestiary page: Secret, Apex, Divine Secret and Limited fish don't count toward completion. Extinct fish can't
# be caught any more and Special ones are admin-only, so they don't count either.
NOT_COUNTED = {"Secret", "Apex", "Divine Secret", "Limited", "Limited+", "Extinct", "Special"}
# Bestiary page rewards (Bestiary page, "Bestiary Rewards" table).
BESTIARY_REWARDS_FILE = "bestiary_rewards.txt"


def _clean_wiki_text(text: str) -> str:
    return (text.replace("&rarr;", "→").replace("&times;", "×").replace("&nbsp;", " ")
            .replace("Enchancement", "Enhancement").strip())


def progress() -> dict:
    lines = (ROOT / "bestiary.txt").read_text(encoding="utf-8").splitlines()
    rarities = lines[0].split(",")
    rewards = {}
    rf = ROOT / BESTIARY_REWARDS_FILE
    if rf.exists():
        for row in rf.read_text(encoding="utf-8").splitlines():
            if "|" in row and not row.startswith("#"):
                name, reward = row.split("|", 1)
                rewards[name.strip()] = reward.strip()
    pages: dict[str, dict] = {}
    for line in lines[1:]:
        if not line.strip():
            continue
        group, _events, items = line.split("|", 2)
        if group in BESTIARY_SKIP:
            continue
        page = BESTIARY_PARENT.get(group, group)
        entry = pages.setdefault(page, {"name": page, "fish": []})
        for item in items.split(","):
            name, _, code = item.rpartition("~")
            flags = code.lstrip("0123456789")
            rarity = rarities[int(code[:len(code) - len(flags)])]
            if "r" in flags:
                continue
            # Past event fish stay listed (you may have caught them), but nothing unobtainable counts toward 100%.
            counts = rarity not in NOT_COUNTED and "u" not in flags
            entry["fish"].append({"name": name, "rarity": rarity, "counts": counts})
    out_pages = []
    for page in pages.values():
        counted = sum(f["counts"] for f in page["fish"])
        page["limited"] = counted == 0          # only event fish: it sits under the Limited Fish tab
        page["reward"] = rewards.get(page["name"], "")
        out_pages.append(page)
    out_pages.sort(key=lambda p: (p["limited"], p["name"].casefold()))

    journal = []
    for line in (ROOT / "rod_journal.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        page, items = line.split("|", 1)
        if page == "Removed":
            continue
        rods_here = []
        for item in items.split(","):
            parts = item.split("~")
            rods_here.append({"name": parts[0], "xp": int(parts[-1]), "mastery": "m" in parts[1:-1]})
        journal.append({"name": page, "limited": page == "Limited", "rods": sorted(rods_here, key=lambda r: r["name"].casefold())})
    journal.sort(key=lambda p: (p["limited"], p["name"].casefold()))

    mastery = []
    for rod in json.loads((ROOT / "mastery.json").read_text(encoding="utf-8")):
        mastery.append({
            "rod": rod["rod"], "level": int(rod["level"]) if str(rod["level"]).isdigit() else 0,
            "grand": _clean_wiki_text(rod["grand"]),
            "quests": [{"name": _clean_wiki_text(n), "task": _clean_wiki_text(t), "reward": _clean_wiki_text(r)}
                       for n, t, r in rod["quests"]],
        })
    mastery.sort(key=lambda r: r["rod"].casefold())
    return {"bestiary": out_pages, "journal": journal, "mastery": mastery, "not_counted": sorted(NOT_COUNTED)}


def write_progress(today: str) -> None:
    data = progress()
    (DATA / "progress.json").write_text(json.dumps({
        "_source": "Official Fisch Wiki (fischipedia.org): Bucket:Fish (bestiary), Bucket:Rods (journal), the Rod "
                   "Mastery template on each rod page and the Bestiary page. CC BY-SA.",
        "_retrieved": today,
        "_notes": "bestiary: in-game Bestiary pages; counts = the fish counts toward completion. limited: the page "
                  "only has event fish (Limited Fish tab). journal: Rod Journal pages; limited rods don't count "
                  "toward 100%. mastery: each rod's Rod Mastery quests (task and reward as the wiki words them).",
        **data,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    fish = sum(len(p["fish"]) for p in data["bestiary"])
    print(f"{len(data['bestiary'])} bestiary pages ({fish} fish), {len(data['journal'])} journal pages, "
          f"{len(data['mastery'])} mastery rods")


def rod_guide() -> dict[str, dict]:
    """How to get each Rod Journal rod (tools/wiki-data/rod_obtain.psv, from Bucket:Rods source/price/level/quest/hint)."""
    out = {}
    lines = (ROOT / "rod_obtain.psv").read_text(encoding="utf-8").splitlines()
    head = lines[0].split("|")
    for row in lines[1:]:
        if not row.strip():
            continue
        cells = dict(zip(head, row.split("|")))
        name = cells.pop("name")
        price = cells.get("price", "").replace(",", "")
        entry = {
            "source": cells.get("source", ""),
            "price": int(price) if price.isdigit() else (price or None),
            "currency": cells.get("price_type", "") or "C$",
            "level": int(cells["level"]) if cells.get("level", "").isdigit() else None,
            "npc": cells.get("quest", ""),
            "hint": "" if cells.get("hint", "").strip() in ("", "???") else cells["hint"].strip().strip('"'),
            "image": cells.get("image") or f"{name}.png",
        }
        if entry["price"] is None:
            entry.pop("currency")
        out[name] = {k: v for k, v in entry.items() if v not in ("", None)}
    return out


def write_rod_guide(today: str) -> None:
    g = rod_guide()
    (DATA / "rod_guide.json").write_text(json.dumps({
        "_source": "Official Fisch Wiki (fischipedia.org), Bucket:Rods (source, price, price_type, level, quest, "
                   "hint, image) for every Rod Journal rod. CC BY-SA.",
        "_retrieved": today,
        "_notes": "source: how it's obtained (Purchasing, Crafting, a % Bestiary needed, ...); price in currency "
                  "(C$ unless said); level: level needed; npc: the character whose quest gives it; hint: the wiki's "
                  "short tip; image: its picture on the wiki's image server.",
        "rods": g,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(g)} rod guides")


def main() -> None:
    today = date.today().isoformat()
    if sys.argv[1:] == ["accessories"]:
        write_accessories(today)
        return
    if sys.argv[1:] == ["chances"]:
        write_chances(today)
        return
    if sys.argv[1:] == ["progress"]:
        write_progress(today)
        return
    if sys.argv[1:] == ["passives"]:
        write_passives(today)
        return
    if sys.argv[1:] == ["rod-guide"]:
        write_rod_guide(today)
        return
    write_fish(today)
    if sys.argv[1:] == ["fish"]:
        return
    write_chances(today)
    write_accessories(today)
    write_progress(today)
    write_rod_guide(today)
    write_passives(today)
    r, e = rods(), enchants()
    (DATA / "rods.json").write_text(json.dumps({
        "_source": "Official Fisch Wiki (fischipedia.org), each rod page's infobox. CC BY-SA.",
        "_retrieved": today,
        "_notes": "Percent stats except control (fraction of the reel track added to the 30% base bar). "
                  "\"inf\" and \"-inf\" mean infinite; null max_kg means infinite. progress_speed is the rod's flat "
                  "Progress Speed bonus. See docs/rods.md.",
        "rods": r,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (DATA / "enchants.json").write_text(json.dumps({
        "_source": "Official Fisch Wiki (fischipedia.org), Enchanting page. CC BY-SA.",
        "_retrieved": today,
        "_notes": "Only flat, always-on stat bonuses are numbers; chance, weather or streak effects stay in "
                  "the effect text. slot: primary, secondary (cosmic enchants, and limited or quest enchants the "
                  "wiki lists as Secondary), both (takes both slots, "
                  "nothing fits next to it), sovereign (takes both slots, plus affixes) or affix "
                  "(only next to a sovereign enchant, one per pillar: twisted, quest or limited).",
        "enchants": e,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(r)} rods, {len(e)} enchants")


if __name__ == "__main__":
    main()

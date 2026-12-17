"""Rebuilds fisch_macro/data/rods.json, enchants.json, fish.json and mutations.json from the
pipe-separated tables in tools/wiki-data/.

Usage:
    python tools/import_wiki_data.py          (everything)
    python tools/import_wiki_data.py fish     (only fish.json and mutations.json, for fish prices)
    python tools/import_wiki_data.py chances  (only catch_chances.json, for the Catch chance calculator)

tools/wiki-data/rods.psv columns:
    name | lure | luck | control | resilience | max_kg | progress_speed | slashes | big_shake_button | removed
tools/wiki-data/enchants.psv columns:
    name | category | lure | luck | control | resilience | progress_speed | affects_reel | effect
tools/wiki-data/fish.psv columns (the wiki's fish data: FishInfobox base_weight and base_value):
    name | rarity | base weight kg | value in C$ at the base weight
tools/wiki-data/mutations.psv columns (Mutations page):
    name | kind (m = mutation, a = attribute) | value multiplier

Both tables were collected from the official Fisch Wiki (https://fischipedia.org): rod stats from each
rod page's infobox, enchant effects from the Enchanting page. "inf" means infinite. To update after a
game patch, edit the .psv (or the JSON directly) and run this script.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS / "wiki-data"
DATA = TOOLS.parent / "fisch_macro" / "data"
WIKI = "https://fischipedia.org/wiki/"
SECONDARY = {"cosmic"}
# Sovereign enchants take both the primary and the secondary slot (the rod becomes Keeperbound). Next to
# one, the Statue of Sovereignty's three affix pillars can each add one affix (Enchanting page, Affixes).
AFFIX_PILLARS = {
    "Twisted": "twisted", "Crested (affix)": "twisted",
    "Sanctified": "quest", "Sifting": "quest", "Unshakeable": "quest",
}
# The Enchanting page's "Type" column for limited and quest enchants that are not primary-only.
SLOT_OVERRIDES = {
    "Peppermint": "secondary", "Ribboned": "secondary", "Vile": "secondary", "Beached": "secondary",
    "Eerie": "secondary", "Dune": "secondary", "Invincible": "secondary", "Crested": "secondary",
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
    return [{"name": n, "kind": "attribute" if k == "a" else "mutation", "multiplier": num(m)}
            for n, k, m in _rows("mutations.psv")]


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
    """tools/chance_fish.psv -> {name: fish}. Only the fields the catch chance maths needs."""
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
    """tools/chance_pools.psv -> pools. Abundance spots that name a mutation instead of a fish are left out."""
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


def write_chances(today: str) -> None:
    fish = chance_fish()
    pools = chance_pools(set(fish))
    extra = json.loads((ROOT / "chance_extra.json").read_text(encoding="utf-8"))
    (DATA / "catch_chances.json").write_text(json.dumps({
        "_source": "Official Fisch Wiki (fischipedia.org), MediaWiki:FischTools-Data.json and the catch chance "
                   "rules in MediaWiki:FischTools.js (the wiki's Fish Chance Calculator). CC BY-SA.",
        "_retrieved": today,
        "_notes": "See fisch_macro/core/chance.py for how these turn into catch chances. rods: l = luck, w = max "
                  "kg (null = infinite), p = passive stat sets with conditions, fb = fixed fish boosts. bait: "
                  "[universal luck, preferred luck]. fixed: pools with a fixed chance per catch. admin: admin "
                  "event fish weights (their total, in %, is the event's share of catches). lim: limited events "
                  "that add fish to pools.",
        "fish": fish,
        "pools": pools,
        **extra,
    }, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{len(fish)} fish and {len(pools)} pools for the catch chance calculator")


def main() -> None:
    import sys
    today = date.today().isoformat()
    if sys.argv[1:] == ["chances"]:
        write_chances(today)
        return
    write_fish(today)
    if sys.argv[1:] == ["fish"]:
        return
    write_chances(today)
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
                  "wiki lists as Secondary), both (fits either slot), sovereign (takes both slots) or affix "
                  "(only next to a sovereign enchant, one per pillar: twisted, quest or limited).",
        "enchants": e,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(r)} rods, {len(e)} enchants")


if __name__ == "__main__":
    main()

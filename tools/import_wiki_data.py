"""Rebuilds fisch_macro/data/rods.json and enchants.json from the pipe-separated tables in tools/.

Usage:
    python tools/import_wiki_data.py

tools/rods.psv columns:
    name | lure | luck | control | resilience | max_kg | progress_speed | slashes | big_shake_button | removed
tools/enchants.psv columns:
    name | category | lure | luck | control | resilience | progress_speed | affects_reel | effect

Both tables were collected from the official Fisch Wiki (https://fischipedia.org): rod stats from each
rod page's infobox, enchant effects from the Enchanting page. "inf" means infinite. To update after a
game patch, edit the .psv (or the JSON directly) and run this script.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent / "fisch_macro" / "data"
WIKI = "https://fischipedia.org/wiki/"
SECONDARY = {"cosmic", "affix"}
# The Enchanting page's "Type" column for limited and quest enchants that are not primary-only.
SLOT_OVERRIDES = {
    "Peppermint": "secondary", "Ribboned": "secondary", "Vile": "secondary", "Beached": "secondary",
    "Eerie": "secondary", "Dune": "secondary", "Invincible": "secondary", "Crested": "secondary",
    "Northstar": "both", "Eldritch": "both",
}


def num(text: str):
    text = text.strip()
    if text.lower() == "inf":
        return "inf"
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
        out.append({
            "name": name, "category": cat, "slot": SLOT_OVERRIDES.get(name, "secondary" if cat in SECONDARY else "primary"),
            "lure_speed": num(lure), "luck": num(luck), "control": num(control), "resilience": num(res),
            "progress_speed": num(prog), "affects_reel": reel == "1", "effect": effect,
        })
    return out


def main() -> None:
    today = date.today().isoformat()
    r, e = rods(), enchants()
    (DATA / "rods.json").write_text(json.dumps({
        "_source": "Official Fisch Wiki (fischipedia.org), each rod page's infobox. CC BY-SA.",
        "_retrieved": today,
        "_notes": "Percent stats except control (fraction of the reel track added to the 30% base bar). "
                  "\"inf\" means infinite; null max_kg means infinite. progress_speed is the rod's flat "
                  "Progress Speed bonus. See docs/rods.md.",
        "rods": r,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (DATA / "enchants.json").write_text(json.dumps({
        "_source": "Official Fisch Wiki (fischipedia.org), Enchanting page. CC BY-SA.",
        "_retrieved": today,
        "_notes": "Only flat, always-on stat bonuses are numbers; chance, weather or streak effects stay in "
                  "the effect text. slot: primary, secondary (cosmic enchants, affixes, and limited or quest "
                  "enchants the wiki lists as Secondary) or both (fits either slot).",
        "enchants": e,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(r)} rods, {len(e)} enchants")


if __name__ == "__main__":
    main()

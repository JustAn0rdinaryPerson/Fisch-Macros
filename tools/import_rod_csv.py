"""One-off helper: turn rod and enchant tables (CSV) into the JSON data files.

Usage:
    python tools/import_rod_csv.py rods.csv enchants.csv

The JSON files in fisch_macro/data/ are the real source; edit them by hand
when the game adds or changes a rod. This script only exists to speed up a
bulk refresh from the wiki tables.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "fisch_macro" / "data"
STATS = {
    "lure_speed": r"(?<![A-Za-z] )Lure Speed ([+-]\d+(?:\.\d+)?)%",
    "luck": r"(?<![A-Za-z])Luck ([+-]\d+(?:\.\d+)?)%",
    "control": r"Control ([+-]\d+(?:\.\d+)?)",
    "resilience": r"Resilience ([+-]\d+(?:\.\d+)?)%",
    "progress_speed": r"(?<!True )(?<!Forced )Progress Speed ([+-]\d+(?:\.\d+)?)%",
}
SECONDARY = {"cosmic", "sovereign_secondary"}


def num(text: str):
    text = text.strip().lower().replace("kg", "")
    if text in ("inf", ""):
        return None
    value = float(text)
    return int(value) if value.is_integer() else value


def rods(path: Path) -> list[dict]:
    out = []
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            ability = row["ability"].strip()
            progress = 0
            m = re.search(r"\+(\d+)% progress speed", ability, re.I)
            if m and ability.lower().startswith("+"):
                progress = int(m.group(1))
            out.append({
                "name": row["name"].strip(),
                "lure_speed": num(row["lure_speed"]),
                "luck": num(row["luck"]),
                "control": num(row["control"]),
                "resilience": num(row["resilience"]),
                "progress_speed": progress,
                "max_kg": num(row["max_kg"]),
                "ability": "" if ability == "None" else ability,
                "big_shake_button": "bigger shake button" in ability.lower(),
            })
    return out


def enchants(path: Path) -> list[dict]:
    out = []
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh, delimiter="|"):
            effect = row["effect"].strip()
            entry = {"name": row["name"].strip(), "category": row["category"].strip(),
                     "slot": "secondary" if row["category"].strip() in SECONDARY else "primary"}
            for key, pattern in STATS.items():
                m = re.search(pattern, effect)
                entry[key] = num(m.group(1)) if m else 0
            entry["effect"] = effect
            entry["reel_note"] = row["reel_note"].strip()
            out.append(entry)
    return out


def main() -> None:
    today = date.today().isoformat()
    rod_list = rods(Path(sys.argv[1]))
    ench_list = enchants(Path(sys.argv[2]))
    (DATA / "rods.json").write_text(json.dumps({
        "_source": "Fisch Wiki, Fishing Rods page: https://fisch.fandom.com/wiki/Fishing_Rods (CC BY-SA 3.0)",
        "_retrieved": today,
        "_notes": "Stats are percentages except control (fraction of the reel track) and max_kg. null max_kg means infinite. progress_speed is only set when the rod's ability is a flat bonus. Edit by hand when the game changes; see docs/rods.md.",
        "rods": rod_list,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (DATA / "enchants.json").write_text(json.dumps({
        "_source": "Compiled from the Fisch Wiki enchanting pages and the Beebom enchantment list: https://beebom.com/all-fisch-enchantments-explained",
        "_retrieved": today,
        "_notes": "Only flat, always-on stat bonuses are filled in as numbers; chance-based or weather-based effects stay in the effect text. slot is primary (normal enchant relics) or secondary (cosmic and sovereign secondary enchants).",
        "enchants": ench_list,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(rod_list)} rods, {len(ench_list)} enchants")


if __name__ == "__main__":
    main()

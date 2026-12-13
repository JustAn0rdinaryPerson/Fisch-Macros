# Rod and enchant data

The rod picker on the Fishing page reads two plain JSON files:

- [`fisch_macro/data/rods.json`](../fisch_macro/data/rods.json): every rod and its stats.
- [`fisch_macro/data/enchants.json`](../fisch_macro/data/enchants.json): every rod enchant and its stat bonuses.

## Sources

Both come from the official Fisch Wiki, [fischipedia.org](https://fischipedia.org) (CC BY-SA):

- Rods: the infobox on each rod's page, listed under [Fishing Rods](https://fischipedia.org/wiki/Fishing_Rods). Removed and test rods are left out.
- Enchants: the tables on the [Enchanting](https://fischipedia.org/wiki/Enchanting) page (regular, exalted, cosmic, twisted, quest, sovereign, affixes, limited). Spear and harpoon enchants are left out.

The raw tables are in `tools/rods.psv` and `tools/enchants.psv`; `python tools/import_wiki_data.py` rebuilds the JSON from them. The retrieval date is stored in each JSON file under `_retrieved`. If something looks off in game, the wiki and the game win, so please fix the file.

## Fields

Rods (`rods.json`):

| Field | Meaning |
| --- | --- |
| `name` | Rod name exactly as in game |
| `lure_speed` | Percent. How fast fish bite; lure time is base x (1 - lure/100), and anything above 99 does nothing extra. `"inf"` means infinite |
| `luck` | Percent. Rarer fish; does not change how the macro plays |
| `control` | Added to the reel bar's width, which is 30% of the track at 0 control (0.2 makes it 50%) |
| `resilience` | Percent. Higher means the fish moves less while reeling |
| `progress_speed` | Percent. The rod's flat Progress Speed bonus, if any |
| `max_kg` | Heaviest fish the rod can hold; `null` means infinite |
| `slashes` | `true` if the rod slashes or stuns the fish during the reel minigame |
| `big_shake_button` | `true` for rods with a larger shake button (Steady Rod) |
| `wiki` | Link to the rod's wiki page (abilities, how to get it) |

Enchants (`enchants.json`) use the same stat fields plus `category` (regular, exalted, cosmic, quest, twisted, sovereign, sovereign_secondary, limited), `slot` (`primary` for normal enchant relics, `secondary` for cosmic and sovereign secondary enchants), `effect` (a short summary) and `affects_reel` (`true` if it slashes, stuns or freezes the fish). Only flat, always-on bonuses are filled in as numbers; chance or weather based effects stay in the text.

## Adding a new rod

1. Add a line to `tools/rods.psv` with the stats from the rod's wiki page, then run `python tools/import_wiki_data.py`. Or edit `rods.json` directly: copy an entry and change the values.
2. Restart the app. The new rod appears in the picker.

The test suite checks that names are unique, so run `python -m pytest` before opening a pull request.

## How the stats change the settings

When **Tune settings to rod** is on, picking a rod or enchant updates these settings (see `suggest()` in [`fisch_macro/core/rods.py`](../fisch_macro/core/rods.py)):

| Combined stat | Setting it changes |
| --- | --- |
| Lure speed (capped at 99%) | Max wait for bite: 60 s x (1 - lure/100), at least 10 s |
| Control | Bar width (30% + control): reel dead zone and sensitivity |
| Resilience | Reel sensitivity (calmer fish, gentler steering) |
| Negative resilience, or a bar under 30% | Switches the reel controller to PD with more prediction |
| Progress speed | Reel timeout |
| Bigger shake button | Shorter shake click delay |

These are starting values worked out from the stats. They will be tuned once the fishing loop is tested in game.

# Rod and enchant data

The rod picker on the Fishing page reads two plain JSON files:

- [`fisch_macro/data/rods.json`](../fisch_macro/data/rods.json): every rod and its stats.
- [`fisch_macro/data/enchants.json`](../fisch_macro/data/enchants.json): every rod enchant and its stat bonuses.

## Sources

- Rods: the Fisch Wiki [Fishing Rods](https://fisch.fandom.com/wiki/Fishing_Rods) page (CC BY-SA 3.0).
- Enchants: the Fisch Wiki enchanting pages, cross-checked with [Beebom's enchantment list](https://beebom.com/all-fisch-enchantments-explained).

The retrieval date is stored in each file under `_retrieved`. Numbers were copied from the wiki tables; if something looks off in game, the wiki and the game win, so please fix the file.

## Fields

Rods (`rods.json`):

| Field | Meaning |
| --- | --- |
| `name` | Rod name exactly as in game |
| `lure_speed` | Percent. How fast fish bite. 100 or more skips the shake step |
| `luck` | Percent. Rarer fish; does not change how the macro plays |
| `control` | Fraction of the reel track added to your bar (0.2 = 20% bigger) |
| `resilience` | Percent. Higher means the fish moves less while reeling |
| `progress_speed` | Percent. Only set for rods whose ability is a flat progress bonus |
| `max_kg` | Heaviest fish the rod can hold; `null` means infinite |
| `ability` | Short text of the rod's passive |
| `big_shake_button` | `true` for rods with a larger shake button (Steady Rod) |

Enchants (`enchants.json`) use the same stat fields plus `category` (regular, exalted, cosmic, quest, twisted, sovereign, sovereign_secondary, limited), `slot` (`primary` for normal enchant relics, `secondary` for cosmic and sovereign secondary enchants), `effect` (the full text) and `reel_note` (anything that changes the reel minigame, such as stabs or freezes). Only flat, always-on bonuses are filled in as numbers; chance or weather based effects stay in the text.

## Adding a new rod

1. Open `rods.json` in any text editor.
2. Copy an existing entry, paste it at the end of the `rods` list, and change the values.
3. Restart the app. The new rod appears in the picker.

The test suite checks that names are unique, so run `python -m pytest` before opening a pull request.

## How the stats change the settings

When **Tune settings to rod** is on, picking a rod or enchant updates these settings (see `suggest()` in [`fisch_macro/core/rods.py`](../fisch_macro/core/rods.py)):

| Combined stat | Setting it changes |
| --- | --- |
| Lure speed | Max wait for bite (faster lure, shorter wait); 100% or more drops the shake timeout to 3 s |
| Control | Reel dead zone (a bigger bar tolerates more drift) and sensitivity |
| Resilience | Reel sensitivity (calmer fish, gentler steering) |
| Negative control or resilience | Switches the reel controller to PD with more prediction |
| Progress speed | Reel timeout |
| Bigger shake button | Shorter shake click delay |

These are starting values worked out from the stats. They will be tuned once the fishing loop is tested in game.

# Rod and enchant data

The rod picker under Fishing setup > Rod reads two plain JSON files:

- [`fisch_macro/data/rods.json`](../fisch_macro/data/rods.json): every rod and its stats.
- [`fisch_macro/data/enchants.json`](../fisch_macro/data/enchants.json): every rod enchant and its stat bonuses.

## Sources

Both come from the official Fisch Wiki, [fischipedia.org](https://fischipedia.org) (CC BY-SA):

- Rods: the infobox on each rod's page, listed under [Fishing Rods](https://fischipedia.org/wiki/Fishing_Rods). Removed and test rods are left out.
- Enchants: the tables on the [Enchanting](https://fischipedia.org/wiki/Enchanting) page (regular, exalted, cosmic, twisted, quest, sovereign, affixes, limited). Spear and harpoon enchants are left out.

The raw tables are in `tools/wiki-data/rods.psv` and `tools/wiki-data/enchants.psv`; `python tools/import_wiki_data.py` rebuilds the JSON from them. The retrieval date is stored in each JSON file under `_retrieved`. If something looks off in game, the wiki and the game win, so please fix the file.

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

Enchants (`enchants.json`) use the same stat fields plus `category` (regular, exalted, cosmic, quest, twisted, miscellaneous, sovereign, affix, limited), `slot`, `pillar`, `effect` (a short summary) and `affects_reel` (`true` if it slashes, stuns or freezes the fish). Only flat, always-on bonuses are filled in as numbers; chance or weather based effects stay in the text.

## Enchant setups

A rod is set up one of three ways (official wiki, [Enchanting](https://fischipedia.org/wiki/Enchanting)):

| Setup | Main enchant | Secondary | Affixes |
| --- | --- | --- | --- |
| Normal | one `primary` enchant | one `secondary` enchant | none |
| Both slots | one `both` enchant (Northstar or Eldritch) | none: it takes both slots | none |
| Keeperbound | one `sovereign` enchant (from a Sovereign Relic) | none: the Sovereign enchant takes both slots | up to three, one per pillar |

The Statue of Sovereignty's affix pillars (Keeper Level 4) each hold one relic, so a Keeperbound rod can carry up to one affix from each `pillar`:

- `twisted`: Twisted or Crested (Twisted or Crested Relic)
- `quest`: Sanctified, Sifting or Unshakeable (Song of the Deep, Dune or Invincible Relic)
- `limited`: one event affix, such as Spooky, Festive or Valentine's

Fishing setup > Rod shows the secondary picker for a normal rod, the three affix pickers for a Keeperbound one, and neither for Northstar or Eldritch, so every valid setup can be picked and nothing else. If the settings file names an impossible setup, `combine()` leaves out what doesn't fit and says why. The stats assume the Sovereign enchant works at full power. Home > Auto Relic tracks the real power level (see `fisch_macro/core/power.py`).

## Rod passives

[`fisch_macro/data/rod_passives.json`](../fisch_macro/data/rod_passives.json) holds what each rod's own passive does, as numbers. It is built from `tools/wiki-data/rod_passives.psv` (`python tools/import_wiki_data.py passives`), which is filled in from the Ability box on each rod's wiki page; the notes at the top of that file explain every effect. `fisch_macro/core/passives.py` reads it. It is used by:

- **Enchant finder**: the passive counts for the bare rod and for every setup. A fish has one mutation, so mutation enchants add little on a rod that already mutates every fish (the wiki's priority rule decides which one wins); Fischmas enchants are 1.5 times as strong on Santa's Wishkeeper, and so on.
- **Combined rod stats**: only passives that always change stats or enchants (Santa's Wishkeeper, Pinion's Aria, Marrow Rod, Duskwire, Cinder Block Rod, Nevermoor with Sub-Zero).
- **Catch chance**: luck, weight limits, and rods that change which fish bite.

A passive that is only on some of the time counts at an estimated share of the time. What can't be turned into a number is written in the last column and shown in the app instead of being guessed. Rod Mastery rewards aren't counted.

## Adding a new rod

1. Add a line to `tools/wiki-data/rods.psv` with the stats from the rod's wiki page, and one or more lines to `rod_passives.psv` for its passive, then run `python tools/import_wiki_data.py`. Or edit `rods.json` directly: copy an entry and change the values.
2. Restart the app. The new rod appears in the picker.

The test suite checks that names are unique, so run `python -m pytest` before opening a pull request.

## How the stats change the settings

When **Tune settings to rod** is on, picking a rod or enchant updates these settings (see `suggest()` in [`fisch_macro/core/rods.py`](../fisch_macro/core/rods.py)):

| Combined stat | Setting it changes |
| --- | --- |
| Lure speed (capped at 99%) | Max wait for bite: 60 s x (1 - lure/100), at least 10 s |
| Control | Bar width (30% + control): reel dead zone and sensitivity, and the reference bar size for calibration |
| Resilience | Reel sensitivity (calmer fish, gentler steering) |
| Negative resilience, or a bar under 30% | Switches the reel controller to PD with more prediction |
| Progress speed | Reel timeout |
| Bigger shake button | Shorter shake click delay |

These are starting values worked out from the stats. They will be tuned once the fishing loop is tested in game.

## The bar size as a calibration reference

Fishing setup > Rod shows the combined reel bar size (30% of the track plus the combined control of the rod, its enchants and its affixes). Calibration gets the same number: when its two bar readers disagree on a frame, it trusts the one that sees a bar of that size, it keeps a bar width at that size even if it was seen less often than usual, and it logs a warning if no learned bar width is near it (usually a sign that the rod or enchants picked don't match the rod in game). Some rods change their bar during the reel (Santa's Wishkeeper squeezes it while you hold, Onirifalx loses control with each perfect catch), so the stats are a reference point, not a rule.

## The Requiem's rhythm

With the Requiem picked, the reel is played in a steady rhythm instead of the chosen reel controller (`RhythmController` in `fisch_macro/core/reel.py`). On this rod every press and every release with the fish in the bar adds progress, and doing it too fast snaps the reel (official wiki). The wiki gives no number; players put the limit at about 0.25 seconds. So the button never changes sooner than 0.28 seconds after its last change (a full click takes a little over half a second), from the first press of the reel on. On a fish that locks the progress speed the wiki says the click threshold is higher, without saying how much; the same beat is used there. To keep the bar centered, some beats run a little longer. Each change is timed to its exact moment instead of waiting for the next frame. Stopping, pausing or leaving Roblox still lets go at once. After each reel the log has a "Rhythm:" line: when each press and release came, how full the progress bar was, and whether the fish was in the bar.

## The Black Fairy's knife

Every 5 to 8 seconds the Black Fairy shows Soul Judgement: a knife above the reel with a Space icon under it, and a thin line crossing the blade. Space while the line is on the hole in the middle gives +55% progress and holds the fish still for 4 seconds; anywhere else gives +10% (official wiki). With this rod picked (or a profile named after it), the macro follows the line, which crosses once from either side at about 335 px a second, works out its speed and presses Space once per knife so the press lands on the hole, while reeling goes on (`fisch_macro/core/blackfairy.py`). It only presses when both the Space icon and the blade are on screen in that frame. The line is on the hole for about 0.09 seconds; `PRESS_LEAD_S` is how long before its middle the key is pressed. The game's special action key has to be Space. The log says where the line was at each press and how much progress it gave.

## Rod minigames

Some rods play a game of their own on top of the reel. With **Play rod minigames** on (Fishing setup, on by default), the macro plays them while it reels (`fisch_macro/core/skills.py`; Tranquility is in `fisch_macro/core/musicgame.py`, the bell in `core/reel.py`). It goes by the rod picked, or by a rod's name in the profile's name. What each game does comes from the official wiki; sizes, colors and timing were measured on showcase videos and in-game pictures.

| Rod | What the macro does |
| --- | --- |
| Tranquility Rod | Plays the four lanes of music notes: each lane's key (D F J K unless changed) when a note is on its ring. Found by its four rings with any rod picked. |
| Oppressor | Special Action while the parry brackets are lit |
| Record Breaker | Special Action when the needle is on the record's mark |
| Dutchman's Rod | Special Action once a second to send out the ghost fish, for as long as the walls keep growing |
| Xorcist | Right click when enough static is stored |
| Stellarwave Melody | Clicks the zodiac signs in the order shown |
| MiguRod | Keeps the bar out of the slashes, and Special Action for the counterattack |
| Jinglestar Rod | Presses at an even pace so the bell counts ten in time, and steers by how long each press is |
| Meteoric Rod, Nutcracker Caster | Moves the bar away from the rock or the bite, then back to the fish |
| Noiseform | Puts the bar on the box with the warning sign's shape |
| Pinion's Aria | Catches the falling notes, as long as the fish can stay in the bar |
| Cupid's Bow, Maelstrom | Times each hold so it lets go with the meter at about 90% (80 to 100% pays) and the fish in the bar |
| Santa's Wishkeeper, Lemonade Serenade | Holds for just over half a second where the fish allows it, so each release sends down a present or a drop |
| Starshell Rod, Santa's Miracle Rod | Puts the bar under the falling shell or present, never letting go of the fish for it |
| Halibut Harpoon | Keeps both the fish and the round blue mark in the bar until the last of the 15 to 35 harpoons has landed there, about 0.65 s after the mark is gone. It goes along sooner when the fish swims off the other way. A mark too far from the fish is left alone, since harpoons only pay with the fish in the bar |
| Fruitline | Leans the bar onto fruit near the fish |

**Special Action key** has to be the same key as in Fisch's own settings. A press only goes out while Roblox is in front and the reel is on screen, and an error in a game leaves the reeling alone. The log says what was pressed and why. The timing has not been checked in a live game: `PRESS_LEAD_S` in `skills.py` and `LEAD_S` in `musicgame.py` say how early a key is pressed.

The charge rods have their own controller (`ChargeController` in `core/reel.py`), whatever reel controller is chosen. The meter fills at another speed on every hold, so it is read in each frame and the speed is worked out from that. In simulated reels it made 0.5 to 1.2 paid releases a second, with the fish in the bar 0 to 10% less of the time than plain steering.

Nothing extra is needed for the Snowman Rod, Sand Castle Caster, Apollo's Sunshot and Acidgrinder, whose charge adds up over ordinary holds, or for Astraeus Serenade, whose stars fall where the bar already is.

Not played: the Turkey-Leg Line's leaves, the Fallen Divinity's feathers and the Noiseform's arrows (no picture shows them falling clearly enough to measure), the Soulseamed Felina's stitches (a snapped one can't be told apart reliably behind the clouds and glow), the Krampus-Kutter's presents (as likely bad as good), and Tranquility with arrow keys or lanes turned upside down.

## Nukes

Now and then a nuke comes up with a catch, with any rod. With **Balance nukes** on (Fishing setup, on by default), the macro finds the dial whenever it isn't casting or reeling and taps Q and E to keep the needle near the middle until the countdown is over (`fisch_macro/core/nuke.py`). The minigame turns the camera half way round, levels it and puts the rod away. So before the next cast the macro resets zoom and tilt, turns the camera until the compass at the top of the screen looks the way it did at the last casts (`turn_back` in `fisch_macro/core/camera.py`), and takes the rod out again. The camera is only turned when the compass can be read and shows another direction, and it is turned back to where it was if the search fails. With the setting off, it only does that last part.

The dial finder was checked on recordings and screenshots; the balancing itself on a simulated needle with the measured speeds. The log says how often each key was pressed and how far the needle got.

## Reel designs

`fisch_macro/data/reel_designs.json` says how rods with their own reel art draw the track, bar, fish line and progress bar, as colors measured from the reel pictures on the official wiki, the Fandom wiki, showcase videos and in game (no picture is part of the app). The macro reads those reels with it first, and the usual readers judge when the design isn't on screen. `python tools/reel_designs.py "<folder with the pictures>"` rebuilds it.

## Rod interactions

`fisch_macro/data/rod_interactions.json` lists what each rod itself does on the reel, by kind: slash, whirlpool, black hole, falling stars, charge meter and so on, with the progress it gives (`gain`) or takes (`lose`) at once, what it does to the bar (`causes`: `squeeze`, `lock`), and any colors it shows around the reel (`looks`). The boss tracker logs these as "Rod interaction: <kind>" and never counts them as a boss's attack. A drop of another size, or an effect the rod doesn't have, still counts as an attack.

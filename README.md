# Parallax

An open source Windows desktop app that automates the fishing loop in the Roblox game Fisch (cast, shake, reel) by reading the screen and sending mouse and keyboard input. It comes with a full stats dashboard and settings you can change in the app or by hand in a settings file.

> **Status:** v0.2, first version of the real fishing loop. Detection is tuned on recordings of the game at 1920x1080 (shake buttons, the reel track, your bar in any tint, the fish line and the progress bar) and on screenshots from a live game, so try **Detection > Test on screen** first. Set **Settings > App & window > Fishing mode** to **Demo** to try the app without the game. The plan lives in [`docs/design.md`](docs/design.md).

> **Ban risk:** Roblox's Terms of Use prohibit automation. Any account that runs a macro risks a ban. Use it at your own risk.

![Dashboard](docs/screenshots/dashboard.png)

## Install

1. Download **[FischyMacro-Setup.exe](https://github.com/JustAn0rdinaryPerson/Fisch-Macros/releases/latest/download/FischyMacro-Setup.exe)** (always the newest version; every version is on the [Releases](https://github.com/JustAn0rdinaryPerson/Fisch-Macros/releases) page).
2. Run it. Windows may show "Windows protected your PC" because the app is not code-signed (that costs money): click **More info**, then **Run anyway**.
3. Pick where to install it (or keep the default) and whether you want a desktop shortcut. No Python needed, no admin rights needed.

**Updates:** when you open the app it checks for a newer version. If there is one, a bar shows **Update now**: one click downloads it, checks it, installs it over the old one and reopens the app. Your settings, profiles and history stay where they are (`%APPDATA%\FischyMacro`). Turn the check off under **Settings > App & window > Check for updates**; **About > Check for updates** still works by hand.

To uninstall, use **Settings > Apps** in Windows. Your settings stay in `%APPDATA%\FischyMacro` in case you reinstall; delete that folder to remove them too.

## Run from source

You need Windows and [Python 3.10 or newer](https://www.python.org/downloads/) (tick "Add Python to PATH" when installing).

1. Download the repo (green **Code** button, **Download ZIP**) and unzip it, or `git clone` it.
2. Double-click **`run.bat`**. The first run sets up a private Python environment in `.venv` (about a minute); after that it opens straight away.

To make a standalone `.exe`, double-click **`installer\build.bat`**. It creates `dist\FischyMacro\FischyMacro.exe`, and the setup file in `dist\installer\` if [Inno Setup 6](https://jrsoftware.org/isdl.php) is installed. Every pull request builds both in GitHub Actions, and every merge to `main` publishes them as a signed release (see [Releases and updates](#releases-and-updates)).

Developers: `pip install --require-hashes -r requirements/dev.lock`, then `python -m fisch_macro` to run and `python -m pytest` to test.

## What it does

**Version 1: fishing only**

- Three cast styles: **Perfect cast** (holds while the power bar fills and lets go in the green zone at the top), **Quick cast** (an instant click, power doesn't matter) and **Hold for a set time**.
- Casts, answers shake prompts (click, with a keyboard backup when a circle is not seen, or Navigation mode, which presses Enter and never needs to see the circle), and plays the reel minigame with the **Smart controller**, which measures how your rod's bar speeds up and falls and glides it onto the fish instead of spam clicking.
- Rods that skip shaking (instant lure) go straight from the bite to reeling. Catches and escapes are told apart by the progress bar under the reel.
- Input only goes out while the macro is running, not paused, and **Roblox is the focused window** (checked right before every click). If you click away, it pauses and lets go of the mouse.
- **Test detection** under Fishing setup > Detection: take one picture of the screen, or load a screenshot you saved, and see what the macro finds.
- **Follow the Roblox window**: works in full screen and windowed Roblox; the watched area is fitted to the game window automatically, also with two monitors.
- **Freeze screen (F10)**: freezes a picture of your screen so you can draw a box around the reel bar or the area to watch, and pick the shake button, fish line or Perfect zone colors with an eyedropper. You can save the frozen picture to share it when asking for help.
- Works over bright water and in dark places like caves: the shake button is found by its ring and SHAKE writing, and the reel track by being darker than what is around it.
- **Rod and enchant picker** with every rod (283) and enchant (98) from the official Fisch Wiki. The macro combines the rod's lure speed, control, resilience and progress speed with your enchants and tunes the casting, shake and reel settings to match. See [`docs/rods.md`](docs/rods.md).
- **Self-tuning per rod**: the macro notes its own mistakes (the bar overshooting the fish, reacting too slowly, twitching, a cast that wasn't Perfect) and nudges the reel and cast settings a small step after each catch, separately for calm, fast and jumpy fish. Changes stay within safe limits, roll back if catches get worse, and can be locked or reset. The first reels with a rod also scan its reel bar (colors and size), or click your bar with **Scan reel bar** in Freeze screen.
- **Rod calibration**: every new rod profile gets a **Calibrate** button. Reel a few fish yourself while the macro watches (or let it reel from the start); it learns that rod's reel: the track's size and spot, the bar's width and every color it turns, the fish line, and any symbol on the bar or riding with the fish (arrows, a paw, a cat head). Then it fishes on its own until it catches 10 in a row, showing the streak and how centered it keeps the fish in your bar. It keeps a few reference shots per rod and keeps fine-tuning as you fish.
- **Records what goes wrong**: every cast and reel is recorded while the macro plays, read again frame by frame afterwards, and thrown away if it went fine. Otherwise a short clip stays, named after the problem (missed Perfect, fish outside the bar, bar read in the wrong place, clicks too slow, instant cast), with what the macro read and pressed under every frame. Settings > Screenshots lists each problem with how often it happened. At most 3 clips are kept per rod and problem, and each problem gets an equal share of the size limit. **Report a problem** packs clips, log and settings into one file you send yourself. See `core/recorder.py`, `core/replay.py`, `core/clips.py` and `core/report.py`.
- **Knows catch from loss**: the "You just caught a ..." message settles every reel, so an instant catch (no reel, or one that ends in a blink) counts as a catch and the macro stays in step. If a cast is pressed while the game is still busy and no power bar shows, it casts again. See [`docs/self-tuning.md`](docs/self-tuning.md).
- **Fish by rod**: after each catch the fish's name and weight are read from the catch message with the text reader built into Windows (on your PC, nothing sent anywhere), and History shows every fish each rod has caught.
- **Event alerts**: turn on Alerts and pick events (hunts like Megalodon or Kraken, Strange Whirlpools, Meteors, admin events and more, 71 in all from the official Fisch Wiki). The app reads the banner at the top middle of the game with the Windows text reader, on your PC, and sends a message to your own Discord channel (alerts go only to Discord; set it up on the **Discord & alerts** page). It runs on its own low-priority helper and never reads while the macro casts or reels, so fishing timing comes first.
- **Your own Discord bot**: sets up a server you own with a channel for everything the macro tracks (status, event alerts, every catch, rare catches, lost fish, a live **total fish worth** for the run, hourly reports, session summaries, streaks, logs and updates) and answers questions like `/worth`, `/price Megalodon 60000 Shiny` or `/ask how much have I made today?`. Fish values use the official Fisch Wiki's prices and mutation multipliers. It runs inside the app, nothing to host, and your server and bot token stay on your PC. With **Let Discord control the macro** on (off by default), the bot also takes owner-only `/stop`, `/pause`, `/resume` and `/screenshot` (Roblox window only, shown only to you), so you can check on a run from your phone. Don't want to make a bot? Paste channel webhooks instead and get all the same posts (just no questions). Setup steps: [`docs/discord-bot.md`](docs/discord-bot.md).
- **Calculators** page, with the official Fisch Wiki's four calculators: a **Fish value** calculator (pick a fish, its weight, mutation and attributes; same rounding as the official wiki's Fish Value Calculator), a **Catch chance** calculator (pick a spot, rod, enchants, bait, weather, time, season, luck boosts and events, and see every fish's chance per catch, how many catches it takes to get one, and the odds within N catches, with spots picked from a location list and a fish search), a **Personal Aquarium** calculator (C$ and XP per hour online and offline, the items it drops, and the best fish to put in) and **XP to level**. All use the official Fisch Wiki's data; the chance maths is a Python port of the wiki's own chance calculator and is checked against it in `tests/test_chances.py`.
- **Gear guide** section. **Enchant finder**: pick a rod (and Mella infusion) and what it is for (most money, fastest catches, rare fish, biggest fish, mutations and shinies, levelling, easy reeling for the macro, or your own mix with sliders) and it ranks every enchant setup the rod can have, normal or Sovereign with affixes, worked out from the rod's and enchants' stat numbers and the rod's own passive (`fisch_macro/core/gear.py`, `passives.py`), not copied from anyone's recommendations. Each result says why it suits the goal, its downsides, the final stats and where to get the enchants, and one click puts it on your rod. It also suggests accessories that help. **Accessories**: every accessory in Fisch and what it does, with search and filters (from `tools/wiki-data/accessories.psv`; refresh with `python tools/import_wiki_data.py accessories`).
- Dashboard with catches, success rate, catches per hour, average reel time, streaks, a catches-over-time chart, a success/fail donut, recent catches and a live log.
- **Roblox closed or disconnected**: the macro notices when Roblox closes, crashes or gets disconnected (kicked, server shut down), stops, and tells your Discord, so a long AFK run never dies without you knowing. It checks the Roblox window and reads the new lines of Roblox's own log file on your PC (only reads, never sends). Teleports inside Fisch don't count.
- **Takes the rod out again**: set **Rod hotbar slot** and if casts stop working (the rod was put away after dying, a menu or a teleport) the macro presses that key to take it out again, a few times at most.
- **Start check**: pressing Start first checks that Roblox is open; if not, it doesn't start and says so. Fishing setup > Health check also lists the Fisch settings to check by hand (Camera mode, Higher brightness and saturation, Wind shake, holding your rod).
- **Terminus run**: plays the 25-boss Terminus challenge, where the next boss's reel comes up by itself. You use the item, and the macro only reels: it never casts, shakes or clicks between bosses. **Home > Terminus** shows which boss is on, where a run was lost and your best one. It knows what each boss does and gets ready for it, and has its own handling for whirlpools, sand, a glowing bar and the black screen (see `docs/terminus.md`).
- **Rod power** (rods with a Sovereign enchant): reads the purple power bar above the hotbar between catches and shows the level of each rod, what a catch costs and about how many catches are left, on **Home** and **Home > Auto Relic**. It can warn you on Discord when it gets low. With the gamepass that puts Enchant Rod in the inventory it can also refill the power by itself (off until you turn it on): it uses Enchant or Exalted Relics (you pick which): plain, Big and Glitched ones, or any except the mutations you avoid, never starred ones, up to a limit you set, finds them with the inventory's search, goes on until the power is full, reads every button before clicking it, waits out the game's cooldown between relics, and never touches a rod without a power bar.
- **Auto Appraise** (needs the Appraise Anywhere gamepass): hold a fish, set what you want (mutations like Shiny, or a weight) and press Start on **Home > Auto Appraise**. It presses Appraise Fish and Confirm again and again until the note at the lower right shows what you asked for, with a limit on tries and on C$ spent (Cancel is pressed rather than go over). It reads every button's word with the Windows text reader before clicking it and stops if anything is off.
- Failsafes: stop after a time or catch limit, after repeated failures, or when nothing is detected; random breaks.
- Global hotkeys (Start/Stop F6, Pause F7, Emergency stop F8, Cycle window mode F9, Freeze screen F10) that work while Roblox is focused.
- Profiles (for example one per rod), import/export, and a history of past sessions with CSV export.
- First-run setup: resolution, rod, and a drag-a-box capture region picker.

**Later modules**

- Auto appraisal
- Discord alerts (rare catches, session summaries, failsafe stops)

The app only looks at pixels and presses inputs. It never reads or edits Roblox memory, injects code, needs admin rights, or asks for your Roblox login.

## Look and feel

One bright ocean look: rippling blue water seen from above with rising bubbles, glossy navy **liquid glass** panels and a sunny yellow accent (no Fisch art or logos, the background is painted in code).

The glass bends the background a little at its edges, catches light on its corners and blurs what is behind it. Under **Settings > Look** you can change the accent color, use your own background picture, darken the background, and set the glass style (liquid or frosted), blur and tint. **Reduce decorations** swaps the painted scene for a plain color fade. Bubbles and lights stop moving while the macro runs to save CPU for the game. Fredoka headings and Inter body text.

The window has three modes: full screen, freely resizable windowed (the sidebar turns into an icon rail below 900 px), and a compact always-on-top panel snapped to a screen corner. By default the app switches to compact corner when you press Start and back when you stop.

| Fishing settings and rod picker | Compact corner | Theme picker and Look and feel |
| --- | --- | --- |
| ![Fishing](docs/screenshots/fishing.png) | ![Compact](docs/screenshots/compact.png) | ![Look and feel](docs/screenshots/look-and-feel.png) |

## Settings

Every setting has a plain-language description: a line under it in the app, an **i** button with tips, a **Reset** link when it differs from the default, and the same text as a comment in the settings file. All descriptions live in one file, [`fisch_macro/settings/descriptions.json`](fisch_macro/settings/descriptions.json); [`docs/default_settings.toml`](docs/default_settings.toml) shows the full commented file.

Your settings and stats are stored only on your PC in `%APPDATA%\FischyMacro\` (`settings.toml`, `history.db`, `window_state.json` and `logs\`), never in this repo. Edit `settings.toml` in Notepad while the macro is stopped and the app picks it up; if a line has a mistake, the app shows the line number and keeps the last good settings.

Detection is written for 1920x1080 and scales to any screen. Pick your resolution (or type a custom one) and your Windows display scaling under Detection.

## Project layout

```
fisch_macro/
  app.py              start-up
  updater.py          update check, signature check, download and install
  notify.py           Discord webhook alerts
  discord/            your own Discord bot: server setup, posting, commands (api.py and gateway.py are its only network code)
  core/               real engine (live_engine.py), vision, reel controller, Windows input, demo engine, session + failsafes, stats, history, hotkeys, rod data logic
  settings/           descriptions.json, settings store (tomlkit), default file generator
  data/               rods.json, enchants.json, rod_passives.json, fish.json and mutations.json (fish prices), events.json
  modules/            plug-in point for auto appraise, Discord alerts
  ui/                 themes, painted backgrounds, liquid glass, widgets, pages, compact view, region picker, wizard
installer/            build.bat (makes the .exe and setup file), FischyMacro.pyw (exe entry point), Inno Setup script
requirements/         pinned Python packages: app, dev (tests + build), release (signing in CI)
docs/                 design notes, guides, screenshots, default_settings.toml (every setting, commented)
tools/                wiki data import (tables in wiki-data/), release signing (sign_release.py)
tests/                pytest suite (runs headless)
run.bat               runs the app from source
```

Both engines subclass `FishingEngine` in `core/engine.py`. The real one (`core/live_engine.py`) runs on its own thread and uses `core/vision.py` (OpenCV), `core/capture.py` (mss), `core/reel.py` (bar controller) and `core/win32.py` (focus check and `SendInput`, through ctypes).

## Privacy

No telemetry and no accounts. The app only goes online for the update check, which asks GitHub for this repo's newest release and sends nothing about you (just a `FischyMacro-Updater/<version>` user agent) and can be turned off, and for Discord, only if you set it up yourself: your webhook or your own bot, talking only to Discord's own addresses (see [`docs/discord-bot.md`](docs/discord-bot.md#security)). The repo contains no personal data, file paths, screenshots of anyone's game, Discord servers, bot tokens or webhook URLs.

## Security

- Apart from the updater (below), the app never downloads or runs code. It does not use `eval`, `exec`, `pickle` or YAML, and the settings file is plain TOML read as data only, so a bad or shared settings file can at worst reset a value to its default.
- The only program it starts is Windows Notepad (by its full path) when you click "Open settings file". Links in the app only open the official Fisch Wiki or this repo.
- Mouse and keyboard input uses Windows `SendInput` and is sent only while Roblox (checked by its program name, not just the window title) is the focused window. Screen capture reads only the area the macro watches and keeps pictures in memory; debug screenshots are saved only if you turn them on.
- Global hotkeys use Windows `RegisterHotKey`, which only reports the keys you set. The app does not record any other keys.
- Every Python package is pinned to an exact version and file hash (`requirements/app.lock`, `requirements/dev.lock`), so `run.bat`, `installer\build.bat` and CI refuse a tampered download.
- CI only has read access to the repo, and its GitHub Actions are pinned to exact commits.
- Only download the app from this repo's Releases page. The `.exe` and setup are not code-signed, so Windows SmartScreen may warn the first time.

### Releases and updates

Every merge to `main` runs the tests, builds the app and installer in GitHub Actions, and publishes release `v0.2.<build number>` with three files: `FischyMacro-Setup-<version>.exe`, `update.json` (version, file name, size and SHA-256 of the installer) and `update.json.sig`, an **Ed25519 signature** of `update.json`. The private key is the `UPDATE_SIGNING_KEY` repository secret, which only the release job can read (pull requests never see it); the matching public key is built into the app (`PUBLIC_KEY` in [`fisch_macro/updater.py`](fisch_macro/updater.py)).

What the updater does, and what it protects against:

| Threat | Protection |
| --- | --- |
| Someone on your network (fake Wi-Fi, a proxy) changes the download | HTTPS only, TLS 1.2+, certificate and host name always checked, no option to skip. The installer's SHA-256 must match the signed value. |
| A redirect to another site | Every address, including each redirect, must be `https` on port 443 and one of `api.github.com`, `github.com`, `objects.githubusercontent.com`, `release-assets.githubusercontent.com`. Only the HTTPS handler is loaded, so `http:`, `file:` and `ftp:` can't be used at all. |
| A fake or edited release on GitHub (for example a leaked GitHub token or a bad workflow) | The app only accepts `update.json` signed by the project key, so a matching hash on the release page is not enough. |
| Going back to an old, buggy version (downgrade) | The signed version must be newer than yours and equal the release tag. |
| Huge or endless downloads, hanging connections | Size caps on every request (the installer may not exceed its signed size) and 20-second time limits. |
| Swapping the file on disk after it was checked | It is saved in a new private folder under `%APPDATA%\FischyMacro\updates`, with a fixed file name pattern (never taken from the server), and hashed again right before it runs. |
| Privacy | Nothing about you is sent, and the check can be turned off. |

Not covered: if the signing key itself leaks, an attacker could sign updates, so keep it private (a new key means everyone reinstalls once). Code-signing the `.exe` with a paid certificate would also remove the SmartScreen warning.

## Credits

Rod stats and enchant effects from the official Fisch Wiki: [Fishing Rods](https://fischipedia.org/wiki/Fishing_Rods) and [Enchanting](https://fischipedia.org/wiki/Enchanting) (CC BY-SA). Fonts: [Fredoka](https://fonts.google.com/specimen/Fredoka) and [Inter](https://fonts.google.com/specimen/Inter), SIL Open Font License. Not affiliated with Roblox or the makers of Fisch.

## License

[MIT](LICENSE)

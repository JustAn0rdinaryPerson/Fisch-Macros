# Fischy Macro

An open source Windows desktop app that automates the fishing loop in the Roblox game Fisch (cast, shake, reel) by reading the screen and sending mouse and keyboard input. It comes with a full stats dashboard and settings you can change in the app or by hand in a settings file.

> **Status:** v0.2, first version of the real fishing loop. Detection is tuned on recordings of the game at 1920x1080 (shake buttons, the reel track, your bar in any tint, the fish line and the progress bar) and on screenshots from a live game, so try **Detection > Test on screen** first. Set **General > Fishing mode** to **Demo** to try the app without the game. The plan lives in [`docs/design.md`](docs/design.md).

> **Ban risk:** Roblox's Terms of Use prohibit automation. Any account that runs a macro risks a ban. Use it at your own risk.

![Dashboard](docs/screenshots/dashboard.png)

## Run it

You need Windows and [Python 3.10 or newer](https://www.python.org/downloads/) (tick "Add Python to PATH" when installing).

1. Download the repo (green **Code** button, **Download ZIP**) and unzip it, or `git clone` it.
2. Double-click **`run.bat`**. The first run sets up a private Python environment in `.venv` (about a minute); after that it opens straight away.

To make a standalone `.exe`, double-click **`build.bat`**. It creates `dist\FischyMacro\FischyMacro.exe`; share the whole `dist\FischyMacro` folder. Every push to GitHub also builds the exe in GitHub Actions, so anyone can check that a release matches the source.

Developers: `pip install --require-hashes -r requirements-dev.lock`, then `python -m fisch_macro` to run and `python -m pytest` to test.

## What it does

**Version 1: fishing only**

- Three cast styles: **Perfect cast** (holds while the power bar fills and lets go in the green zone at the top), **Quick cast** (an instant click, power doesn't matter) and **Hold for a set time**.
- Casts, answers shake prompts (click, with a keyboard backup when a circle is not seen, or Navigation mode, which presses Enter and never needs to see the circle), and plays the reel minigame with a tunable controller.
- Rods that skip shaking (instant lure) go straight from the bite to reeling. Catches and escapes are told apart by the progress bar under the reel.
- Input only goes out while the macro is running, not paused, and **Roblox is the focused window** (checked right before every click). If you click away, it pauses and lets go of the mouse.
- **Test detection** on the Detection page: take one picture of the screen, or load a screenshot you saved, and see what the macro finds.
- **Follow the Roblox window**: works in full screen and windowed Roblox; the watched area is fitted to the game window automatically, also with two monitors.
- **Freeze screen (F10)**: freezes a picture of your screen so you can draw a box around the reel bar or the area to watch, and pick the shake button, fish line or Perfect zone colors with an eyedropper. You can save the frozen picture to share it when asking for help.
- Works over bright water and in dark places like caves: the shake button is found by its ring and SHAKE writing, and the reel track by being darker than what is around it.
- **Rod and enchant picker** with every rod (283) and enchant (98) from the official Fisch Wiki. The macro combines the rod's lure speed, control, resilience and progress speed with your enchants and tunes the casting, shake and reel settings to match. See [`docs/rods.md`](docs/rods.md).
- **Self-tuning per rod**: the macro notes its own mistakes (the bar overshooting the fish, reacting too slowly, twitching, a cast that wasn't Perfect) and nudges the reel and cast settings a small step after each catch, separately for calm, fast and jumpy fish. Changes stay within safe limits, roll back if catches get worse, and can be locked or reset. **Calibrate** fishes a few catches to measure the colors where you fish. See [`docs/self-tuning.md`](docs/self-tuning.md).
- **Fish by rod**: after each catch the fish's name and weight are read from the catch message with the text reader built into Windows (on your PC, nothing sent anywhere), and History shows every fish each rod has caught.
- Dashboard with catches, success rate, catches per hour, average reel time, streaks, a catches-over-time chart, a success/fail donut, recent catches and a live log.
- Failsafes: stop after a time or catch limit, after repeated failures, or when nothing is detected; random breaks.
- Global hotkeys (Start/Stop F6, Pause F7, Emergency stop F8, Cycle window mode F9, Freeze screen F10) that work while Roblox is focused.
- Profiles (for example one per rod), import/export, and a history of past sessions with CSV export.
- First-run setup: resolution, rod, and a drag-a-box capture region picker.

**Later modules**

- Auto appraisal
- Auto sell
- Discord alerts (rare catches, session summaries, failsafe stops)

The app only looks at pixels and presses inputs. It never reads or edits Roblox memory, injects code, needs admin rights, or asks for your Roblox login.

## Look and feel

An original underwater glass theme (no Fisch art or logos): a sunlit ocean with light rays, rising bubbles and a soft seabed with kelp and coral, all painted in code, with frosted glass cards, a glass sidebar and top bar, cyan glowing charts and a progress ring. Fredoka headings and Inter body text. A brighter **Shallow water** theme is in General settings, and **Reduce decorations** leaves only the water gradient. Bubbles stop while the macro runs to save CPU for the game.

The window has three modes: full screen, freely resizable windowed (the sidebar turns into an icon rail below 900 px), and a compact always-on-top panel snapped to a screen corner. By default the app switches to compact corner when you press Start and back when you stop.

| Fishing settings and rod picker | Compact corner | Shallow water theme |
| --- | --- | --- |
| ![Fishing](docs/screenshots/fishing.png) | ![Compact](docs/screenshots/compact.png) | ![Shallow water](docs/screenshots/shallow-water.png) |

## Settings

Every setting has a plain-language description: a line under it in the app, an **i** button with tips, a **Reset** link when it differs from the default, and the same text as a comment in the settings file. All descriptions live in one file, [`fisch_macro/settings/descriptions.json`](fisch_macro/settings/descriptions.json); [`default_settings.toml`](default_settings.toml) shows the full commented file.

Your settings and stats are stored only on your PC in `%APPDATA%\FischyMacro\` (`settings.toml`, `history.db`, `window_state.json` and `logs\`), never in this repo. Edit `settings.toml` in Notepad while the macro is stopped and the app picks it up; if a line has a mistake, the app shows the line number and keeps the last good settings.

Detection is written for 1920x1080 and scales to any screen. Pick your resolution (or type a custom one) and your Windows display scaling under Detection.

## Project layout

```
fisch_macro/
  app.py              start-up
  core/               real engine (live_engine.py), vision, reel controller, Windows input, demo engine, session + failsafes, stats, history, hotkeys, rod data logic
  settings/           descriptions.json, settings store (tomlkit), default file generator
  data/               rods.json, enchants.json
  modules/            plug-in point for auto appraise, auto sell, Discord alerts
  ui/                 theme, sea decorations, widgets, pages, compact view, region picker, first-run wizard
tests/                pytest suite (runs headless)
```

Both engines subclass `FishingEngine` in `core/engine.py`. The real one (`core/live_engine.py`) runs on its own thread and uses `core/vision.py` (OpenCV), `core/capture.py` (mss), `core/reel.py` (bar controller) and `core/win32.py` (focus check and `SendInput`, through ctypes).

## Privacy

No telemetry, no accounts, no network calls. The repo contains no personal data, file paths, screenshots of anyone's game, or webhook URLs.

## Security

- The app never downloads or runs code. It does not use `eval`, `exec`, `pickle` or YAML, and the settings file is plain TOML read as data only, so a bad or shared settings file can at worst reset a value to its default.
- The only program it starts is Windows Notepad (by its full path) when you click "Open settings file". Links in the app only open the official Fisch Wiki or this repo.
- Mouse and keyboard input uses Windows `SendInput` and is sent only while Roblox (checked by its program name, not just the window title) is the focused window. Screen capture reads only the area the macro watches and keeps pictures in memory; debug screenshots are saved only if you turn them on.
- Global hotkeys use Windows `RegisterHotKey`, which only reports the keys you set. The app does not record any other keys.
- Every Python package is pinned to an exact version and file hash (`requirements.lock`, `requirements-dev.lock`), so `run.bat`, `build.bat` and CI refuse a tampered download.
- CI only has read access to the repo, and its GitHub Actions are pinned to exact commits.
- Only download the app from this repo's Actions or Releases page. The `.exe` is not code-signed, so Windows SmartScreen may warn the first time.

## Credits

Rod stats and enchant effects from the official Fisch Wiki: [Fishing Rods](https://fischipedia.org/wiki/Fishing_Rods) and [Enchanting](https://fischipedia.org/wiki/Enchanting) (CC BY-SA). Fonts: [Fredoka](https://fonts.google.com/specimen/Fredoka) and [Inter](https://fonts.google.com/specimen/Inter), SIL Open Font License. Not affiliated with Roblox or the makers of Fisch.

## License

[MIT](LICENSE)

# Fisch Macro

An open source Windows desktop app that automates the fishing loop in the Roblox game Fisch (cast, shake, reel) by reading the screen and sending mouse and keyboard input. It comes with a full stats dashboard and settings you can change in the app or by hand in a settings file.

> **Status:** design phase. No app code yet. The plan lives in [`docs/design.md`](docs/design.md) and the UI mockup in [`docs/mockup/`](docs/mockup/).

> **Ban risk:** Roblox's Terms of Use prohibit automation. Any account that runs a macro risks a ban. Use it at your own risk.

## What it will do

**Version 1: fishing only**

- Casts, answers shake prompts (click or keyboard navigation), and plays the reel minigame with a tunable controller.
- Dashboard with catches, success rate, catches per hour, average reel time, streaks, charts and a live log.
- Failsafes: stop when Roblox loses focus, after a time or catch limit, after repeated failures, or when nothing is detected.
- Global hotkeys (Start/Stop F6, Pause F7, Emergency stop F8, Cycle window mode F9).
- Profiles (for example one per rod) and a history of past sessions.

**Later modules**

- Auto appraisal
- Auto sell
- Discord alerts (rare catches, session summaries, failsafe stops)

The app only looks at pixels and presses inputs. It never reads or edits Roblox memory, injects code, needs admin rights, or asks for your Roblox login.

## Look and feel

An original ocean theme (no Fisch art or logos): deep-sea navy backgrounds, seafoam `#4FE3C8` for Start and highlights, coral `#FF9F6B` for Stop and failures, a seabed strip with sand, seaweed and coral, Fredoka headings and Inter body text. A "Reduce decorations" setting hides the sea life.

The window works in three modes: full screen, freely resizable windowed, and a compact always-on-top panel snapped to a screen corner next to Roblox.

## Planned tech stack

| Need | Choice |
| --- | --- |
| UI and charts | PySide6 + QtCharts |
| Screen capture | mss |
| Detection | OpenCV + NumPy |
| Input | pydirectinput / Win32 SendInput |
| Hotkeys | keyboard or pynput |
| Settings file | TOML via tomlkit |
| Packaging | PyInstaller (.exe) |

Detection is designed around 1920x1080 by default, with presets and a region picker for other resolutions.

## Settings

Every setting has a plain-language description, shown under it in the app and as a comment in the settings file. Your settings and stats are stored only on your PC in `%APPDATA%\FischMacro\` (`settings.toml` and `history.db`), never in this repo. The full list of settings is in [`docs/design.md`](docs/design.md#settings-reference).

## Privacy

No telemetry, no accounts, no network calls in version 1. The repo contains no personal data, file paths, screenshots of anyone's screen, or webhook URLs.

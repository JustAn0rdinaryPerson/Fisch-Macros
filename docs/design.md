# Fisch macro: UI and settings design

Design snapshot, December 2026.

## Overview

The app is a Windows desktop program, written in Python, that runs the Fisch fishing loop (cast, shake, reel) by reading the screen and sending mouse and keyboard input, with a full stats dashboard and settings editable both in the app and in a plain text file. This doc covers only the UI and settings; no code is written yet.

**Decided**

- Windows only, Python, packaged as a double-clickable .exe.
- Full dashboard with stats, not a minimal overlay.
- Version 1 automates fishing only. Auto appraisal, auto sell and Discord alerts come later as separate modules.
- Every setting is editable in the app and in a human-readable settings file.
- Fully open source, with no personal data anywhere in the repo.

**Not in version 1**

- Anything that reads or edits Roblox memory or injects code. The app only looks at pixels and presses inputs.
- Appraisal, selling, inventory management, notifications.

Roblox's Terms of Use prohibit automation, so any account that runs this risks a ban. The README should say so plainly.

## Tech choices

PySide6 (Qt) is the recommended UI toolkit: it gives a real dashboard look, built-in charts, and an LGPL license that works for an open source app.

| Need | Choice | Why |
| --- | --- | --- |
| UI and charts | PySide6 + QtCharts | Native-looking tabs, tables, charts, dark theme; official Qt binding |
| Screen capture | mss | Fast region screenshots, tiny dependency |
| Image detection | OpenCV + NumPy | Color masks and template matching for the shake button and reel bar |
| Input | pydirectinput or Win32 SendInput | Roblox ignores some synthetic input; SendInput-style input is more reliable |
| Global hotkeys | keyboard or pynput | Hotkeys work while Roblox has focus |
| Settings file | TOML via tomlkit | Readable by hand, supports comments, keeps them when the app saves |
| Packaging | PyInstaller | One-folder or one-file .exe |

**Safety of Python and packages**

- Python itself is safe; the risk is in third-party packages, so the app uses only the widely used ones above.
- Versions and file hashes are pinned in `requirements/app.lock` and `requirements/dev.lock`, so a compromised or tampered release is never installed silently.
- PyInstaller .exe files sometimes trigger antivirus false positives. Publishing the source and building releases from GitHub Actions lets anyone verify the .exe.
- The app never needs admin rights, network access, or your Roblox login.

## App layout

The main window is about 1100 × 720 px with a left sidebar of pages, a top status bar that is always visible, and an ocean theme by default. See the mockup in docs/mockup/.

**Ocean theme (underwater glass):** a sunlit underwater scene fills the whole window: light from the surface, light rays, distant fish, rising bubbles and a soft seabed with kelp and coral. The sidebar, top bar and every card are frosted glass that shows a blurred view of the scene behind it, with soft white borders. Cyan (#5FE3F5) is the accent for Start, charts and highlights, with a glow; coral (#FF9F6B) is for Stop and failures. The dashboard has a progress ring, glowing line and bar charts, and a stat strip with round icon badges. Headings use Fredoka SemiBold, a rounded font; body text uses Inter. Everything is painted in code: no image files and no Fisch art or logos.

**Themes and liquid glass (v0.3):** six themes, each a palette plus a background painter in `ui/backgrounds.py`: Deep sea and Shallow water (the ocean scene above), Aurora, Sunset pier, Glowing abyss and Pearl. Panels use Apple-style liquid glass: the blurred, slightly more colorful background, a sharper rim that magnifies the background a little (like light bending through thick glass), a bright edge that catches light on the top-left and bottom-right corners, an inner top highlight and a soft glare. Buttons are glass pills with a bright top edge. Users can set their own accent color and background picture, and tune blur, tint and darkening.

The sea life is drawn as simple vector shapes kept behind the content at reduced opacity, so text and controls stay readable. A "Reduce decorations" toggle in General hides it, and if the fish and seaweed are animated later, they pause while the macro is running to save CPU for detection.

| Token | Color | Used for |
| --- | --- | --- |
| Abyss | #041A2E | Window background |
| Deep water | #06243D | Top bar, page background |
| Reef panel | #0A3355 | Cards |
| Current | #145079 | Borders |
| Seafoam | #4FE3C8 | Start, active nav, charts |
| Coral | #FF9F6B | Stop, failed catches, coral |
| Sand | #B8925A | Seabed |
| Kelp | #2F9E6E | Seaweed |
| Sun fish | #FFD166 | Fish, starfish |
| Foam text | #E8F7FF | Main text |
| Mist text | #9CC7E0 | Labels |

**Always visible (top bar):** Start/Stop button, Pause, current state chip (Idle, Casting, Waiting, Shaking, Reeling, Caught, Failed), session timer, and the active profile name.

| Page | What it shows | Main controls |
| --- | --- | --- |
| Dashboard | Catches, success rate, catches per hour, average reel time, current streak; a catches-over-time line chart; a success/fail donut; recent catches table; live log | Start/Stop, Reset session stats |
| Fishing | Casting, shake and reel settings | Sliders and number fields with a reset-to-default button on each |
| Detection | Live preview of the captured region with detection boxes drawn on top | Region picker (drag a box over Roblox), resolution preset or custom size, display scaling, color pickers, tolerance sliders, Test detection |
| Safety | Failsafes and limits | Toggles and limits, emergency stop key |
| Hotkeys | All keybinds in one list | Click a row, press the new key |
| Profiles | Saved presets (e.g. per rod) | New, duplicate, rename, delete, import/export, open settings file |
| History | All past sessions with totals, filterable by date and profile | Export CSV, clear history |
| Modules | Placeholder cards for Auto Appraise, Auto Sell, Discord Alerts marked Coming soon | None in version 1 |
| About | Version, license, link to the repo, the ban-risk notice | Check for updates (opens the GitHub releases page) |

**Window modes:** the app works at any size, so it can fill the screen or sit in a corner next to Roblox. One button in the top bar cycles the modes, and the app remembers the last size and position.

| Mode | Size | Layout |
| --- | --- | --- |
| Full screen | Maximized | Full dashboard: sidebar, charts, log side by side |
| Windowed | Freely resizable, minimum 380 × 520 | Same pages; below 900 px wide the sidebar becomes an icon rail and dashboard cards stack in one column |
| Compact corner | About 360 × 520, snapped to a chosen corner, always on top | Start/Stop, state, timer, 4 key stats, a mini catch chart, last 3 log lines, and a button back to the full window |

Roblox itself can run full screen or windowed. Detection finds the Roblox window by its title and measures the capture region relative to that window, so it keeps working if Roblox is moved or resized. The macro never captures its own window, even when it overlaps the game.

**First-run wizard:** three steps on first launch: pick resolution preset, drag the capture region over Roblox, run Test detection. Settings save only after the test passes or the user skips it.

## Settings reference

There are 52 settings in 9 groups (the live list is `fisch_macro/settings/descriptions.json`), and each one has a plain-language description written for players, not programmers. Defaults are starting guesses to tune once detection is tested in game. Times are in milliseconds (ms) unless noted; 1000 ms is 1 second.

**How descriptions show in the app**

- A one-line summary sits under every setting in smaller gray text, always visible.
- An info icon next to the name opens the full description on hover or click, including tips such as "raise this if...".
- A "Reset" link appears next to any setting that differs from its default.
- The same descriptions are written as comments above each line in `settings.toml`, so hand editors see them too.
- Descriptions live in one file (`descriptions.json`) so they stay in sync between the app, the settings file and the README, and can be translated later.

### General

| Setting | Default | Options | What it does |
| --- | --- | --- | --- |
| Theme | Deep sea | Deep sea, Shallow water, Aurora, Sunset pier, Glowing abyss, Pearl | Changes the background picture and colors. Also picked from clickable previews at the top of Settings > Look. |
| Accent color | Theme's own | Any color | Color of Start, highlights and charts. |
| Background picture | None | PNG, JPG, WEBP, BMP on this PC | Your own picture behind the glass instead of the painted scene. |
| Darken background | 0% | 0–80% | Darkens the background so text reads better. |
| Glass style | Liquid glass | Liquid, Frosted | Liquid has bright, light-bending edges; frosted is flatter. |
| Glass blur | 26 px | 0–60 px | How blurry the background is through the glass. |
| Glass tint | 100% | 0–250% | How milky the glass is. |
| Reduce decorations | Off | On / Off | Hides the seabed, fish and bubbles for a plainer look. Turn on if the art is distracting or the app feels slow. |
| Always on top | Off | On / Off | Keeps the macro window above Roblox and other windows so you can always see it. |
| Switch to compact corner when started | On | On / Off | When you press Start, the window shrinks to the small corner view so it does not cover the game. It expands again when you stop. |
| Log level | Info | Debug, Info, Warning | How much detail the live log shows. Info shows each cast and catch. Debug shows every detection step and is useful when reporting a bug. Warning shows only problems. |

### Window

| Setting | Default | Options | What it does |
| --- | --- | --- | --- |
| Window mode | Windowed | Full screen, Windowed, Compact corner | Full screen fills your monitor with the full dashboard. Windowed lets you drag and resize the app freely. Compact corner is a small always-on-top panel pinned to a corner. |
| Snap corner | Top right | Top left, Top right, Bottom left, Bottom right, Free | Which corner of the screen the compact view sticks to. Pick the corner where Roblox shows the least important UI. Free lets you drag it anywhere. |
| Window opacity | 100% | 40–100% | How see-through the macro window is. Lower it to see the game behind the compact view. |
| Remember size and position | On | On / Off | Reopens the app at the same size, place and mode you left it in. |

### Rod and enchants

Added during the build: pick the equipped rod, its enchant and secondary enchant (or a Sovereign enchant with up to three affixes), and the macro tunes the casting, shake and reel settings to the combined stats. Data and rules: [`docs/rods.md`](rods.md).

| Setting | Default | Options | What it does |
| --- | --- | --- | --- |
| Rod | Flimsy Rod | Every rod in `rods.json` | The fishing rod you have equipped in game. |
| Enchant | None | Every primary enchant | The main enchant on your rod. |
| Secondary enchant | None | Cosmic and secondary event or quest enchants | A secondary enchant, if the rod has one. Hidden for a Sovereign enchant, which takes both slots. |
| Twisted / Quest / Limited pillar affix | None | That pillar's affixes | Only with a Sovereign enchant: up to one affix per pillar. |
| Tune settings to rod | On | On / Off | Updates casting, shake and reel settings when you change rod or enchant. |

### Casting

| Setting | Default | Range | What it does |
| --- | --- | --- | --- |
| Cast hold time | 900 ms | 100–3000 | How long the macro holds the mouse button to charge a cast. Longer holds throw farther. Raise it if your casts land short; lower it if the power bar overshoots. |
| Random cast jitter | 100 ms | 0–500 | Adds a small random amount (up to this value, plus or minus) to each timing so every cast is slightly different instead of perfectly identical. |
| Delay before cast | 1500 ms | 0–10000 | Pause between finishing one catch and starting the next cast. Gives the game time to show the catch popup and reset your rod. Raise it if casts start too early and fail. |
| Max wait for bite | 60 s | 10–300 | If no bite or shake prompt appears in this time, the macro reels in and casts again. Prevents getting stuck on a bad cast. |

### Shake

| Setting | Default | Options or range | What it does |
| --- | --- | --- | --- |
| Shake mode | Click | Click, Navigation | How the macro answers shake prompts. Click moves the mouse to each shake button and clicks it. Navigation just presses Enter, which presses the shake button in the game (no UI navigation needed), avoids moving your mouse and is often faster. |
| Scan interval | 50 ms | 10–500 | How often the macro looks for a new shake button. Lower is quicker to react but uses more CPU. |
| Click delay | 30 ms | 0–500 | Short wait after finding a shake button before clicking it. Raise it if clicks land before the button is ready. |
| Shake timeout | 15 s | 3–60 | If shaking has not finished in this time, the macro gives up on this fish and recasts. |

### Reel

| Setting | Default | Options or range | What it does |
| --- | --- | --- | --- |
| Controller | Proportional | Simple, Proportional, PD | How the macro steers your bar in the reel minigame. Simple just holds when the fish is to the right and releases when it is to the left. Proportional holds longer the farther away the fish is, which is smoother. PD also predicts where the fish is heading and works best on fast, jumpy fish. |
| Sensitivity | 0.5 | 0.1–2.0 | How strongly the macro reacts when the fish moves. Raise it if your bar falls behind the fish; lower it if the bar overshoots and wobbles. |
| Prediction / damping | 0.2 | 0–1.0 | PD only. How much the macro looks ahead at the fish's movement. Higher values handle erratic fish better but can overcorrect on slow ones. |
| Dead zone | 8 px | 0–50 | If the fish is within this many pixels of the bar's center, the macro does nothing. Stops tiny jittery corrections. |
| Reel timeout | 45 s | 10–180 | If the reel minigame lasts longer than this, the macro assumes something went wrong and stops reeling. |

### Detection

| Setting | Default | Options or range | What it does |
| --- | --- | --- | --- |
| Resolution preset | 1920×1080 | Common sizes or Custom | Tells the macro your screen size so it knows roughly where the game's UI appears. Pick the one that matches your monitor. |
| Capture region | From preset | x, y, width, height | The exact area of the screen the macro watches. Use "Pick region on screen" and drag a box over the shake and reel area. Smaller regions are faster. |
| Shake button color | From preset | Color picker | The color the macro looks for to find shake buttons. Only change it if a game update or a rod skin changes the button's look. |
| Reel bar color | From preset | Color picker | The color of your bar in the reel minigame. |
| Fish marker color | From preset | Color picker | The color of the fish icon the bar has to follow. |
| Color tolerance | 20 | 0–100 | How close a pixel must be to the chosen color to count. Raise it if detection misses things in different lighting; lower it if it detects wrong objects. |
| Capture rate | 60 fps | 15–144 | How many times per second the macro takes a screenshot. Higher reacts faster in the reel game but uses more CPU. |
| Save debug screenshots on failure | Off | On / Off | Saves a picture of the capture region whenever a catch fails, to help you or others fix detection. Saved only on your PC. |

### Safety

| Setting | Default | Range | What it does |
| --- | --- | --- | --- |
| Stop if Roblox loses focus | On | On / Off | Pauses the macro when you click away from Roblox, so it never clicks into another window like Discord or your browser. |
| Stop after minutes | 0 (off) | 0–1440 | Stops the macro automatically after this many minutes. 0 means no limit. |
| Stop after catches | 0 (off) | 0–10000 | Stops after catching this many fish. Useful before your inventory fills up. 0 means no limit. |
| Stop after failed catches in a row | 5 | 0–50 | Stops if this many fish escape in a row, which usually means detection is broken or the game changed. |
| Stop if nothing detected | 120 s | 30–600 | Stops if the macro sees no cast, shake or reel activity for this long, for example after a disconnect or death. |
| Random breaks | Off | Every X–Y min for A–B s | Takes short pauses at random intervals during long sessions. |

### Hotkeys

| Setting | Default | What it does |
| --- | --- | --- |
| Start / Stop | F6 | Starts the macro, or stops it and resets to idle. Works even while Roblox is focused. |
| Pause / Resume | F7 | Freezes the macro where it is without losing session stats. |
| Emergency stop | F8 | Instantly stops everything and releases any held mouse button or key. Use if something goes wrong. |
| Cycle window mode | F9 | Switches between full screen, windowed and compact corner. |

## Settings file

Settings live in `%APPDATA%\FischyMacro\settings.toml`, outside the install folder, so updates never overwrite them and nothing personal ends up in the repo.

- The repo ships `docs/default_settings.toml` with every setting and a comment explaining it. On first run the app copies it to AppData.
- Each profile is a `[profiles.<name>]` table in the same file; the active profile is `active_profile = "Default"` at the top.
- The app watches the file: hand edits are picked up when the macro is stopped. If the file has an error, the app shows the line number and falls back to the last good settings instead of crashing.
- Saving from the app keeps the user's comments and ordering (tomlkit preserves them).
- Stats and history go in a separate `history.db` (SQLite) in the same folder, so the settings file stays short.
- Profiles > Open settings file opens it in Notepad; Profiles > Open data folder opens the folder.

```toml
active_profile = "Default"

[profiles.Default.casting]
hold_ms = 900        # how long to hold click when casting
jitter_ms = 100      # random +/- added to each timing

[profiles.Default.reel]
controller = "proportional"  # simple | proportional | pd
sensitivity = 0.5

[hotkeys]
start_stop = "F6"
emergency_stop = "F8"
```

## Open source and privacy

The repo contains no personal data, and the app collects none: no telemetry, no accounts, no network calls in version 1.

- No usernames, Roblox IDs, file paths, screenshots of your screen, or webhook URLs are committed. User data lives only in `%APPDATA%\FischyMacro`.
- `.gitignore` excludes `settings.toml`, `history.db`, `debug_screenshots/`, `.env`, and build output.
- Example screenshots in the README are taken on a clean test account with names cropped.
- The future Discord webhook URL is stored only in the local settings file, masked in the UI, and never written to logs.
- Debug screenshots are off by default and saved only locally.
- Commits use a GitHub no-reply email so your personal address is not in the git history.
- License: MIT is the simplest choice and compatible with PySide6 (LGPL) when distributed as a normal .exe.

## Roadmap and open questions

Version 1 is the fishing loop; later modules are listed under Settings > About and reuse the same detection and safety settings.

1. Version 1: fishing loop, dashboard, settings, profiles, history.
2. Auto Appraise: settings for which rarities or mutations to stop on, max coins to spend.
3. Auto Sell: sell every N catches or when the inventory is full, with a keep list.
4. Discord alerts: webhook for rare catches, session summaries, and stops caused by failsafes.

**Open questions**

- [x] Resolution: 1920×1080 is the default. Users pick another preset or type a custom size, plus Windows display scaling, under Detection. All positions are written for 1920×1080 and scaled (`fisch_macro/core/screen.py`).
- [ ] Theme: deep sea only, or also a lighter shallow-water version?
- [ ] Should the window switch to compact corner automatically when started, or only on a hotkey?
- [ ] Which stats matter most to you on the Dashboard (e.g. fish by rarity, money earned)? Money and rarity need extra screen reading.
- [ ] App name for the window title and repo.

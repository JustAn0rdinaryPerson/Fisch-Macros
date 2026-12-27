# Parallax

A free Windows app that automates the fishing loop in the Roblox game Fisch (cast, shake, reel) by reading the screen and sending mouse and keyboard input, with a full stats dashboard.

> **Ban risk:** Roblox's Terms of Use prohibit automation. Any account that runs a macro risks a ban. Use it at your own risk.

![Home](docs/screenshots/home.jpg)

## Install

1. Download **[FischyMacro-Setup.exe](https://github.com/JustAn0rdinaryPerson/Fisch-Macros/releases/latest/download/FischyMacro-Setup.exe)** (always the newest version).
2. Run it. Windows may show "Windows protected your PC" because the app is not code-signed: click **More info**, then **Run anyway**.
3. Pick where to install it. No admin rights needed.

**Updates:** the app checks for a newer version when you open it, and installs it with one click. Your settings, profiles and history stay where they are (`%APPDATA%\FischyMacro`). You can turn the check off in **Settings**.

**Uninstall:** use **Settings > Apps** in Windows.

Setting up Discord posts: [`docs/discord-bot.md`](docs/discord-bot.md).

## Safety and privacy

- The app only looks at pixels and presses inputs, and only while Roblox is the focused window. It never reads or edits Roblox memory, injects code, needs admin rights, or asks for your Roblox login.
- No telemetry and no accounts. Settings and stats stay on your PC.
- Every update is signed. The app refuses any update that isn't signed with the project's key, and downloads only from GitHub over HTTPS.
- Only download Parallax from this page.

## License

Parallax is free to use but is not open source: see [LICENSE](LICENSE). This page holds only the finished app, not its source code. Versions published before the license changed stay under the MIT license.

Fisch data comes from the official [Fisch Wiki](https://fischipedia.org) (CC BY-SA). The licenses of everything else Parallax is built with are installed with the app. Not affiliated with Roblox or the makers of Fisch.

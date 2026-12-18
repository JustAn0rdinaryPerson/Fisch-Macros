"""Health check: tests setup, cast, shake and reel detection, and explains problems in plain words.

Two parts:
- `setup_checks` looks at the settings and the Roblox window right away (no pictures needed).
- `Watch` takes pictures of the area the macro watches for a short while, as you cast, shake and
  reel one fish yourself, and notes which parts of fishing it could see. It only looks: it never
  clicks or presses anything, and keeps no pictures.

Every finding is a `Finding` with a level (ok, warn, fail, info), a short title and a plain
explanation of what to do about it.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from fisch_macro.core import robloxcfg, screen, vision, win32

OK, WARN, FAIL, INFO = "ok", "warn", "fail", "info"
WATCH_S = 30.0
WATCH_FPS = 8


@dataclass
class Finding:
    level: str
    title: str
    detail: str = ""


# ------------------------------------------------------------------ setup
def setup_checks(get: Callable[[str], object], *, calibrated: bool, preset_pending: bool = False,
                 hotkeys_ok: bool = True, demo: bool = False,
                 roblox=None, rect=None) -> list[Finding]:
    """Checks that need no pictures. roblox/rect: the Roblox window and its game area (looked up
    when left out; tests pass them in)."""
    out: list[Finding] = []
    if roblox is None:
        roblox = win32.find_roblox()
    if rect is None and roblox:
        rect = win32.client_rect(roblox)
    if demo:
        out.append(Finding(WARN, "Fishing mode is Demo",
                           "Demo makes up catches and never touches the game. Switch Fishing mode to Real fishing "
                           "in General settings to fish for real."))
    if not roblox:
        out.append(Finding(FAIL, "Roblox isn't open",
                           "Open Roblox and join Fisch, then run the check again. The macro only works while the "
                           "Roblox window is open."))
    elif rect is None:
        out.append(Finding(WARN, "Roblox is minimized",
                           "Bring the Roblox window back on screen: the macro can't see a minimized game."))
    else:
        w, h = screen.screen_size(get)
        rw, rh = rect[2], rect[3]
        follow = bool(get("detection.follow_window"))
        if not follow and (abs(rw - w) > 40 or abs(rh - h) > 80):
            out.append(Finding(WARN, "Roblox's size doesn't match the Resolution preset",
                               f"Roblox shows the game at {rw} × {rh}, but Resolution preset is {w} × {h}. Pick "
                               "the matching preset on the Detection page, or turn on Follow the Roblox window, "
                               "or play Roblox in full screen (F11)."))
        else:
            out.append(Finding(OK, "Roblox found", f"The game area is {rw} × {rh}."))
    if not str(get("rod.name") or "").strip():
        out.append(Finding(WARN, "No rod picked",
                           "Pick the rod you use on the Fishing page, so the macro uses the right settings for it."))
    if preset_pending:
        out.append(Finding(INFO, "This rod runs on a preset",
                           "Press Quick check on the Fishing page once: it catches a few fish in a row to make sure "
                           "the preset works on your screen."))
    elif not calibrated:
        out.append(Finding(WARN, "This rod isn't calibrated",
                           "Press Calibrate on the Fishing page. The macro learns how this rod's reel looks and "
                           "reels much better afterwards."))
    else:
        out.append(Finding(OK, "Rod calibrated"))
    if not hotkeys_ok:
        out.append(Finding(WARN, "Hotkeys only work while this app is focused",
                           "Global hotkeys need Windows. Use the Start button in the app instead."))
    rr = list(get("detection.reel_region") or [0, 0, 0, 0])
    if any(rr) and rr[3] > 2 * vision.TRACK_MAX_H * (screen.screen_size(get)[1] / screen.BASE_H):
        out.append(Finding(WARN, "The Reel bar area looks too tall",
                           "It is taller than any reel, so the macro ignores it. Clear it on the Detection page, "
                           "or outline the reel again with Freeze screen (F10)."))
    return out


# ------------------------------------------------------------------ game settings
# Fisch's own settings live on Roblox's servers, so they can't be read: these are listed for you to
# check by hand. They are the usual reasons other macros' guides give for a run going wrong.
FISCH_CHECKLIST = (
    ("Camera mode on", "Press the camera button at the top right in Fisch. It hides the buttons a click could "
     "open by mistake (shop, backpack, menus)."),
    ("Higher brightness and Higher saturation off", "In Fisch's settings. They change the colors of the reel and "
     "the shake button."),
    ("Wind shake off", "In Fisch's settings. It makes the reel bar wobble, which reads as the fish moving."),
    ("Hold your rod", "Your rod should be in your hand (not bait or another item) and you should stand at the "
     "water's edge where a cast lands in water."),
)


def game_checks(get: Callable[[str], object], cfg: dict | None | bool = False) -> list[Finding]:
    """Checks Roblox's own settings file (only read, never changed). cfg: the file's values, None when
    it couldn't be read; read from disk when left out (tests pass it in)."""
    if cfg is False:
        cfg = robloxcfg.read()
    nav = robloxcfg.flag(cfg, robloxcfg.UI_NAVIGATION)
    mode = str(get("shake.mode") or "click")
    out: list[Finding] = []
    if cfg is None:
        out.append(Finding(INFO, "Couldn't read Roblox's settings",
                           "That's fine: the macro just can't check the UI Navigation Toggle for you. Make sure "
                           "it's on in Roblox (Esc > Settings) if you use Navigation shake."))
    elif nav is False and mode == "navigation":
        out.append(Finding(FAIL, "Roblox's UI Navigation Toggle is off",
                           "Navigation shake needs it. In Roblox press Esc, open Settings and turn on UI Navigation "
                           "Toggle (its key is backslash \\), or set Shake mode to Click on the Fishing page."))
    elif nav is False:
        out.append(Finding(WARN, "Roblox's UI Navigation Toggle is off",
                           "Clicking shake works without it, but the keyboard backup (used when a shake button "
                           "can't be seen) needs it. Turn it on in Roblox: Esc > Settings > UI Navigation Toggle."))
    elif nav is True:
        out.append(Finding(OK, "Roblox's UI Navigation Toggle is on"))
    return out


def fisch_checklist() -> list[Finding]:
    return [Finding(INFO, title, detail) for title, detail in FISCH_CHECKLIST]


def start_problems(get: Callable[[str], object], *, roblox=None, cfg: dict | None | bool = False) -> list[Finding]:
    """What must be fixed before real fishing can start (only FAIL findings). Things the macro can
    wait out or work around (a minimized window, a size mismatch) don't stop it."""
    out: list[Finding] = []
    if roblox is None:
        roblox = win32.find_roblox()
    if not roblox:
        out.append(Finding(FAIL, "Roblox isn't open",
                           "Open Roblox and join Fisch first. The macro only works while the Roblox window is open."))
    out += [f for f in game_checks(get, cfg) if f.level == FAIL]
    return out


# ------------------------------------------------------------------ watching
@dataclass
class Seen:
    frames: int = 0
    power_bar: int = 0
    power_green: int = 0
    shake: int = 0
    track: int = 0
    bar: int = 0
    fish: int = 0
    inside: int = 0
    errors: list = field(default_factory=list)

    def add(self, img, get: Callable[[str], object], scale: float) -> None:
        tol = int(get("detection.color_tolerance"))
        self.frames += 1
        pb = vision.find_power_bar(img, str(get("casting.perfect_color")), tol, scale)
        if pb is not None:
            self.power_bar += 1
            self.power_green += bool(pb.green)
        if vision.find_shake_buttons(img, str(get("detection.shake_button_color")), tol, scale):
            self.shake += 1
        reel = vision.find_reel(img, str(get("detection.fish_line_color")), tol, scale)
        if reel is not None:
            self.track += 1
            if reel.fish_x is not None:
                self.fish += 1
            if reel.bar_found:
                self.bar += 1
                self.inside += bool(reel.fish_inside)


def explain(seen: Seen) -> list[Finding]:
    """Plain-language results of a watch."""
    out: list[Finding] = []
    if seen.errors:
        out.append(Finding(FAIL, "Couldn't take pictures of the screen", seen.errors[0]))
        return out
    if seen.frames == 0:
        out.append(Finding(FAIL, "No pictures taken", "The check stopped before it could look at the screen."))
        return out
    if seen.power_bar:
        if seen.power_green:
            out.append(Finding(OK, "Cast: power bar and Perfect zone seen"))
        else:
            out.append(Finding(WARN, "Cast: power bar seen, but never its green Perfect flash",
                               "Hold the cast until the bar flashes green. If it did flash, pick the green with the "
                               "eyedropper in Freeze screen (F10) to set Perfect cast color."))
    else:
        out.append(Finding(WARN, "Cast: power bar not seen",
                           "Did you cast while it watched? If you did, check the Resolution preset, and that your "
                           "character is in the middle of the screen (the bar shows next to it)."))
    if seen.shake:
        out.append(Finding(OK, "Shake: buttons seen", f"In {seen.shake} pictures."))
    else:
        out.append(Finding(WARN, "Shake: no shake buttons seen",
                           "Some rods skip shaking; then this is fine. Otherwise pick the button's color with the "
                           "eyedropper in Freeze screen (F10), or raise Color tolerance on the Detection page."))
    if not seen.track:
        out.append(Finding(WARN, "Reel: the reel minigame wasn't seen",
                           "Did a fish bite while it watched? If the reel showed, check the Resolution preset and "
                           "the area the macro watches (Detection page)."))
    else:
        bar = seen.bar / seen.track
        fish = seen.fish / seen.track
        if bar >= 0.8 and fish >= 0.8:
            out.append(Finding(OK, "Reel: track, bar and fish all read",
                               f"Bar found in {bar * 100:.0f}% and fish in {fish * 100:.0f}% of reel pictures."))
        else:
            parts = []
            if fish < 0.8:
                parts.append(f"the fish line in only {fish * 100:.0f}% of reel pictures (pick its color with the "
                             "eyedropper in Freeze screen, F10)")
            if bar < 0.8:
                parts.append(f"your bar in only {bar * 100:.0f}% (calibrating the rod teaches the macro its bar)")
            out.append(Finding(WARN, "Reel: seen, but not read well", "It found " + " and ".join(parts) + "."))
    return out


class Watch:
    """Takes pictures for a while on a background thread, then calls on_done(findings)."""

    def __init__(self, get: Callable[[str], object], on_done: Callable[[list[Finding]], None],
                 on_tick: Callable[[float], None] | None = None, seconds: float = WATCH_S,
                 grab: Callable[[], tuple] | None = None):
        self.get = get
        self.on_done = on_done
        self.on_tick = on_tick or (lambda left: None)
        self.seconds = seconds
        self.grab = grab                 # () -> (img, scale); a real screen grab when left out
        self.seen = Seen()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="health-check", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def join(self, timeout: float | None = None) -> None:
        self._thread.join(timeout)

    def _run(self) -> None:
        grabber = None
        grab = self.grab
        try:
            if grab is None:
                from fisch_macro.core.capture import Grabber, watch_region
                grabber = Grabber()

                def grab():
                    region, scale = watch_region(self.get)
                    return grabber.grab(region), scale
            end = time.monotonic() + self.seconds
            while not self._stop.is_set() and time.monotonic() < end:
                t0 = time.monotonic()
                img, scale = grab()
                self.seen.add(img, self.get, scale)
                self.on_tick(max(0.0, end - time.monotonic()))
                time.sleep(max(0.0, 1 / WATCH_FPS - (time.monotonic() - t0)))
        except Exception as exc:  # report capture problems instead of crashing
            self.seen.errors.append(f"{exc.__class__.__name__}: {exc}")
        finally:
            if grabber is not None:
                grabber.close()
        self.on_done(explain(self.seen))

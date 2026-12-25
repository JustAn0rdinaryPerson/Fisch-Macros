"""Puts the Roblox camera in the same spot every time the macro starts.

The power bar next to your character is drawn in the game world, so it gets bigger or smaller and moves on
screen when the camera zooms or tilts. The learned bar size and spot only stay right if the camera is the
same as when they were learned. Roblox has no way to set the camera directly, so this uses two limits the
camera always stops at:

1. Zoom: scroll in until the camera can't go closer (first person), then scroll out a set number of notches.
   Every notch from the closest point lands on the same distance.
2. Tilt: hold the right mouse button and move the mouse far down, until the camera is looking down from
   above as far as it goes, then move back up a set amount.

Turning left or right (yaw) has no limit to push against, so it is left as it is. It doesn't change the size
of anything on screen.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Callable

import cv2
import numpy as np

log = logging.getLogger("fisch_macro")

ZOOM_IN_NOTCHES = 30          # more than enough to reach first person from Roblox's furthest zoom
TILT_LIMIT_PX = 3000          # more than enough mouse travel to reach the camera's tilt limit
NOTCH_GAP_S = 0.025
SETTLE_S = 0.35               # the camera eases into place after zooming


@dataclass(frozen=True)
class CameraPlan:
    zoom_out: int             # notches out from first person
    tilt_px: int              # mouse travel up from looking straight down

    @classmethod
    def from_settings(cls, get: Callable[[str, str, object], object]) -> "CameraPlan":
        return cls(int(get("casting", "camera_zoom_notches", 6) or 0),
                   int(get("casting", "camera_tilt_px", 100) or 0))


def reset(inp, plan: CameraPlan, center: tuple[int, int], sleep: Callable[[float], None] = time.sleep,
          over_roblox: Callable[[int, int], bool] | None = None) -> bool:
    """Runs the camera reset with `inp` (a win32.Input). `center` is the middle of the Roblox window.

    Returns False (and does nothing more) if an input was refused, or if the point isn't over Roblox: the
    mouse wheel goes to the window under the cursor, which could be the macro's own window.
    """
    x, y = center
    if not inp.point_at(x, y):
        return False
    sleep(0.05)
    if over_roblox is not None and not over_roblox(x, y):
        log.warning("Camera reset skipped: the middle of the Roblox window is covered by another window")
        return False
    for _ in range(ZOOM_IN_NOTCHES):
        if not inp.scroll(1):
            return False
        sleep(NOTCH_GAP_S)
    sleep(SETTLE_S)
    for _ in range(max(0, plan.zoom_out)):
        if not inp.scroll(-1):
            return False
        sleep(NOTCH_GAP_S * 2)
    sleep(SETTLE_S)
    # Moving the mouse down while turning the camera makes it look further down, from above.
    if not inp.right_drag(0, TILT_LIMIT_PX):
        return False
    sleep(0.1)
    if plan.tilt_px > 0 and not inp.right_drag(0, -plan.tilt_px):
        return False
    sleep(0.1)
    log.info("Camera reset: zoomed %d notches out from first person, tilted %d px up from the top", plan.zoom_out,
             plan.tilt_px)
    return True


# ---------------------------------------------------------------- turning back
# The compass at the top of the game (N, NE, E ...) slides sideways as the camera turns. A small picture of it
# from before a turn says which way the camera looked; afterwards the camera is turned until it looks the same.
COMPASS = (-118, 2, 236, 20)          # x from the window's middle, y, width, height on a 1080 high window
LETTERS = (4, 15)                     # the rows of it the letters are on
MARKER = (111, 125, 11)               # the fixed marker in the middle, which doesn't slide: columns, first row
COMPASS_PX_PER_PX = 0.64              # how far the compass slides per pixel of mouse: a first guess, then measured
HALF_TURN_PX = 468                    # half a turn at Roblox's normal camera sensitivity
SEARCH_PX = 90                        # one step of looking around, less than between two compass points
SAME = 0.78                           # how alike two compass pictures have to be: 0.79 to 0.95 when they are, up to
                                      # 0.76 a quarter turn off, 0.35 half a turn off
LOOKS = 6                             # readings of the compass before it counts as looking another way
LOOK_GAP_S = 0.15
CLOSE_PX = 2.0                        # near enough: a bit over 1 degree


def compass_area(rect: tuple[int, int, int, int]) -> list[int]:
    """Where the compass is on screen, for a Roblox window at x, y, width, height."""
    x, y, w, h = rect
    s = h / 1080
    cx, cy, cw, ch = COMPASS
    return [round(x + w / 2 + cx * s), round(y + cy * s), round(cw * s), round(ch * s)]


def compass_look(img: np.ndarray) -> np.ndarray | None:
    """The compass's letters from a picture of compass_area(), without the scene behind them. None if there
    are no letters to go by."""
    if img.shape[0] != COMPASS[3] or img.shape[1] != COMPASS[2]:
        img = cv2.resize(img, (COMPASS[2], COMPASS[3]), interpolation=cv2.INTER_AREA)
    v = img.max(axis=2)                       # N is gold, the others white: both bright in at least one color
    thin = cv2.morphologyEx(v, cv2.MORPH_TOPHAT, np.ones((7, 7), np.uint8))       # thin bright strokes only
    out = np.clip(thin.astype(np.float32) - 25, 0, 60)
    out[MARKER[2]:, MARKER[0]:MARKER[1]] = 0
    out = out[LETTERS[0]:LETTERS[1]]
    return out if int((out > 15).sum()) >= 40 else None


def compass_shift(before: np.ndarray, now: np.ndarray, reach: int = 95) -> tuple[float, float]:
    """(how alike, how far `now` has slid to the right of `before`): 1 is the same, about 0 has nothing in common."""
    w = before.shape[1]
    best, at = -1.0, 0
    for s in range(-reach, reach + 1):
        a = before[:, max(0, -s): w - max(0, s)]
        b = now[:, max(0, s): w - max(0, -s)]
        a, b = a - a.mean(), b - b.mean()
        n = float(np.sqrt((a * a).sum() * (b * b).sum()))
        c = float((a * b).sum()) / n if n > 1e3 else 0.0
        if c > best:
            best, at = c, s
    return best, float(at)


def turn_back(inp, before: np.ndarray | None, look: Callable[[], np.ndarray | None],
              sleep: Callable[[float], None] = time.sleep) -> bool | None:
    """Turns the camera sideways until the compass looks like `before` again. `look` returns the compass now.

    The nuke minigame turns the camera half way round, so that is tried first unless the camera already looks
    the right way. How far a turn goes depends on the camera sensitivity set in Roblox, so what the compass
    shows decides, not the mouse distance. True: it looks the same way again. None: turned half way round
    without a compass to check it by. False: not found, or an input was refused. The camera is then turned
    back to where it was at the start, and it isn't turned at all while the compass can't be seen.
    """
    turned = 0
    seen = False                              # the compass could be read at the last check

    def off() -> float | None:
        # Water, fish and sparkles behind the letters can spoil one reading, so it takes the best of a few.
        nonlocal seen
        seen = False
        for i in range(LOOKS):
            if i:
                sleep(LOOK_GAP_S)
            now = look()
            if now is None:
                continue
            seen = True
            alike, shift = compass_shift(before, now)
            if alike >= SAME:
                return shift
        return None

    def turn(px: float) -> bool:
        nonlocal turned
        px = int(round(px))
        ok = inp.right_drag(px, 0)
        if ok:
            turned += px
        sleep(SETTLE_S)
        return ok

    def undo() -> bool:
        if turned:
            turn(-turned)
        return False

    if before is None:
        return None if turn(HALF_TURN_PX) else False
    at = off()
    if at is None:
        if not seen or not turn(HALF_TURN_PX):
            return False
        at = off()
    for _ in range(12):                       # a bit more than all the way round
        if at is not None:
            break
        if not seen or not turn(SEARCH_PX):
            return undo()
        at = off()
    if at is None:
        return undo()
    rate = COMPASS_PX_PER_PX
    for _ in range(8):
        if abs(at) <= CLOSE_PX:
            return True
        px = max(-120.0, min(120.0, -at / rate))
        if abs(px) < 1:
            return True
        if not turn(px):
            return False
        new = off()
        if new is None:                       # turned the wrong way, out of sight: go back and try the other
            if not turn(-px):
                return False
            rate, new = -rate, off()
            if new is None:
                return undo()
        elif abs(new - at) >= 2:
            slid = (new - at) / px            # this game's own sensitivity, and which way the compass slides
            rate = max(0.1, min(4.0, abs(slid))) * (1 if slid > 0 else -1)
        at = new
    return abs(at) <= 3 * CLOSE_PX

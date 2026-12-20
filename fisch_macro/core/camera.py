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

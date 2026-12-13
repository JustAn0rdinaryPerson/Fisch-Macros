"""Screen capture with mss, and working out which part of the screen to watch."""
from __future__ import annotations

from typing import Callable

import numpy as np

from fisch_macro.core import screen, win32


class Grabber:
    """Takes screenshots of a region. Create and use it on one thread (mss is not shared between threads)."""

    def __init__(self):
        import mss
        self._sct = mss.MSS()

    def grab(self, region: list[int] | tuple[int, int, int, int]) -> np.ndarray:
        x, y, w, h = (int(v) for v in region)
        shot = self._sct.grab({"left": x, "top": y, "width": max(1, w), "height": max(1, h)})
        return np.asarray(shot)[:, :, :3]   # BGRA -> BGR, no copy

    def close(self) -> None:
        self._sct.close()


def watch_region(get: Callable[[str], object]) -> tuple[list[int], float]:
    """The screen region to watch and the scale of things in it compared with 1920x1080.

    A region you picked is used exactly as drawn. Otherwise the default area is
    placed over the Roblox window when "Follow the Roblox window" is on and the
    window is found, or over the screen size from the resolution setting.
    """
    picked = list(get("detection.region"))
    size = screen.screen_size(get)
    if get("detection.follow_window"):
        hwnd = win32.foreground_roblox()
        rect = win32.client_rect(hwnd) if hwnd else None
        if rect:
            wx, wy, ww, wh = rect
            if any(picked):
                return picked, wh / screen.BASE_H
            x, y, w, h = screen.scale_region(screen.DEFAULT_REGION, (ww, wh))
            return [wx + x, wy + y, w, h], wh / screen.BASE_H
    if any(picked):
        return picked, size[1] / screen.BASE_H
    return screen.capture_region(get), size[1] / screen.BASE_H

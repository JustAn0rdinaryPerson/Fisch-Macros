"""Screen size and scaling.

Every screen position in the macro is written for a 1920 x 1080 screen and
scaled to the resolution chosen in Detection > Resolution preset.
"""
from __future__ import annotations

from typing import Callable

BASE_W, BASE_H = 1920, 1080

# The area watched by default: the whole game. Shake buttons can pop up
# anywhere on screen; the reel only needs the strip around its track, which
# the engine crops to once the reel is found.
DEFAULT_REGION = (0, 0, BASE_W, BASE_H)


def screen_size(get: Callable[[str], object]) -> tuple[int, int]:
    """The (width, height) chosen in settings. `get` is AppContext.get or SettingsStore.get."""
    preset = str(get("detection.resolution"))
    if preset == "custom":
        return int(get("detection.custom_width")), int(get("detection.custom_height"))
    try:
        w, h = preset.lower().split("x")
        return int(w), int(h)
    except ValueError:
        return BASE_W, BASE_H


def display_scale(get: Callable[[str], object]) -> float:
    try:
        return int(get("detection.display_scale")) / 100
    except (TypeError, ValueError):
        return 1.0


def scale_factors(size: tuple[int, int]) -> tuple[float, float]:
    return size[0] / BASE_W, size[1] / BASE_H


def scale_point(x: float, y: float, size: tuple[int, int]) -> tuple[int, int]:
    """Map a 1920x1080 point to the same spot on a screen of `size`."""
    sx, sy = scale_factors(size)
    return round(x * sx), round(y * sy)


def scale_region(region, size: tuple[int, int]) -> list[int]:
    """Map a 1920x1080 [x, y, w, h] region to a screen of `size`."""
    x, y, w, h = region
    sx, sy = scale_factors(size)
    return [round(x * sx), round(y * sy), round(w * sx), round(h * sy)]


def capture_region(get: Callable[[str], object]) -> list[int]:
    """The region the macro watches: the user's picked region, or the default scaled to their screen."""
    region = list(get("detection.region"))
    if any(region):
        return region
    return scale_region(DEFAULT_REGION, screen_size(get))

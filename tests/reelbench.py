"""A test bench of made-up rods: reels of many looks, drawn over many scenes, played out over time.

Each RodStyle draws its reel the way a rod might: a white bar that turns red off the fish, a rainbow
bar, a solid purple track with gold arrows, a bar that shrinks while failing, a pale pastel bar.
simulate() plays a reel: the fish wanders, the bar chases it with a lag (so it is sometimes off the
fish, which changes some bars' colors), and every frame comes with the true bar and fish positions.
Nothing here is game art: every look is drawn from scratch."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from tests import hardscenes
from tests.fakegame import FISH_LINE, dark_scene, scene

LEFT, RIGHT, TOP, H = 572, 1348, 909, 31
TW = RIGHT - LEFT


@dataclass
class RodStyle:
    name: str
    bar_w: float = 0.33               # share of the track
    track: str = "see_through"        # see_through, solid
    track_color: tuple = (40, 24, 30)
    on: tuple | str = (241, 241, 241)     # bar color with the fish inside
    off: tuple | str | None = None        # bar color with the fish outside (None: same)
    arrows: tuple | None = None           # color of arrows drawn inside the bar
    shrink_off: float = 1.0               # bar width multiplier while the fish is outside
    fish: tuple = FISH_LINE
    fish_w: int = 9
    fish_up: int = 14                     # how far the fish line sticks out above the track
    progress_fill: tuple = (255, 252, 255)
    paw: bool = False                     # a paw symbol at the bar's center
    head: bool = False                    # a cat head riding on top of the fish line
    pale_track: bool = False              # a pale track that lightens the scene


STYLES = [
    RodStyle("white_red", on=(241, 241, 241), off=(60, 60, 200)),
    RodStyle("white_orange_arrows", on=(241, 241, 241), off=(40, 140, 240), arrows=(135, 133, 132), bar_w=0.28),
    RodStyle("rainbow", on="rainbow", bar_w=0.45),
    RodStyle("solid_purple_gold", track="solid", on=(60, 30, 70), arrows=(60, 190, 230), bar_w=0.62,
             fish=(30, 20, 25), fish_w=7),
    RodStyle("shrinking", on="rainbow", off=(48, 50, 51), shrink_off=0.45, bar_w=0.52, fish=(170, 22, 90),
             fish_w=22, fish_up=60),
    RodStyle("pastel", on=(230, 200, 245), off=(200, 170, 240), fish=(205, 190, 245), bar_w=0.4),
    RodStyle("brown_glass", on=(55, 63, 94), off=(40, 45, 70), bar_w=0.3),
    RodStyle("yarn", on="pastel", pale_track=True, paw=True, head=True, fish=(170, 90, 220), fish_w=7,
             fish_up=20, bar_w=0.41),
]

SCENES = {
    "water": lambda seed: scene(),
    "cave": lambda seed: dark_scene(),
    "snow": hardscenes.snow,
    "lava": hardscenes.lava,
    "night": hardscenes.night,
    "busy": hardscenes.busy,
}


def _bar_pixels(style: RodStyle, color, w: int) -> np.ndarray:
    if color == "pastel":                 # pink -> light blue -> cream, like Nico's Yarncaster
        stops = np.array([(170, 160, 245), (240, 215, 175), (170, 225, 245)], np.float32)
        t = np.linspace(0, 2, w)
        i = np.minimum(t.astype(int), 1)
        cols = stops[i] + (stops[i + 1] - stops[i]) * (t - i)[:, None]
        return cols.astype(np.uint8)[None].repeat(H, axis=0)
    if color == "rainbow":
        cols = []
        for i in range(w):
            hue = int(95 - 65 * i / max(1, w))
            cols.append(cv2.cvtColor(np.uint8([[[hue, 150, 250]]]), cv2.COLOR_HSV2BGR)[0, 0])
        return np.array(cols, np.uint8)[None, :, :].repeat(H, axis=0)
    return np.full((H, w, 3), color, np.uint8)


def draw(bg: np.ndarray, style: RodStyle, bar_left: int, fish_x: int, progress: float = 0.3) -> tuple[np.ndarray, tuple[int, int]]:
    """One frame. Returns the picture and the bar's true (left, right)."""
    img = bg.copy()
    full_w = int(style.bar_w * TW)
    inside = bar_left <= fish_x <= bar_left + full_w
    w = full_w if inside else int(full_w * style.shrink_off)
    bar_left = max(LEFT, min(RIGHT - w, bar_left + (full_w - w) // 2))
    if style.track == "solid":
        img[TOP:TOP + H, LEFT:RIGHT] = style.track_color
    elif style.pale_track:
        roi = img[TOP:TOP + H, LEFT:RIGHT].astype(np.float32)
        img[TOP:TOP + H, LEFT:RIGHT] = (roi * 0.35 + np.array((215, 200, 225)) * 0.65).astype(np.uint8)
    else:
        roi = img[TOP:TOP + H, LEFT:RIGHT].astype(np.float32)
        img[TOP:TOP + H, LEFT:RIGHT] = (roi * 0.28 + 4).astype(np.uint8)
    color = style.on if inside or style.off is None else style.off
    img[TOP:TOP + H, bar_left:bar_left + w] = _bar_pixels(style, color, w)
    if style.arrows is not None:
        for cx in (bar_left + w // 4, bar_left + 3 * w // 4):
            pts = np.array([[cx - 6, TOP + 8], [cx + 6, TOP + H // 2], [cx - 6, TOP + H - 8]])
            cv2.fillConvexPoly(img, pts, style.arrows)
    if style.paw:
        cx, cy = bar_left + w // 2, TOP + H // 2 + 3
        cv2.circle(img, (cx, cy), 8, (250, 250, 255), -1)
        cv2.circle(img, (cx, cy), 8, (150, 130, 235), 1)
        for ox, oy in ((-9, -8), (-3, -12), (3, -12), (9, -8)):
            cv2.circle(img, (cx + ox, cy + oy), 3, (250, 250, 255), -1)
            cv2.circle(img, (cx + ox, cy + oy), 3, (150, 130, 235), 1)
    hw = style.fish_w // 2
    cv2.rectangle(img, (fish_x - hw, TOP - style.fish_up), (fish_x + hw, TOP + H + 13), style.fish, -1)
    if style.head:
        cy = TOP - style.fish_up - 14
        cv2.fillConvexPoly(img, np.array([[fish_x - 15, cy - 4], [fish_x - 12, cy - 20], [fish_x - 3, cy - 12]]), (190, 110, 235))
        cv2.fillConvexPoly(img, np.array([[fish_x + 15, cy - 4], [fish_x + 12, cy - 20], [fish_x + 3, cy - 12]]), (190, 110, 235))
        cv2.circle(img, (fish_x, cy), 15, (190, 110, 235), -1)
        cv2.ellipse(img, (fish_x, cy + 4), (6, 3), 0, 0, 180, (90, 40, 140), 2)
    py0, px0, px1 = TOP + H + 38, 763, 1168
    cv2.rectangle(img, (px0, py0), (px1, py0 + 7), (25, 22, 28), -1)
    if progress > 0:
        cv2.rectangle(img, (px0, py0), (px0 + int((px1 - px0) * progress), py0 + 7), style.progress_fill, -1)
    return img, (bar_left, bar_left + w)


def simulate(style: RodStyle, scene_name: str = "water", frames: int = 60, seed: int = 0):
    """Yields (frame, (bar left, bar right), fish x) for one reel."""
    rng = np.random.default_rng(seed)
    bg = SCENES[scene_name](seed)
    full_w = int(style.bar_w * TW)
    fish = float(rng.uniform(LEFT + 60, RIGHT - 60))
    bar = fish - full_w / 2
    phase, speed = rng.uniform(0, 6.28), rng.uniform(0.08, 0.2)
    for i in range(frames):
        fish = LEFT + 40 + (TW - 80) * (0.5 + 0.45 * np.sin(phase + speed * i + 0.6 * np.sin(0.37 * i)))
        # The bar chases the fish with a lag, so it is now and then off the fish.
        bar += (fish - full_w / 2 - bar) * 0.25
        bar = min(max(bar, LEFT), RIGHT - full_w)
        img, box = draw(bg, style, int(bar), int(fish), progress=min(1.0, 0.1 + i / frames))
        yield img, box, int(fish)

"""Finds and presses buttons in Fisch's inventory by reading their words, never by position alone.

Fisch's inventory (opened with the ` key) has a row of buttons on top: Appraise Fish, Enchant Rod,
Sell All and X. Pressing Appraise Fish brings up a small box, "Appraise for 23C$" with Cancel and
Confirm, and the result shows at the lower right ("Appraised Carrot Minnow / Weight Appraised 2.7kg").

Safety, in plain words: the macro only clicks a button after the Windows text reader (on your PC)
has read that button's word in the place it should be, and clicks the word it read. If the word
isn't there, nothing is clicked. Clicks and keys go out only while Roblox is the focused window.
Without the Windows text reader nothing here clicks at all.

Places are written for a 1920 x 1080 game window. The inventory sits in the middle near the bottom
and grows with the window's height, so places are counted from the middle and the bottom; the
result note is counted from the right edge.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Callable

BASE_W, BASE_H = 1920, 1080

# Search areas at 1920 x 1080 (x, y, w, h), and which edge they hang from.
AREAS = {
    "buttons": ((590, 605, 720, 70), "center"),     # Appraise Fish, Enchant Rod, Sell All, X
    "confirm": ((740, 770, 440, 110), "center"),    # "Appraise for 23C$", Cancel, Confirm
    "result": ((1480, 750, 435, 80), "right"),      # "Appraised <fish>" and what changed
    "search": ((890, 668, 340, 40), "center"),      # the search box: "Search", or what was typed
    "grid": ((645, 712, 632, 284), "center"),       # the item tiles
    "holding": ((560, 450, 800, 270), "center"),    # the held item's name over your head (inventory closed)
    "refilled": ((460, 518, 1000, 46), "center"),   # "Successfully refilled the Power Level for ... by 5%!"
    "hotbar": ((645, 1004, 632, 76), "center"),     # the nine hotbar slots (inventory closed)
    "power": ((700, 965, 520, 45), "center"),       # a Sovereign-enchanted rod's power bar (inventory closed)
}

TOGGLE_KEY = "grave"            # the ` key opens and closes the inventory
OPEN_WAIT_S = 0.8
CLICK_WAIT_S = 0.5

_WORD = re.compile(r"[^a-z0-9$.]+")


def norm(text: str) -> str:
    return _WORD.sub("", str(text).lower())


@dataclass
class Word:
    text: str
    x: int          # screen coordinates of the word's box
    y: int
    w: int
    h: int

    @property
    def center(self) -> tuple[int, int]:
        return self.x + self.w // 2, self.y + self.h // 2


def area(kind: str, window: tuple[int, int, int, int]) -> list[int]:
    """The screen rectangle to read for an area of the inventory, for a game window [x, y, w, h]."""
    (x, y, w, h), edge = AREAS[kind]
    wx, wy, ww, wh = window
    s = wh / BASE_H
    if edge == "right":
        left = wx + ww - (BASE_W - x) * s
    else:
        left = wx + ww / 2 + (x - BASE_W / 2) * s
    top = wy + wh - (BASE_H - y) * s
    left = max(wx, left)
    return [round(left), round(top), round(min(w * s, wx + ww - left)), round(h * s)]


class Inventory:
    """grab(rect) -> picture; read(picture) -> [(text, x, y, w, h)]; window() -> game window or None;
    tap(key) and click(x, y) -> bool (False when the input guard refused)."""

    def __init__(self, grab: Callable, read: Callable, window: Callable, tap: Callable, click: Callable,
                 sleep: Callable[[float], None] = time.sleep):
        self.grab, self.read, self.window = grab, read, window
        self.tap, self.click_at, self.sleep = tap, click, sleep

    def words(self, kind: str) -> list[Word]:
        win = self.window()
        if not win:
            return []
        rect = area(kind, win)
        img = self.grab(rect)
        return [Word(t, rect[0] + x, rect[1] + y, w, h) for t, x, y, w, h in self.read(img)]

    def text(self, kind: str) -> str:
        return " ".join(w.text for w in self.words(kind))

    def find(self, kind: str, word: str) -> Word | None:
        want = norm(word)
        for w in self.words(kind):
            if norm(w.text) == want:
                return w
        return None

    def is_open(self) -> bool:
        return any(norm(w.text) in ("appraise", "sell", "rod") for w in self.words("buttons"))

    def open(self) -> bool:
        if self.is_open():
            return True
        if not self.tap(TOGGLE_KEY):
            return False
        self.sleep(OPEN_WAIT_S)
        return self.is_open()

    def close(self) -> bool:
        if not self.is_open():
            return True
        if not self.tap(TOGGLE_KEY):
            return False
        self.sleep(OPEN_WAIT_S)
        return not self.is_open()

    def press(self, kind: str, word: str) -> bool:
        """Clicks the button whose word was just read in that area. False if it isn't there."""
        w = self.find(kind, word)
        if w is None:
            return False
        if not self.click_at(*w.center):
            return False
        self.sleep(CLICK_WAIT_S)
        return True

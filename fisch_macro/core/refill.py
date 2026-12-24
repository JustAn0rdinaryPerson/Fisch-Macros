"""Refills a Sovereign-enchanted rod's power with Enchant or Exalted Relics, from the inventory.

Needs the gamepass that puts the Enchant Rod button in Fisch's inventory. The steps, as a player
does them: open the inventory, search "enchant relic", click a stack so you hold one, press
Enchant Rod, press Confirm ("Enchant your Rod? (Must be holding a Relic)"), and the game answers
"Successfully refilled the Power Level for <rod> by 5%!" (10% for an Exalted Relic).

Safety, in plain words:
- The engine only calls this right after reading the rod's power bar. On a rod without one, the same
  buttons would replace its enchant.
- A favourite (a star on its tile) is never used, whatever is set. Which others may be used is up to
  relics.Rule: a tile only counts when every word on it is read and allowed. After picking one up, the
  big name over your head must be the chosen relic's, so the other kind is never used.
- Every button is read before it is clicked, and Confirm only when the box asks about a relic.
- The game has a cooldown between enchants: "The Altar is still recharging..." with one button, Okay.
  The macro presses Okay, waits and tries the same relic again. Any other time a relic isn't taken (no box, or no answer), the
  round ends; the engine then looks at the rod's bar to see if the relic counted before it tries another.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from difflib import SequenceMatcher

import numpy as np

from fisch_macro.core import invui, relics
from fisch_macro.core.invui import Inventory, Word, norm
from fisch_macro.core.power import RELIC_GAINS

log = logging.getLogger("fisch_macro")

TILE_X, TILE_Y, PITCH, COLS, ROWS = 651.5, 716.0, 68.9, 9, 4      # the item tiles at 1920 x 1080
HOTBAR_Y = 1010.0              # the hotbar's nine slots: tiles of the same size, in the same columns
PLAIN_MID = (0.42, 0.565)      # the relic's name sits in the middle of a plain tile, lower on any other
KEY_GAP_S = 0.04
SETTLE_S = 0.6
MESSAGE_WAIT_S = 4.0
MESSAGE_GONE_S = 12.0
POLL_S = 0.25
RECHARGE_POLL_S = 5.0          # "The Altar is still recharging...": try again this often ...
RECHARGE_MOST_S = 180.0        # ... for this long, then fishing goes on and the rest is refilled later

_COUNT = re.compile(r"^[x×]?\d[\d.,]*(kg)?$", re.IGNORECASE)
# The small count and weight are often misread, "x1101" as "xli01": letters that look like digits.
_LOOKS = str.maketrans("lIi|oOsSbBzZ", "111100558822")
_SMALL = re.compile(r"^([x×X][\dlIi|oOsSbBzZ.,]{1,7}|[\dlIi|oOsSbBzZ.,]{1,7}[kK][gG])$")
_BY = re.compile(r"by\s*(\d{1,3}(?:[.,]\d)?)")


class Refused(Exception):
    """A step didn't look as it should, so nothing more is pressed."""


@dataclass
class Outcome:
    used: int = 0
    gained: float = 0.0
    problem: str = ""          # why it stopped early, or ""
    rejected: bool = False     # the game didn't take the last relic: most likely the cooldown
    unsure: int = 0            # 1 if Confirm was pressed on that one, so it might have counted after all
    empty: bool = False        # the stack ran out before enough were used: there may be another
    recharging: bool = False   # the Altar was still recharging after all that waiting
    gap: float = 0.0           # how long it took to recharge, when that was seen
    first_at: float = 0.0      # when the first and the last relic were taken (time.monotonic)
    last_at: float = 0.0


def like(text: str, word: str) -> bool:
    """The word, allowing for a letter the text reader got wrong."""
    return SequenceMatcher(None, norm(text), word).ratio() >= 0.8


def recharging(asks: list[str]) -> bool:
    """The box says "The Altar is still recharging..."."""
    return any(like(t, "recharging") for t in asks)


def dismiss(inv: Inventory) -> bool:
    """Closes a box that is up without agreeing to anything: Cancel, or Okay when that is its only button."""
    words = inv.words("confirm")
    for want in ("cancel", "okay"):
        for w in words:
            if like(w.text, want) and not (want == "okay" and any(like(o.text, "confirm") for o in words)):
                if inv.click_at(*w.center):
                    inv.sleep(invui.CLICK_WAIT_S)
                    return True
    return False


def without_labels(words: list[Word]) -> list[Word]:
    """Leaves out names that float in the world, like "[Holiday Relic]" over an item on the ground or "[AFK]" over your
    head: they can hang right where the held item's name shows."""
    def same_line(a: Word, b: Word) -> bool:        # the same size of letters too: another name can cross a big one
        return (abs(b.center[1] - a.center[1]) <= min(a.h, b.h) / 2
                and min(a.h, b.h) >= 0.6 * max(a.h, b.h))

    drop: set[int] = set()
    for a in words:
        if "[" not in a.text:
            continue
        ends = [a] if "]" in a.text else [b for b in words if "]" in b.text and "[" not in b.text
                                          and b.x > a.x and same_line(a, b)]
        if ends:
            last = min(ends, key=lambda b: b.x)
            drop |= {k for k, w in enumerate(words) if a.x <= w.x <= last.x and same_line(a, w)}
    return [w for k, w in enumerate(words) if k not in drop]


@dataclass
class Tile:
    col: int
    row: int
    words: list[tuple]                  # (text, how far down the tile, how far across, width), each 0 to 1
    starred: bool = False

    def usable(self, kind: str = "enchant", rule: relics.Rule = relics.Rule()) -> bool:
        """A stack of `kind` relics ("enchant" or "exalted") without a star that the rule allows."""
        if self.starred:
            return False
        lines = [w for w in self.words if not self._corner(w)]
        if sum(like(w[0], kind) for w in lines) != 1 or sum(like(w[0], "relic") for w in lines) != 1:
            return False
        more = [w for w in lines if not (like(w[0], kind) or like(w[0], "relic"))]
        return all(rule.allows(w[0]) for w in more) and (not rule.careful or whole(lines))

    @staticmethod
    def _corner(word) -> bool:
        """The stack's count, its weight, a hotbar slot's number, or a speck."""
        t, y = word[0].strip(), word[1]
        return len(norm(t)) < 3 or bool((y < 0.3 or y > 0.7) and (_COUNT.match(t) or _SMALL.match(t)))

    @property
    def count(self) -> int:
        counts = [int(m.group(1)) for t, y, *_ in self.words
                  if y < 0.35 and _SMALL.match(t.strip())
                  and (m := re.match(r"^[x×](\d+)$", t.strip().translate(_LOOKS), re.IGNORECASE))]
        return max(counts, default=1)


def whole(words: list[tuple]) -> bool:
    """No word of the name was missed: its lines sit around the middle of the tile, evenly spaced, and
    each line's words are centered with no hole between them."""
    lines: list[list[tuple]] = []
    for w in sorted(words, key=lambda w: w[1]):
        if lines and w[1] - lines[-1][0][1] <= 0.1:
            lines[-1].append(w)
        else:
            lines.append([w])
    ys = [sum(w[1] for w in line) / len(line) for line in lines]
    if not PLAIN_MID[0] <= (ys[0] + ys[-1]) / 2 <= PLAIN_MID[1] or any(b - a > 0.3 for a, b in zip(ys, ys[1:])):
        return False
    for line in lines:
        spans = sorted((w[2] - w[3] / 2, w[2] + w[3] / 2) for w in line if len(w) > 3)
        if spans and abs((spans[0][0] + spans[-1][1]) / 2 - 0.5) > 0.09:
            return False
        if any(b[0] - a[1] > 0.15 for a, b in zip(spans, spans[1:])):
            return False
    return True


def star(tile: np.ndarray) -> bool:
    """A favourite's star on the top edge of its tile: yellow, or blue."""
    h, w = tile.shape[:2]
    part = tile[:max(1, round(h * 0.16)), round(w * 0.38):round(w * 0.62), :3].astype(np.int16)
    if part.size == 0:
        return False
    b, g, r = part[:, :, 0], part[:, :, 1], part[:, :, 2]
    yellow = (r >= 190) & (g >= 180) & (np.minimum(r, g) - b >= 45)
    blue = (b >= 170) & (g >= 130) & (b - r >= 90)
    return int(max(yellow.sum(), blue.sum())) >= 0.012 * b.size


class Refiller:
    """Uses up to `relics` relics of one kind that `rule` allows ("enchant" or "exalted"), from
    hotbar slot `slot`, or found with the inventory's search when that is 0. gap: seconds to leave
    between two relics, once the game's cooldown is known. inv: the inventory reader (its tap also types)."""

    def __init__(self, inv: Inventory, count: int, kind: str = "enchant", slot: int = 0,
                 gap: float = 0.0, rule: relics.Rule = relics.Rule()):
        self.gap, self.rule = gap, rule
        self.left = 0                       # relics in the stack in hand
        self.inv, self.relics, self.kind, self.slot = inv, count, kind, slot
        self.name, self.gain = f"{kind.capitalize()} Relic", RELIC_GAINS[kind]
        self.out = Outcome()

    def run(self) -> Outcome:
        try:
            self._hold_relic()
            for i in range(self.relics):
                if self.left <= 0:
                    self.out.empty = True
                    break
                if not self._use_when_ready(first=i == 0):
                    self.out.rejected = not self.out.recharging
                    dismiss(self.inv)
                    break
        except Refused as exc:
            self.out.problem = str(exc)
            dismiss(self.inv)                          # only if a box is still up
        return self.out

    # ------------------------------------------------------------ steps
    def _need(self, ok, why: str) -> None:
        if not ok:
            raise Refused(why)

    def _type(self, text: str) -> None:
        for ch in text:
            self._need(self.inv.tap("space" if ch == " " else ch), "Roblox stopped being the focused window")
            self.inv.sleep(KEY_GAP_S)

    def _searched(self) -> str:
        return norm(self.inv.text("search"))

    def _hold_relic(self) -> None:
        if self.slot and self._slot_is_usable():
            self._need(self.inv.tap(str(self.slot)), "Roblox stopped being the focused window")
            self.inv.sleep(SETTLE_S)
            self._need(self._holding(), f"hotbar slot {self.slot} didn't hold an {self.name} that may be used")
            self._need(self.inv.open(), "the inventory didn't open")
            return
        self._need(self.inv.open(), "the inventory didn't open")
        search = self.name.lower()
        want = norm(search)
        if self._searched() != want:
            box = self.inv.find("search", "Search")
            self._need(box is not None, "the inventory's search box wasn't seen")
            self._need(self.inv.click_at(*box.center), "the search box couldn't be clicked")
            self.inv.sleep(SETTLE_S)
            # A short word with no walking or jumping keys first: if the box isn't taking the typing,
            # it shows here, before anything else is typed at the game.
            self._type("relic")
            self.inv.sleep(SETTLE_S)
            self._need(self._searched() == "relic", "typing in the search box didn't work")
            for _ in range(len("relic")):
                self._need(self.inv.tap("backspace"), "Roblox stopped being the focused window")
                self.inv.sleep(KEY_GAP_S)
            self._type(search)
            self.inv.tap("enter")                      # done typing: the ` key closes the inventory again
            self.inv.sleep(SETTLE_S)
            self._need(self._searched() == want, "typing in the search box didn't work")
        found = self._best_tile()
        self._need(found is not None, f"no {self.name} that may be used was found in the inventory")
        self.left, at = found
        self._need(self.inv.click_at(*at), "the relic couldn't be clicked")
        self.inv.sleep(SETTLE_S)
        self._need(self.inv.close(), "the inventory didn't close")
        self._need(self._holding(), f"the relic picked up wasn't an {self.name} that may be used")
        self._need(self.inv.open(), "the inventory didn't open")

    def _holding(self) -> bool:
        """The big name over your head is the chosen relic's, and no mutation that isn't allowed stands right
        above it. Only looked at with the inventory closed: it covers the name of a relic with mutations."""
        win = self.inv.window()
        if not win:
            return False
        words = [w for w in without_labels(self.inv.words("holding")) if w.h >= 13 * win[3] / invui.BASE_H]
        for a in (w for w in words if like(w.text, self.kind)):
            for b in words:
                if not (like(b.text, "relic") and abs(b.center[1] - a.center[1]) <= a.h / 2 and 0 < b.x - a.x <= 3 * a.w):
                    continue
                above = [w for w in words if a.h / 2 < a.center[1] - w.center[1] <= 3 * a.h
                         and a.x - 2 * a.w <= w.center[0] <= b.x + b.w + 2 * a.w]
                return not any(self.rule.refuses(w.text) for w in above)
        log.info("The held item's name reads %r", " ".join(w.text for w in words))
        return False

    def _slot_is_usable(self) -> bool:
        """The hotbar slot shows a relic that may be used. What sits in a slot changes, and a star shows only
        there, not in the held item's name. If not, the inventory is searched."""
        self._need(self.inv.close(), "the inventory didn't close")
        for t, _at in self.tiles("hotbar", HOTBAR_Y, 1):
            if t.col == self.slot - 1 and t.usable(self.kind, self.rule):
                self.left = t.count
                return True
        log.info("Hotbar slot %d has no %s that may be used: looking in the inventory instead", self.slot, self.name)
        return False

    def tiles(self, where: str = "grid", tile_y: float = TILE_Y, rows: int = ROWS) -> list[tuple[Tile, tuple[int, int]]]:
        """Every tile with writing on it, and where its middle is on screen."""
        win = self.inv.window()
        if not win:
            return []
        s = win[3] / invui.BASE_H
        rect = invui.area(where, win)
        img = self.inv.grab(rect)
        (gx, gy, _w, _h), _edge = invui.AREAS[where]
        found: dict[tuple[int, int], Tile] = {}
        for t, x, y, w, h in self.inv.read(img):
            bx = (x + w / 2) / s + gx - TILE_X
            by = (y + h / 2) / s + gy - tile_y
            col, row = int(bx // PITCH), int(by // PITCH)
            if 0 <= col < COLS and 0 <= row < rows:
                found.setdefault((row, col), Tile(col, row, [])).words.append(
                    (t, by / PITCH - row, bx / PITCH - col, w / s / PITCH))
        out = []
        for (row, col), tile in sorted(found.items()):
            left, top = (TILE_X - gx + col * PITCH) * s, (tile_y - gy + row * PITCH) * s
            if isinstance(img, np.ndarray):
                tile.starred = star(img[max(0, round(top)):round(top + PITCH * s), round(left):round(left + PITCH * s)])
            out.append((tile, (round(rect[0] + left + PITCH * s / 2), round(rect[1] + top + PITCH * s / 2))))
        return out

    def _best_tile(self) -> tuple[int, tuple[int, int]] | None:
        """(how many, where) of the biggest stack that may be used."""
        return max(((tile.count, at) for tile, at in self.tiles() if tile.usable(self.kind, self.rule)), default=None)

    def _rod_button(self) -> Word | None:
        """"Rod" of Enchant Rod: the held relic's name just above also says Enchant."""
        return self.inv.find("buttons", "Rod")

    def _refilled(self) -> str:
        text = " ".join(self.inv.text("refilled").lower().split())
        return text if "refill" in text or ("power" in text and "level" in text) else ""

    def _use_when_ready(self, first: bool) -> bool:
        """Uses one relic, waiting while the Altar recharges. False if it wasn't taken."""
        before, waited = self.out.last_at, 0.0
        while not self._use_one(first):
            if not self._recharging:
                return False
            if waited >= RECHARGE_MOST_S:
                self.out.recharging = True
                return False
            if not waited:
                log.info("The Altar is still recharging: waiting to use the next relic")
            dismiss(self.inv)
            self.inv.sleep(RECHARGE_POLL_S)
            waited += RECHARGE_POLL_S
        if waited and before:
            self.gap = self.out.gap = self.out.last_at - before
            log.info("The Altar needs about %.0f s between two relics", self.gap)
        return True

    def _use_one(self, first: bool) -> bool:
        """Uses one relic. False if the game didn't take it, or didn't say so."""
        self._recharging = False
        if not first:
            self.inv.sleep(max(0.0, self.out.last_at + self.gap - time.monotonic()))
            for _ in range(int(MESSAGE_GONE_S / POLL_S)):       # the last answer must be gone first
                if not self._refilled():
                    break
                self.inv.sleep(POLL_S)
            else:
                raise Refused("the game's last message never went away")
        button = self._rod_button()
        self._need(button is not None, "the Enchant Rod button wasn't seen (it needs the gamepass)")
        self._need(self.inv.click_at(*button.center), "Enchant Rod couldn't be pressed")
        self.inv.sleep(SETTLE_S)
        asks = [w.text for w in self.inv.words("confirm")]
        if recharging(asks):
            self._recharging = True
            return False
        if not any(like(t, "cancel") or like(t, "confirm") for t in asks):
            log.info("No box came up after Enchant Rod. On screen: %r", self.inv.text("refilled"))
            return False
        # "Enchant your Rod? (Must be holding a Relic)". The tiles behind the box can say Enchant Relic too, so
        # it has to be the question itself.
        self._need(all(any(like(t, word) for t in asks) for word in ("enchant", "holding", "relic")),
                   "the box after Enchant Rod wasn't the one asking about a relic")
        self.left -= 1
        self.out.unsure = 1                            # from here on it may have been used, even if stopped now
        if not self.inv.press("confirm", "Confirm"):
            self.out.unsure = 0
            raise Refused("Confirm couldn't be pressed")
        for _ in range(int(MESSAGE_WAIT_S / POLL_S)):
            text = self._refilled()
            if text:
                m = _BY.search(text)
                gain = float(m.group(1).replace(",", ".")) if m else self.gain
                self.out.gained += gain if 0 < gain <= 100 else self.gain
                self.out.used, self.out.unsure = self.out.used + 1, 0
                self.out.last_at = time.monotonic()
                self.out.first_at = self.out.first_at or self.out.last_at
                return True
            if recharging([w.text for w in self.inv.words("confirm")]):
                self.left += 1
                self._recharging, self.out.unsure = True, 0         # the game says itself that it wasn't used
                return False
            self.inv.sleep(POLL_S)
        log.info("The game didn't say the power was refilled. On screen: %r", self.inv.text("refilled"))
        return False

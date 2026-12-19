"""Keeps track of which part of fishing the game is in, from what is on screen.

The engine tells it what it is doing (casting, waiting, shaking, reeling) and shows it frames.
It answers the questions that keep the macro in step with the game:
- did a fish get caught without a reel at all, or in a reel too quick to play (an instant
  catch)? The catch message "You just caught a ..." appears, so yes;
- did the last reel end in a catch or a loss? The catch message settles it, the progress bar
  is the backup;
- is the screen calm enough to cast again?

Plain logic on top of vision.py, so it is easy to test.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from fisch_macro.core import vision

ARM_S = 0.3        # the old catch message must be gone this long before a new one counts


@dataclass
class Outcome:
    caught: bool
    how: str        # "reel", "message", "instant"


class MinigameTracker:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.phase = "idle"             # idle, casting, waiting, shaking, reeling
        self.last_outcome: Outcome | None = None
        self.catches = 0
        self.losses = 0
        self._msg_gone_since: float | None = None
        self._armed = False

    # ---------------------------------------------------------------- engine tells it
    def set_phase(self, phase: str) -> None:
        if phase == "casting":
            # A catch message from the last fish may still be up: wait for it to go before a new
            # one can count as an instant catch.
            self._armed = False
            self._msg_gone_since = None
        self.phase = phase

    def hold(self) -> None:
        """A catch message that is about to show (or is showing) is an old one: don't count it, and
        wait for it to go before a new one can count."""
        self._armed = False
        self._msg_gone_since = None

    def forget_last(self) -> None:
        """The instant catch just counted was the last fish's message seen again: take it back,
        and wait for that message to go before a new one counts."""
        if self.last_outcome is not None and self.last_outcome.how == "instant":
            self.catches = max(0, self.catches - 1)
            self.last_outcome = None
        self.hold()

    def reel_ended(self, caught: bool) -> Outcome:
        out = Outcome(caught, "reel")
        self._record(out)
        return out

    # ---------------------------------------------------------------- frames
    def instant_catch(self, img, scale: float = 1.0) -> bool:
        """While waiting or shaking: True when a fresh catch message shows up, meaning the fish was
        caught straight away (no reel to play). Counts it, and the engine should cast again."""
        now = self.clock()
        if vision.find_catch_message(img, scale):
            if self._armed:
                self._armed = False
                self._msg_gone_since = None
                self._record(Outcome(True, "instant"))
                return True
            self._msg_gone_since = None
            return False
        if self._msg_gone_since is None:
            self._msg_gone_since = now
        elif now - self._msg_gone_since >= ARM_S:
            self._armed = True
        return False

    def _record(self, out: Outcome) -> None:
        self.last_outcome = out
        if out.caught:
            self.catches += 1
        else:
            self.losses += 1
        self.phase = "idle"

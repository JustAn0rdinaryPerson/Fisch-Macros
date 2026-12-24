"""The states the fishing loop moves through, as shown in the top bar chip."""
from __future__ import annotations

from enum import Enum


class MacroState(Enum):
    IDLE = "Idle"
    CASTING = "Casting"
    WAITING = "Waiting"
    SHAKING = "Shaking"
    REELING = "Reeling"
    CAUGHT = "Caught"
    FAILED = "Failed"
    REFILLING = "Refilling power"
    NUKE = "Balancing a nuke"
    PAUSED = "Paused"
    BREAK = "On a break"

    @property
    def label(self) -> str:
        return self.value

    @property
    def active(self) -> bool:
        return self not in (MacroState.IDLE, MacroState.PAUSED, MacroState.BREAK)

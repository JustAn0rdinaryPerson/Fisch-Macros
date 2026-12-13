"""Optional add-on modules that plug into a fishing session.

Each module gets the session controller and the settings store, listens to
the controller's signals (catch finished, session ended, and so on) and can
add its own settings group in descriptions.json with scope "profile" or
"global". Version 1 ships none of them; they are listed so the Modules page
can show what is coming.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModuleInfo:
    key: str
    name: str
    summary: str
    status: str = "Coming soon"


class Module:
    """Base class for future modules."""

    info: ModuleInfo

    def attach(self, controller, store) -> None:
        """Connect to controller signals here."""

    def detach(self) -> None:
        """Disconnect and release anything held."""


PLANNED = [
    ModuleInfo("auto_appraise", "Auto Appraise",
               "Appraises fish for you and stops on the rarities or mutations you choose, with a coin limit."),
    ModuleInfo("auto_sell", "Auto Sell",
               "Sells every few catches or when your inventory is full, keeping the fish on your keep list."),
    ModuleInfo("discord_alerts", "Discord Alerts",
               "Sends a message to your own Discord webhook for rare catches, session summaries and failsafe stops. "
               "The webhook stays only in your local settings file."),
]

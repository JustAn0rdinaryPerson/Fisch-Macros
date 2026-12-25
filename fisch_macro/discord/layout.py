"""The channels the bot makes in your server, and the slash commands it adds there.

Setup is safe to run again: channels that already exist (by name, under the Parallax category)
are reused, missing ones are made, and nothing else in your server is touched or deleted.
"""
from __future__ import annotations

from dataclasses import dataclass

from fisch_macro.discord.api import DiscordError, Rest

CATEGORY = "Parallax"
OLD_CATEGORIES = ("Fischy Macro",)   # the app's name before Dec 2026: servers set up then keep their category


@dataclass(frozen=True)
class Channel:
    key: str
    name: str
    topic: str


CHANNELS = (
    Channel("ask", "ask-the-bot", "Ask about your fishing here: /stats, /worth, /fish, /price, /today, /best, "
            "/sessions, /rods, or /ask with any question in plain words."),
    Channel("status", "macro-status", "When the macro starts, pauses, stops and why, when Roblox loses focus, and "
            "when nothing is caught for a while."),
    Channel("alerts", "event-alerts", "Server events the macro spots on screen (Megalodon Hunt, whirlpools and more)."),
    Channel("catches", "catches", "Every fish the macro lands: name, weight and what it sells for."),
    Channel("rare", "rare-catches", "Legendary and rarer fish, mutated fish, and any catch worth a lot."),
    Channel("lost", "lost-fish", "Fish that got away and shakes that timed out, with the reason."),
    Channel("worth", "fish-worth", "The running total value of everything caught this run, kept up to date."),
    Channel("hourly", "hourly-report", "Every hour while fishing: catches, value earned and catch rate."),
    Channel("summary", "session-summary", "A full report each time a fishing session ends."),
    Channel("goals", "goals-and-streaks", "Session goals reached and new best catch streaks."),
    Channel("logs", "logs", "Warnings and errors from the macro's log, a few at a time."),
    Channel("updates", "app-updates", "When a new version of Parallax is available or installed."),
)
KEYS = tuple(c.key for c in CHANNELS)

# Slash commands. Option types: 3 = text, 4 = whole number, 10 = number.
COMMANDS = [
    {"name": "stats", "description": "How the current (or last) fishing session is going."},
    {"name": "worth", "description": "What the fish caught this run are worth, and the most valuable ones."},
    {"name": "today", "description": "Fish caught today and what they're worth."},
    {"name": "best", "description": "The most valuable and heaviest fish the macro has ever caught."},
    {"name": "fish", "description": "Everything about one fish: times caught, heaviest, price.",
     "options": [{"type": 3, "name": "name", "description": "The fish's name", "required": True,
                  "max_length": 60}]},
    {"name": "price", "description": "What a fish sells for at a weight, with mutations.",
     "options": [{"type": 3, "name": "fish", "description": "The fish's name", "required": True, "max_length": 60},
                 {"type": 10, "name": "kg", "description": "Its weight in kg (leave out for the base weight)",
                  "min_value": 0.01, "max_value": 100000000},
                 {"type": 3, "name": "mutations", "description": "Mutations, e.g. Shiny Albino", "max_length": 80}]},
    {"name": "sessions", "description": "Your recent fishing sessions.",
     "options": [{"type": 4, "name": "count", "description": "How many (1 to 10)", "min_value": 1,
                  "max_value": 10}]},
    {"name": "rods", "description": "Catch rate and fish caught with each rod."},
    {"name": "lost", "description": "Why fish got away this session."},
    {"name": "ask", "description": "Ask anything about your fishing in plain words.",
     "options": [{"type": 3, "name": "question", "description": "Your question", "required": True,
                  "max_length": 200}]},
    {"name": "help", "description": "What the bot can answer."},
]


# Remote control, only added while "Let Discord control the macro" is on. "0" as the default member
# permissions hides them from everyone but the server's admins; the bot also checks it's the owner.
CONTROL_COMMANDS = [
    {"name": "stop", "description": "Stop the macro.", "default_member_permissions": "0"},
    {"name": "pause", "description": "Pause the macro.", "default_member_permissions": "0"},
    {"name": "resume", "description": "Carry on after a pause.", "default_member_permissions": "0"},
    {"name": "screenshot", "description": "A picture of the Roblox window, only you see it.",
     "default_member_permissions": "0"},
]
CONTROL = frozenset(c["name"] for c in CONTROL_COMMANDS)


def commands(remote: bool) -> list[dict]:
    return COMMANDS + (CONTROL_COMMANDS if remote else [])


def sync_commands(rest: Rest, app_id: str, guild_id: str, remote: bool) -> None:
    """Puts the slash commands in your server (replacing the old list), with or without remote control."""
    if not app_id:
        raise DiscordError("Couldn't work out the bot's id from its token. Paste the token again.")
    rest.call("PUT", f"/applications/{app_id}/guilds/{guild_id}/commands", commands(remote))


def bot_guilds(rest: Rest) -> list[dict]:
    """Servers the bot has been invited to: [{"id", "name"}]."""
    return [{"id": str(g["id"]), "name": str(g.get("name", ""))[:100]}
            for g in (rest.call("GET", "/users/@me/guilds") or [])]


def set_up(rest: Rest, guild_id: str, app_id: str, wanted=KEYS, remote: bool = False) -> dict:
    """Makes the category and channels (reusing ones that exist) and adds the slash commands.

    Returns {"guild_id", "guild_name", "owner_id", "channels": {key: id}, "made": [names]}.
    """
    guild = rest.call("GET", f"/guilds/{guild_id}") or {}
    existing = rest.call("GET", f"/guilds/{guild_id}/channels") or []
    category = next((c for c in existing if c.get("type") == 4 and c.get("name") in (CATEGORY, *OLD_CATEGORIES)), None)
    made = []
    if category is None:
        category = rest.call("POST", f"/guilds/{guild_id}/channels", {"name": CATEGORY, "type": 4})
        made.append(CATEGORY)
    cat_id = str(category["id"])
    ids = {}
    for ch in CHANNELS:
        if ch.key not in wanted:
            continue
        found = next((c for c in existing if c.get("type") == 0 and c.get("name") == ch.name
                      and str(c.get("parent_id")) == cat_id), None)
        if found is None:
            found = rest.call("POST", f"/guilds/{guild_id}/channels",
                              {"name": ch.name, "type": 0, "parent_id": cat_id, "topic": ch.topic})
            made.append(f"#{ch.name}")
        ids[ch.key] = str(found["id"])
    sync_commands(rest, app_id, str(guild_id), remote)
    return {"guild_id": str(guild_id), "guild_name": str(guild.get("name", ""))[:100],
            "owner_id": str(guild.get("owner_id", "")), "channels": ids, "made": made}

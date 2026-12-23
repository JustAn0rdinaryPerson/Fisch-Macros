"""Setting definitions, loaded from descriptions.json.

descriptions.json is the single source for every setting's default, limits
and plain-language description. The app UI, the comments in settings.toml
and the README all read from it, so they never drift apart.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from fisch_macro.paths import resource_dir

HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


def is_network_path(path: str) -> bool:
    """True for \\\\server\\share paths and URLs. Opening those would make Windows connect to another computer
    (and send it your sign-in hash), so the app only reads pictures stored on this PC."""
    p = path.strip().replace("/", "\\")
    return p.startswith("\\\\") or "://" in path


@dataclass(frozen=True)
class Setting:
    group: str
    key: str
    name: str
    type: str
    default: Any
    summary: str
    details: str
    scope: str
    min: float | None = None
    max: float | None = None
    step: float | None = None
    unit: str = ""
    options: tuple[tuple[str, str], ...] = ()
    basic: bool = False      # shown in the Basic view; the rest only with Show advanced settings

    @property
    def path(self) -> str:
        return f"{self.group}.{self.key}"

    def option_label(self, value: str) -> str:
        for val, label in self.options:
            if val == value:
                return label
        return str(value)

    def describe_range(self) -> str:
        """Short text like 'Default 900 ms, range 100 to 3000' for comments and tooltips."""
        default = self.format_value(self.default)
        if self.type in ("int", "float"):
            return f"Default {default}. Range {self.format_value(self.min)} to {self.format_value(self.max)}."
        if self.type == "choice":
            opts = ", ".join(f'"{v}" ({label})' for v, label in self.options)
            return f"Default {default}. Options: {opts}."
        if self.type == "bool":
            return f"Default {default}. true or false."
        if self.type == "events":
            from fisch_macro.core import events
            return f"Default {default}. Event ids: {', '.join(events.ids())}."
        if self.type == "appraise_mutations":
            from fisch_macro.core import appraise
            return f"Default {default}. Choices: {', '.join(appraise.choices())}."
        if self.type == "relic_mutations":
            from fisch_macro.core import relics
            return f"Default {default}. Choices: {', '.join(relics.names())}."
        return f"Default {default}."

    def format_value(self, value: Any) -> str:
        if self.type == "bool":
            return "true" if value else "false"
        if self.type == "choice":
            return f'"{value}"'
        if self.type in ("int", "float"):
            text = f"{value:g}" if isinstance(value, float) else str(value)
            return f"{text} {self.unit}".strip()
        if self.type in ("rod", "enchant", "enchant2", "affix", "color", "hotkey", "image", "text"):
            return f'"{value}"' if value else '"" (none)'
        if self.type in ("events", "appraise_mutations", "relic_mutations"):
            return "[" + ", ".join(f'"{v}"' for v in value) + "]" if value else "[] (none)"
        return str(value)

    def coerce(self, value: Any) -> Any:
        """Return a valid value for this setting, or raise ValueError explaining why not."""
        t = self.type
        if t == "bool":
            if isinstance(value, bool):
                return value
            raise ValueError(f"{self.name} must be true or false")
        if t == "int":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{self.name} must be a whole number")
            return int(min(max(round(value), self.min), self.max))
        if t == "float":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{self.name} must be a number")
            return round(float(min(max(value, self.min), self.max)), 4)
        if t == "choice":
            if value in {v for v, _ in self.options}:
                return value
            raise ValueError(f"{self.name} must be one of: {', '.join(v for v, _ in self.options)}")
        if t == "color":
            if value == "" and self.default == "":
                return ""   # "use the theme's color"
            if isinstance(value, str) and HEX_COLOR.match(value):
                return value.upper()
            raise ValueError(f"{self.name} must be a color like \"#4FE3C8\"")
        if t == "region":
            if (isinstance(value, (list, tuple)) and len(value) == 4
                    and all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in value)):
                return [int(v) for v in value]
            raise ValueError(f"{self.name} must be four whole numbers: [x, y, width, height]")
        if t == "image":
            if not isinstance(value, str):
                raise ValueError(f"{self.name} must be a file path in quotes, or \"\" for none")
            value = value.strip()
            if value and not value.lower().endswith(IMAGE_TYPES):
                raise ValueError(f"{self.name} must be a {', '.join(IMAGE_TYPES)} picture")
            if is_network_path(value):
                raise ValueError(f"{self.name} must be a picture on this PC, not on a network share")
            return value
        if t == "text":
            if not isinstance(value, str):
                raise ValueError(f"{self.name} must be text in quotes")
            return " ".join(value.split())[:300]          # one line, no control characters
        if t == "events":
            if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) for v in value):
                raise ValueError(f'{self.name} must be a list of event ids in quotes, like ["megalodon", "admin"]')
            from fisch_macro.core import events
            picked = set(v.strip() for v in value)
            # Catalog order, no repeats. Ids this version does not know (a typo, or an event a later
            # version removed) are dropped rather than throwing away the whole list.
            return [i for i in events.ids() if i in picked]
        if t == "appraise_mutations":
            if isinstance(value, str) or (isinstance(value, (list, tuple)) and all(isinstance(v, str) for v in value)):
                from fisch_macro.core import appraise
                return appraise.pick(value)   # only what the Appraiser can give; old comma text still works
            raise ValueError(f'{self.name} must be a list of mutation names in quotes, like ["Scorched", "Shiny"]')
        if t == "relic_mutations":
            if isinstance(value, str) or (isinstance(value, (list, tuple)) and all(isinstance(v, str) for v in value)):
                from fisch_macro.core import relics
                return relics.pick(value)
            raise ValueError(f'{self.name} must be a list of mutation names in quotes, like ["Sovereign", "Shiny"]')
        if t in ("hotkey", "rod", "enchant", "enchant2", "affix"):
            if isinstance(value, str):
                return value.strip()
            raise ValueError(f"{self.name} must be text in quotes")
        return value


@dataclass(frozen=True)
class Group:
    key: str
    title: str
    scope: str  # "global" or "profile"
    page: str
    intro: str
    settings: tuple[Setting, ...] = field(default_factory=tuple)


@lru_cache(maxsize=1)
def groups() -> tuple[Group, ...]:
    raw = json.loads((resource_dir() / "settings" / "descriptions.json").read_text(encoding="utf-8"))
    out = []
    for g in raw["groups"]:
        items = tuple(
            Setting(
                group=g["key"], key=s["key"], name=s["name"], type=s["type"],
                default=s["default"], summary=s["summary"], details=s["details"],
                scope=g["scope"], min=s.get("min"), max=s.get("max"), step=s.get("step"),
                unit=s.get("unit", ""), options=tuple(tuple(o) for o in s.get("options", [])),
                basic=s.get("basic") is True,
            )
            for s in g["settings"]
        )
        out.append(Group(g["key"], g["title"], g["scope"], g["page"], g.get("intro", ""), items))
    return tuple(out)


def group(key: str) -> Group:
    for g in groups():
        if g.key == key:
            return g
    raise KeyError(key)


def setting(path: str) -> Setting:
    gkey, key = path.split(".", 1)
    for s in group(gkey).settings:
        if s.key == key:
            return s
    raise KeyError(path)


def all_settings() -> list[Setting]:
    return [s for g in groups() for s in g.settings]


def defaults(scope: str) -> dict[str, dict[str, Any]]:
    return {g.key: {s.key: s.default for s in g.settings} for g in groups() if g.scope == scope}

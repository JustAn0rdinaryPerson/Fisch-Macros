"""Builds the commented settings.toml text from descriptions.json.

Run `python -m fisch_macro.settings.generate` after editing descriptions.json
to refresh docs/default_settings.toml that ships in the repo.
"""
from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Any

import tomlkit

from fisch_macro.settings import schema

HEADER = """\
# Fischy Macro settings
#
# You can change everything here in the app, or edit this file by hand in
# any text editor. Lines starting with # are notes and are ignored.
# The app picks up your edits while the macro is stopped. If a line has a
# mistake, the app tells you which line and keeps using the last good
# settings, so you cannot break anything by experimenting.
#
# Times are in milliseconds (ms) unless the note says otherwise.
# 1000 ms is 1 second. true means on, false means off.
#
# Each profile (for example one per rod) has its own [profiles.NAME.*]
# sections. active_profile picks which one is used.
"""


def _wrap(text: str) -> list[str]:
    return [f"# {line}" for line in textwrap.wrap(text, width=76)]


def _value(value: Any) -> str:
    return tomlkit.item(value).as_string()


def group_text(group: schema.Group, values: dict[str, Any], table: str) -> str:
    lines = ["", f"[{table}]"]
    for line in _wrap(f"{group.title.upper()}: {group.intro}"):
        lines.append(line)
    for s in group.settings:
        lines.append("")
        lines.extend(_wrap(f"{s.name}: {s.summary} {s.details}"))
        lines.extend(_wrap(s.describe_range()))
        lines.append(f"{s.key} = {_value(values.get(s.key, s.default))}")
    return "\n".join(lines) + "\n"


def _quote_key(name: str) -> str:
    return tomlkit.key(name).as_string()


def profile_text(name: str, values: dict[str, dict[str, Any]] | None = None) -> str:
    values = values or {}
    parts = [f"\n# ---------------- Profile: {name} ----------------\n"]
    for g in schema.groups():
        if g.scope == "profile":
            parts.append(group_text(g, values.get(g.key, {}), f"profiles.{_quote_key(name)}.{g.key}"))
    return "".join(parts)


def default_text() -> str:
    parts = [HEADER, '\nactive_profile = "Default"\n']
    for g in schema.groups():
        if g.scope == "global":
            parts.append(group_text(g, {}, g.key))
    parts.append(profile_text("Default"))
    return "".join(parts)


def main() -> None:
    target = Path(__file__).resolve().parent.parent.parent / "docs" / "default_settings.toml"
    target.write_text(default_text(), encoding="utf-8")
    print(f"Wrote {target}")


if __name__ == "__main__":
    main()

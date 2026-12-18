"""Reads and writes settings.toml, keeping the user's comments and layout.

The store never crashes on a bad file: if the TOML cannot be parsed it
reports the line number and keeps the last good values. Values that are out
of range or the wrong type are fixed (clamped or reset to default) and
reported as warnings.
"""
from __future__ import annotations

import copy
import hashlib
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import tomlkit
from tomlkit.exceptions import ParseError

from fisch_macro.settings import generate, schema

PROFILE_NAME = re.compile(r"^[A-Za-z0-9 _\-'()]{1,40}$")
NOT_NAME_CHARS = re.compile(r"[^A-Za-z0-9 _\-'()]")
MAX_IMPORT_BYTES = 1_000_000  # a real profile export is a few KB


@dataclass
class LoadResult:
    ok: bool
    error: str = ""
    warnings: list[str] = field(default_factory=list)


class SettingsStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.doc: tomlkit.TOMLDocument | None = None
        self.values: dict[str, Any] = {}        # global groups -> {key: value}
        self.profiles: dict[str, dict[str, Any]] = {}
        self.active_profile = "Default"
        self.last_error = ""
        self.warnings: list[str] = []
        self._last_written_hash = ""
        self._encoding_note = ""

    # ------------------------------------------------------------- loading
    def load(self) -> LoadResult:
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._write_text(generate.default_text())
        text = self._read_text()
        try:
            doc = tomlkit.parse(text)
        except ParseError as exc:
            self.last_error = f"settings.toml line {exc.line}, column {exc.col}: {exc}"
            if self.doc is None:  # first load and already broken: run on defaults
                self.doc = tomlkit.parse(generate.default_text())
                self._read_values(self.doc)
            return LoadResult(False, self.last_error)
        self.doc = doc
        self.last_error = ""
        self._read_values(doc)
        if self._encoding_note:
            self.warnings.append(self._encoding_note)
        self._last_written_hash = _hash(text)
        return LoadResult(True, warnings=list(self.warnings))

    def _read_text(self) -> str:
        """Reads the file as UTF-8 (with or without BOM); falls back to Windows-1252 for old Notepad saves."""
        raw = self.path.read_bytes()
        self._encoding_note = ""
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            self._encoding_note = "settings.toml was not saved as UTF-8, so it was read as Windows-1252."
            return raw.decode("cp1252", errors="replace")

    def changed_on_disk(self) -> bool:
        """True if the file was edited by something other than this store."""
        try:
            return _hash(self._read_text()) != self._last_written_hash
        except OSError:
            return False

    def _read_values(self, doc: tomlkit.TOMLDocument) -> None:
        warnings: list[str] = []
        plain = doc.unwrap()
        self.values = {}
        for g in schema.groups():
            if g.scope == "global":
                self.values[g.key] = _read_group(g, plain.get(g.key, {}), g.key, warnings)
        self.profiles = {}
        for name, prof in (plain.get("profiles") or {}).items():
            if not isinstance(prof, dict):
                continue
            self.profiles[name] = {
                g.key: _read_group(g, prof.get(g.key, {}), f"profiles.{name}.{g.key}", warnings)
                for g in schema.groups() if g.scope == "profile"
            }
        if not self.profiles:
            warnings.append("No profiles found, so a Default profile was added.")
            self._add_profile_to_doc("Default", schema.defaults("profile"))
            self.profiles["Default"] = schema.defaults("profile")
        active = plain.get("active_profile", "Default")
        if active not in self.profiles:
            warnings.append(f'active_profile "{active}" does not exist; using "{next(iter(self.profiles))}".')
            active = next(iter(self.profiles))
        self.active_profile = active
        self.warnings = warnings

    # ------------------------------------------------------------- reading
    def get(self, path: str) -> Any:
        s = schema.setting(path)
        if s.scope == "global":
            return self.values[s.group][s.key]
        return self.profiles[self.active_profile][s.group][s.key]

    def profile_values(self, name: str | None = None) -> dict[str, Any]:
        return copy.deepcopy(self.profiles[name or self.active_profile])

    def profile_names(self) -> list[str]:
        return list(self.profiles)

    # ------------------------------------------------------------- writing
    def set(self, path: str, value: Any, save: bool = True) -> Any:
        s = schema.setting(path)
        value = s.coerce(value)
        if s.scope == "global":
            self.values[s.group][s.key] = value
            table = self._table(s.group)
        else:
            self.profiles[self.active_profile][s.group][s.key] = value
            table = self._table("profiles", self.active_profile, s.group)
        table[s.key] = value
        if save:
            self.save()
        return value

    def set_many(self, changes: dict[str, Any]) -> dict[str, Any]:
        applied = {path: self.set(path, value, save=False) for path, value in changes.items()}
        self.save()
        return applied

    def reset(self, path: str) -> Any:
        return self.set(path, schema.setting(path).default)

    def set_active_profile(self, name: str) -> None:
        if name not in self.profiles:
            raise KeyError(name)
        self.active_profile = name
        self.doc["active_profile"] = name
        self.save()

    def save(self) -> None:
        self._write_text(tomlkit.dumps(self.doc))

    def _write_text(self, text: str) -> None:
        self._last_written_hash = _hash(text)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8", newline="\n")
        # On Windows the target can be briefly locked (antivirus, indexer, an editor reading it).
        for attempt in range(10):
            try:
                tmp.replace(self.path)
                return
            except PermissionError:
                time.sleep(0.05 * (attempt + 1))
        self.path.write_text(text, encoding="utf-8", newline="\n")
        tmp.unlink(missing_ok=True)

    def _table(self, *keys: str):
        node = self.doc
        for key in keys:
            if key not in node:
                node[key] = tomlkit.table(is_super_table=(key == "profiles"))
            node = node[key]
        return node

    # ------------------------------------------------------------ profiles
    def validate_profile_name(self, name: str) -> str:
        name = name.strip()
        if not PROFILE_NAME.match(name):
            raise ValueError("Use 1 to 40 letters, numbers, spaces, dashes, underscores, apostrophes or brackets.")
        if name in self.profiles:
            raise ValueError(f'A profile called "{name}" already exists.')
        return name

    def new_profile(self, name: str, copy_from: str | None = None) -> str:
        name = self.validate_profile_name(name)
        values = self.profile_values(copy_from) if copy_from else schema.defaults("profile")
        self._add_profile_to_doc(name, values)
        self.profiles[name] = values
        self.save()
        return name

    def rename_profile(self, old: str, new: str) -> str:
        new = self.validate_profile_name(new)
        values = self.profiles.pop(old)
        self._remove_profile_from_doc(old)
        self._add_profile_to_doc(new, values)
        self.profiles[new] = values
        if self.active_profile == old:
            self.active_profile = new
            self.doc["active_profile"] = new
        self.save()
        return new

    def delete_profile(self, name: str) -> None:
        if len(self.profiles) <= 1:
            raise ValueError("You need at least one profile.")
        self.profiles.pop(name)
        self._remove_profile_from_doc(name)
        if self.active_profile == name:
            self.active_profile = next(iter(self.profiles))
            self.doc["active_profile"] = self.active_profile
        self.save()

    def export_profile(self, name: str, target: Path) -> None:
        Path(target).write_text(
            "# Fischy Macro profile export. Import it from Settings > Profiles.\n"
            + generate.profile_text(name, self.profiles[name]), encoding="utf-8")

    def import_profile(self, source: Path) -> list[str]:
        """Imports every profile found in a file; renames clashes. Returns the new names."""
        source = Path(source)
        if source.stat().st_size > MAX_IMPORT_BYTES:
            raise ValueError("That file is too big to be a profile export.")
        plain = tomlkit.parse(source.read_text(encoding="utf-8-sig")).unwrap()
        added = []
        for raw_name, prof in (plain.get("profiles") or {}).items():
            if not isinstance(prof, dict):
                continue
            # A shared file may come from anyone, so its profile names get the same rules as names typed in the app.
            name = NOT_NAME_CHARS.sub("", str(raw_name)).strip()[:30] or "Imported"
            warnings: list[str] = []
            values = {g.key: _read_group(g, prof.get(g.key, {}), g.key, warnings)
                      for g in schema.groups() if g.scope == "profile"}
            final = name
            n = 2
            while final in self.profiles:
                final = f"{name} ({n})"
                n += 1
            self._add_profile_to_doc(final, values)
            self.profiles[final] = values
            added.append(final)
        if not added:
            raise ValueError("No [profiles.NAME.*] sections found in that file.")
        self.save()
        return added

    def _add_profile_to_doc(self, name: str, values: dict[str, Any]) -> None:
        block = tomlkit.parse(generate.profile_text(name, values))
        profiles = self._table("profiles")
        profiles[name] = block["profiles"][name]

    def _remove_profile_from_doc(self, name: str) -> None:
        profiles = self._table("profiles")
        if name in profiles:
            del profiles[name]


def _read_group(group: schema.Group, raw: Any, where: str, warnings: list[str]) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for s in group.settings:
        if s.key not in raw:
            out[s.key] = copy.deepcopy(s.default)
            continue
        try:
            value = s.coerce(raw[s.key])
            if value != raw[s.key] and s.type in ("int", "float"):
                warnings.append(f"{where}.{s.key} was outside {s.min} to {s.max}, so it was set to {value}.")
            out[s.key] = value
        except ValueError as exc:
            warnings.append(f"{where}.{s.key}: {exc}. Using the default instead.")
            out[s.key] = copy.deepcopy(s.default)
    return out


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()

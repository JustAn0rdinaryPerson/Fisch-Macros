"""Rod presets: a finished calibration saved as a small file that anyone can load.

A preset holds only what describes the rod itself: how its reel looks (core/reellook.py), how its
bar moves, its Perfect cast timing, the reel fine-tuning, and the colors calibration measured. It
never holds a profile name, fish caught, counts, dates, file paths or anything else about the
person who made it.

Presets come from two places:
- Bundled with the app, in fisch_macro/data/presets/*.json. A rod with a bundled preset starts
  from it, so it only needs a short check (a few catches in a row) instead of a full calibration.
- Exported by you (Export preset under Fishing setup > Rod) and imported by someone else.

Files from other people are untrusted, so loading one checks every value the same way learned.json
is checked (RodState.from_json and ReelLook.from_json), caps the file size, and keeps nothing it
does not know. A preset is plain JSON data: nothing in it is ever run.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path

from fisch_macro.core import rods
from fisch_macro.core.tuning import FISH_KINDS, RodState, _is_hex
from fisch_macro.paths import resource_dir

log = logging.getLogger("fisch_macro")

FORMAT = "fischy-rod-preset"
VERSION = 1
MAX_BYTES = 512 * 1024          # a real preset is about 30 KB; anything far bigger is refused
NAME_MAX = 60


class PresetError(ValueError):
    """A preset file that can't be used; the message is shown to the user as is."""


@dataclass
class Preset:
    rod: str
    enchant: str = ""
    secondary_enchant: str = ""
    affixes: tuple[str, str, str] = ("", "", "")   # Sovereign affixes: twisted, quest, limited pillar
    state: RodState | None = None     # the checked values, as a RodState with nothing personal in it
    source: str = "file"              # "bundled" or "file"

    @property
    def label(self) -> str:
        parts = [self.rod] + [e for e in (self.enchant, self.secondary_enchant, *self.affixes) if e]
        return " + ".join(parts)


def _text(v) -> str:
    return v.strip()[:NAME_MAX] if isinstance(v, str) else ""


def _same(a: str, b: str) -> bool:
    return a.strip().casefold() == b.strip().casefold()


# ------------------------------------------------------------------ making
def export(state: RodState, rod: dict) -> dict:
    """A preset made from a calibrated rod. Raises PresetError if the rod isn't calibrated yet."""
    if not state.look:
        raise PresetError("This rod isn't calibrated yet, so there is nothing to export. Press Calibrate first.")
    look = dict(state.look)
    look["updated_at"] = 0.0         # no dates
    look["reels"] = 0
    look["frames"] = 0
    return {
        "format": FORMAT, "version": VERSION,
        "rod": _text(rod.get("name")), "enchant": _text(rod.get("enchant")),
        "secondary_enchant": _text(rod.get("secondary_enchant")),
        "affixes": [_text(a) for a in rods.affix_names(rod)],
        "look": look,
        "reel": {k: {"sens_factor": round(t.sens_factor, 4), "pred_offset": round(t.pred_offset, 4),
                     "dead_factor": round(t.dead_factor, 4)} for k, t in state.reel.items()},
        "cast": {"pause_s": round(state.cast.pause_s, 4)},
        "push": round(state.push, 4), "fall": round(state.fall, 4), "bar_frac": round(state.bar_frac, 4),
        "bar_colors": list(state.bar_colors), "colors": dict(state.colors),
    }


def save(preset: dict, path: Path) -> None:
    Path(path).write_text(json.dumps(preset, indent=1, sort_keys=True), encoding="utf-8")


# ------------------------------------------------------------------ reading
def parse(text: str, source: str = "file") -> Preset:
    """Reads and checks a preset. Raises PresetError with a plain reason if it can't be used."""
    if len(text.encode("utf-8", "ignore")) > MAX_BYTES:
        raise PresetError("That file is too big to be a rod preset.")
    try:
        d = json.loads(text)
    except ValueError:
        raise PresetError("That file isn't a rod preset (it isn't readable JSON).") from None
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        raise PresetError("That file isn't a Fischy Macro rod preset.")
    if d.get("version") != VERSION:
        raise PresetError("That preset was made by a different version of Fischy Macro. Update the app and try again.")
    rod = _text(d.get("rod"))
    if not rod:
        raise PresetError("That preset doesn't say which rod it is for.")
    reel = d.get("reel") if isinstance(d.get("reel"), dict) else {}
    raw = {   # only the parts a preset may set; everything else (fish, counts, dates) is left out
        "look": d.get("look"),
        "reel": {k: {f: v for f, v in reel[k].items() if f in ("sens_factor", "pred_offset", "dead_factor")}
                 for k in FISH_KINDS if isinstance(reel.get(k), dict)},
        "cast": {"pause_s": (d.get("cast") or {}).get("pause_s")} if isinstance(d.get("cast"), dict) else {},
        "push": d.get("push"), "fall": d.get("fall"), "bar_frac": d.get("bar_frac"),
        "bar_colors": d.get("bar_colors"),
        "colors": {k: v for k, v in (d.get("colors") or {}).items()
                   if isinstance(k, str) and k.startswith(("detection.", "casting.")) and len(k) <= 80
                   and isinstance(v, str) and _is_hex(v)}
        if isinstance(d.get("colors"), dict) else {},
    }
    state = RodState.from_json("preset", raw)      # checks and clamps every value
    if not state.look:
        raise PresetError("That preset has no usable reel look in it.")
    state.bar_frac = min(max(state.bar_frac, 0.0), 1.0)
    return Preset(rod=rod, enchant=_text(d.get("enchant")), secondary_enchant=_text(d.get("secondary_enchant")),
                  affixes=_affixes(d.get("affixes")), state=state, source=source)


def _affixes(v) -> tuple[str, str, str]:
    """The preset's three pillar affixes; anything else (old presets have none) reads as none."""
    items = [_text(a) for a in v[:3]] if isinstance(v, list) else []
    items += [""] * (3 - len(items))
    return items[0], items[1], items[2]


def load(path: Path, source: str = "file") -> Preset:
    path = Path(path)
    try:
        if path.stat().st_size > MAX_BYTES:
            raise PresetError("That file is too big to be a rod preset.")
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise PresetError(f"Couldn't read that file ({exc.__class__.__name__}).") from None
    return parse(text, source)


def presets_dir() -> Path:
    return resource_dir() / "data" / "presets"


def bundled() -> list[Preset]:
    """Every preset that ships with the app. A broken one is skipped with a warning."""
    out = []
    folder = presets_dir()
    if not folder.is_dir():
        return out
    for path in sorted(folder.glob("*.json")):
        try:
            out.append(load(path, "bundled"))
        except PresetError as exc:
            log.warning("Skipped the bundled preset %s: %s", path.name, exc)
    return out


def find(rod: dict, presets: list[Preset] | None = None) -> Preset | None:
    """The best bundled preset for a rod: same rod and enchants first, then the same rod alone."""
    name = _text(rod.get("name"))
    if not name:
        return None
    matches = [p for p in (bundled() if presets is None else presets) if _same(p.rod, name)]
    for p in matches:
        if _same(p.enchant, _text(rod.get("enchant"))) and \
                _same(p.secondary_enchant, _text(rod.get("secondary_enchant"))) and \
                all(_same(a, _text(b)) for a, b in zip(p.affixes, rods.affix_names(rod))):
            return p
    return matches[0] if matches else None


# ------------------------------------------------------------------ using
def apply(state: RodState, preset: Preset) -> None:
    """Puts a preset's values into a rod's learned state. What was learned about fish stays.
    The rod then needs only a short check (see needs_check) before it counts as calibrated."""
    p = preset.state
    state.look = dict(p.look)
    for k in FISH_KINDS:
        t, src = state.reel[k], p.reel[k]
        t.sens_factor, t.pred_offset, t.dead_factor = src.sens_factor, src.pred_offset, src.dead_factor
        t.best, t.since_best = None, 0
    state.cast.pause_s = p.cast.pause_s
    state.push, state.fall, state.bar_frac = p.push, p.fall, p.bar_frac
    state.bar_colors = list(p.bar_colors)
    state.colors = dict(p.colors)
    state.preset = {"from": preset.label, "source": preset.source, "checked": False}
    state.calibrated_at = 0.0
    state.updated_at = time.time()
    state.clamp()


def needs_check(state: RodState | None) -> bool:
    """True if the rod's values came from a preset that hasn't passed its short check yet."""
    return bool(state and state.look and state.preset and not state.preset.get("checked"))


def mark_checked(state: RodState) -> None:
    if state.preset:
        state.preset["checked"] = True


def seed(store, profile: str, key: str, rod: dict) -> Preset | None:
    """If this rod has learned nothing yet and a bundled preset fits it, starts it from the preset."""
    st = store.peek(profile, key)
    if st is not None and (st.look or st.preset):
        return None
    preset = find(rod)
    if preset is None:
        return None
    with store.lock:
        apply(store.state(profile, key), preset)
    store.save_soon()
    log.info("Loaded the bundled preset for %s: a short check replaces full calibration", preset.label)
    return preset

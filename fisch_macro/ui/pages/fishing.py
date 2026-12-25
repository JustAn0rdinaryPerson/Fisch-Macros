"""Fishing setup tabs: Rod (rod and enchant picker with its stats), Cast, shake & reel, and Calibration."""
from __future__ import annotations

import html
import math
import time

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QGridLayout, QHBoxLayout, QMessageBox, QPushButton

from fisch_macro.core import passives, presets, rods, tuning
from fisch_macro.ui.calibration import open_calibration
from fisch_macro.ui.pages.base import Page, SettingsBlock
from fisch_macro.ui.widgets import Card, connect_alive, label, safe_wiki_link

STAT_ROWS = (
    ("lure_speed", "Lure speed", "%", "How fast fish bite. Anything above 99% does nothing extra."),
    ("luck", "Luck", "%", "Chance of rarer fish. Does not change how the macro plays."),
    ("control", "Control", "", "Size of your reel bar. Higher is easier to keep on the fish."),
    ("resilience", "Resilience", "%", "How calm the fish is while reeling. Higher means less jumping."),
    ("progress_speed", "Progress speed", "%", "How fast the reel fills."),
)


def _fmt(value: float, unit: str) -> str:
    if math.isinf(value):
        return ("+" if value > 0 else "-") + "infinite"
    text = f"{value:+g}" if unit else f"{value:+.3g}"
    return f"{text}{unit}"


class RodPanel(Card):
    def __init__(self, ctx, parent=None):
        super().__init__("Combined rod stats", parent)
        self.ctx = ctx
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(4)
        self.values = {}
        for i, (key, name, _unit, tip) in enumerate(STAT_ROWS):
            col = i % 3
            row = (i // 3) * 2
            n = label(name, "StatLabel")
            n.setToolTip(tip)
            v = label("0", "CardTitle")
            v.setToolTip(tip)
            grid.addWidget(n, row, col)
            grid.addWidget(v, row + 1, col)
            self.values[key] = v
        self.max_kg_name = label("Max kg", "StatLabel")
        self.max_kg = label("", "CardTitle")
        grid.addWidget(self.max_kg_name, 2, 2)
        grid.addWidget(self.max_kg, 3, 2)
        bar_tip = ("How wide your reel bar is, as a share of the track: 30% plus the combined control (official "
                   "wiki). Calibration uses it as a reference for the bar sizes it learns.")
        self.bar_name = label("Reel bar", "StatLabel")
        self.bar_name.setToolTip(bar_tip)
        self.bar = label("", "CardTitle")
        self.bar.setToolTip(bar_tip)
        grid.addWidget(self.bar_name, 4, 0)
        grid.addWidget(self.bar, 5, 0)
        self.body.addLayout(grid)
        self.notes = label("", "Muted", wrap=True)
        self.notes.setOpenExternalLinks(True)
        self.body.addWidget(self.notes)
        self.suggest_title = label("Suggested settings for this rod", "StatLabel")
        self.body.addWidget(self.suggest_title)
        self.suggestions = label("", "Tip", wrap=True)
        self.body.addWidget(self.suggestions)
        bar = QHBoxLayout()
        self.apply = QPushButton("Apply suggestions now")
        self.apply.setObjectName("Outline")
        self.apply.clicked.connect(ctx.apply_rod_suggestions)
        bar.addWidget(self.apply)
        bar.addStretch(1)
        src = rods.sources()
        credit = label(f'Stats: <a href="https://fischipedia.org/wiki/Fishing_Rods">official Fisch Wiki</a> '
                       f'({src["rods_retrieved"]}). Edit <code>rods.json</code> when the game changes.', "Faint")
        credit.setOpenExternalLinks(True)
        bar.addWidget(credit)
        self.body.addLayout(bar)
        self.refresh()
        ctx.values_reloaded.connect(self.refresh)
        connect_alive(ctx.setting_changed, self, lambda path, _v: path.startswith("rod.") and self.refresh())

    def refresh(self) -> None:
        c = self.ctx.rod_combo()
        for key, _name, unit, _tip in STAT_ROWS:
            self.values[key].setText(_fmt(getattr(c, key), unit))
        self.max_kg.setText("Infinite" if c.max_kg is None else f"{c.max_kg:,.6g}")
        self.bar.setText(f"{c.bar * 100:.0f}% of the track")
        # rods.json is meant to be edited by hand, so its text is escaped and only wiki links are made clickable.
        notes = [html.escape(n) for n in c.notes]
        for e in c.enchants:
            if not e.affects_reel:
                notes.append(html.escape(f"{e.name}: {e.effect}"))
        notes += [html.escape(f"Passive. {line}") for line in passives.describe(c.rod.name, c.rod.progress_speed)]
        link = safe_wiki_link(c.rod.wiki, f"{c.rod.name} on the Fisch Wiki")
        if link:
            notes.append(f"{link} (abilities, how to get it)")
        self.notes.setText("<br>".join(notes))
        sug = rods.suggest(c)
        self.suggestions.setText("\n".join(sug.reasons))
        self.apply.setVisible(not self.ctx.get("rod.auto_tune"))


class LearningPanel(Card):
    """What the macro has learned about the rod in use, with Calibrate and Reset."""

    def __init__(self, ctx, parent=None):
        super().__init__("Self-tuning for this rod", parent)
        self.ctx = ctx
        self.status = label("", "Muted", wrap=True)
        self.body.addWidget(self.status)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(4)
        for c, text in enumerate(("Fish kind", "Reels", "Caught", "Sensitivity", "Prediction", "Dead zone")):
            grid.addWidget(label(text, "StatLabel"), 0, c)
        self.cells: dict[str, list] = {}
        for r, kind in enumerate(tuning.FISH_KINDS, start=1):
            row = [label(tuning.KIND_LABELS[kind])] + [label("") for _ in range(5)]
            for c, w in enumerate(row):
                grid.addWidget(w, r, c)
            self.cells[kind] = row
        self.body.addLayout(grid)
        self.fish_title = label("Fish caught with this rod", "StatLabel")
        self.body.addWidget(self.fish_title)
        self.fish = label("", "Muted", wrap=True)
        self.body.addWidget(self.fish)
        bar = QHBoxLayout()
        self.calibrate = QPushButton("Calibrate")
        self.calibrate.setObjectName("Primary")
        self.calibrate.setToolTip("Learns this rod's reel (bar sizes, colors and symbols) and fishes until it "
                                  "catches enough in a row. Opens the calibration window.")
        self.calibrate.clicked.connect(lambda: open_calibration(ctx, self.window()))
        self.export = QPushButton("Export preset…")
        self.export.setObjectName("Outline")
        self.export.setToolTip("Saves this rod's calibration as a small preset file to share. It holds only how "
                               "the rod's reel looks and moves: no profile name, fish, dates or anything about you.")
        self.export.clicked.connect(self._export)
        self.import_ = QPushButton("Load preset…")
        self.import_.setObjectName("Outline")
        self.import_.setToolTip("Loads a rod preset file someone shared. This rod then needs only a quick check "
                                "instead of a full calibration.")
        self.import_.clicked.connect(self._import)
        reset = QPushButton("Reset learned values")
        reset.setObjectName("Danger")
        reset.clicked.connect(self._reset)
        bar.addWidget(self.calibrate)
        bar.addWidget(self.export)
        bar.addWidget(self.import_)
        bar.addWidget(reset)
        bar.addStretch(1)
        self.body.addLayout(bar)
        ctx.learned_changed.connect(self.refresh)
        ctx.values_reloaded.connect(self.refresh)
        connect_alive(ctx.setting_changed, self,
                      lambda path, _v: path.startswith(("rod.", "reel.", "learning.")) and self.refresh())
        connect_alive(ctx.controller.running_changed, self, lambda _r: self.refresh())
        self.refresh()

    def _export(self) -> None:
        rod = (self.ctx.get("rod.name") or "rod").replace(" ", "-")
        safe = "".join(c for c in rod if c.isalnum() or c in "-_") or "rod"
        path, _ = QFileDialog.getSaveFileName(self, "Export rod preset", str(Path.home() / f"{safe}.fischy-preset.json"),
                                              "Rod presets (*.json)")
        if not path:
            return
        try:
            self.ctx.export_preset(Path(path))
        except presets.PresetError as exc:
            QMessageBox.warning(self, "Export preset", str(exc))
        except OSError as exc:
            QMessageBox.warning(self, "Export preset", f"Couldn't save the file: {exc.strerror or exc}")
        else:
            QMessageBox.information(self, "Export preset", "Saved. Anyone can load it with Load preset… under "
                                    "Fishing setup > Rod. It holds nothing personal.")

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load rod preset", str(Path.home()), "Rod presets (*.json)")
        if not path:
            return
        try:
            preset = presets.load(Path(path))
        except presets.PresetError as exc:
            QMessageBox.warning(self, "Load preset", str(exc))
            return
        rod = self.ctx.get("rod.name") or ""
        if preset.rod.casefold() != rod.casefold() and QMessageBox.question(
                self, "Load preset", f"This preset is for {preset.rod}, but this profile uses {rod or 'no rod'}. "
                "Load it anyway?") != QMessageBox.Yes:
            return
        if self.ctx.rod_calibrated() and QMessageBox.question(
                self, "Load preset", "This replaces how the macro reads this rod's reel and its reel fine-tuning. "
                "Fish it has seen stay. Carry on?") != QMessageBox.Yes:
            return
        self.ctx.import_preset(preset)

    def _reset(self) -> None:
        if QMessageBox.question(self, "Reset learned values",
                                f"Forget everything the macro learned for {self.ctx.get('rod.name')} on this "
                                "profile? Your own settings stay as they are.") == QMessageBox.Yes:
            self.ctx.reset_learning()

    def refresh(self) -> None:
        st = self.ctx.current_tuning()
        mode = self.ctx.get("learning.mode")
        running = self.ctx.controller.running
        self.calibrate.setEnabled(not running)
        self.import_.setEnabled(not running)
        self.export.setEnabled(bool(st and st.look) and not presets.needs_check(st))
        self.calibrate.setText("Quick check" if presets.needs_check(st) else "Calibrate")
        reel = {"sensitivity": self.ctx.get("reel.sensitivity"), "prediction": self.ctx.get("reel.prediction"),
                "dead_zone_px": self.ctx.get("reel.dead_zone_px")}
        parts = []
        if st is not None and st.preset:
            src = "bundled with the app" if st.preset.get("source") == "bundled" else "loaded from a file"
            done = "passed its quick check" if st.preset.get("checked") else \
                "needs a quick check (press Quick check)"
            parts.append(f"Started from the preset for {st.preset.get('from', '')} ({src}); it {done}.")
        if st is not None and st.look:
            from fisch_macro.core.reellook import ReelLook
            look = ReelLook.from_json(st.look)
            if look is not None:
                parts.append(f"Reel learned from {look.reels} reels: {look.summary()}. It reads "
                             f"{look.score * 100:.0f}% of reel frames.")
        if st is None or not (st.updated_at or st.calibrated_at):
            parts.append("Nothing learned yet. Press Calibrate for a quick start, or just fish: "
                         "the macro tunes itself as it goes.")
        else:
            if st.calibrated_at:
                parts.append("Calibrated " + time.strftime("%Y-%m-%d %H:%M", time.localtime(st.calibrated_at)) + ".")
            if st.cast.casts:
                parts.append(f"Perfect casts: {st.cast.perfect} of {st.cast.casts} "
                             f"(lets go after {st.cast.pause_s * 1000:.0f} ms at the top).")
            if st.physics_samples:
                parts.append(f"Bar measured on {st.physics_samples} stretches: holding speeds it up by "
                             f"{st.push:.2f}, letting go by {st.fall:.2f} (track widths per second², "
                             "used by the Smart controller).")
            if st.bar_colors:
                parts.append("Reel bar scanned: colors " + ", ".join(st.bar_colors) + ".")
            if st.bar_frac:
                expected = rods.bar_fraction(self.ctx.rod_combo().control)
                text = f"Reel bar measured at {st.bar_frac * 100:.0f}% of the track"
                if abs(st.bar_frac - expected) > 0.06:
                    text += (f", but this rod and enchant should give {expected * 100:.0f}%. "
                             "Check the rod and enchant picked above")
                parts.append(text + ".")
        if mode == "locked":
            parts.append("Learned values are locked: used, but not changed.")
        elif mode == "off":
            parts.append("Self-tuning is off: your settings are used exactly.")
        self.status.setText(" ".join(parts))

        for kind, row in self.cells.items():
            t = st.reel[kind] if st else None
            if not t or not t.reels or mode == "off":
                for w in row[1:]:
                    w.setText("–")
                if t and t.reels:
                    row[1].setText(str(t.reels))
                continue
            vals = tuning.RodTuner._apply(reel, t)
            row[1].setText(str(t.reels))
            row[2].setText(f"{t.success * 100:.0f}%")
            row[3].setText(_delta(vals["sensitivity"], reel["sensitivity"]))
            row[4].setText(_delta(vals["prediction"], reel["prediction"]))
            row[5].setText(_delta(vals["dead_zone_px"], reel["dead_zone_px"], " px"))

        fish = sorted((st.fish.items() if st else []), key=lambda kv: (-kv[1].caught, kv[0]))
        if not fish:
            self.fish.setText("None yet. Names are read from the catch message when Read fish names is on.")
        else:
            lines = []
            for name, f in fish[:12]:
                kind = max(f.kinds, key=f.kinds.get) if f.kinds else ""
                extra = f", heaviest {f.heaviest_kg:g} kg" if f.heaviest_kg else ""
                extra += f", usually {tuning.KIND_LABELS[kind].lower()}" if kind in tuning.KIND_LABELS else ""
                lines.append(html.escape(f"{name}: {f.caught} caught{extra}"))
            if len(fish) > 12:
                lines.append(f"…and {len(fish) - 12} more in History.")
            self.fish.setText("<br>".join(lines))


def _delta(value: float, base: float, unit: str = "") -> str:
    text = f"{value:g}{unit}"
    if abs(value - base) > 1e-6:
        text += f" ({value - base:+.2g})"
    return text


class RodPage(Page):
    """Fishing setup > Rod: the rod and its enchants, its combined stats and the calibration banner."""

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Rod", "Pick your rod and enchants: the macro tunes itself to their combined stats.",
                         max_width=980, parent=parent)
        self.banner = Card("This rod isn't calibrated yet")
        self.banner_text = label("", "Muted", wrap=True)
        self.banner.body.addWidget(self.banner_text)
        self.banner_go = go = QPushButton("Calibrate now")
        go.setObjectName("Primary")
        go.clicked.connect(lambda: open_calibration(ctx, self.window()))
        row = QHBoxLayout()
        row.addWidget(go)
        row.addStretch(1)
        self.banner.body.addLayout(row)
        self.content.addWidget(self.banner)
        top = SettingsBlock(ctx, ["rod"])
        self.content.addWidget(top)
        self._rod_block = top
        self._rod_rows = top.rows
        self._sync_enchant_rows()
        ctx.values_reloaded.connect(self._sync_enchant_rows)
        connect_alive(ctx.setting_changed, self,
                      lambda path, _v: path == "rod.enchant" and self._sync_enchant_rows())
        self.content.addWidget(RodPanel(ctx))
        self.add_view_toggle()
        self.content.addStretch(1)
        refresh = self._refresh_banner
        ctx.learned_changed.connect(refresh)
        ctx.values_reloaded.connect(refresh)
        connect_alive(ctx.setting_changed, self, lambda path, _v: path.startswith("rod.") and refresh())
        refresh()

    def _sync_enchant_rows(self, *_a) -> None:
        """A Sovereign enchant takes both enchant slots and opens the three affix pillars, so only the
        pickers that fit the rod's setup are shown. Northstar and Eldritch fill both slots without affixes."""
        e = rods.find_enchant(self.ctx.get("rod.enchant"))
        keeperbound = e is not None and e.sovereign
        affixes = {f"rod.affix_{p}" for p in rods.PILLARS}
        self._rod_block.off = set() if keeperbound else affixes
        if e is not None and e.fills_both:
            self._rod_block.off = self._rod_block.off | {"rod.secondary_enchant"}
        self._rod_block.apply_view()

    def _refresh_banner(self, *_a) -> None:
        quick = self.ctx.preset_check_pending()
        self.banner.setVisible(quick or not self.ctx.rod_calibrated())
        if quick:
            self.banner.title.setText("Quick check for this rod")
            self.banner_text.setText(
                "This rod starts from a preset (a finished calibration), so it only needs a quick check: the "
                f"macro fishes until it catches {self.ctx.get('learning.preset_check_streak')} in a row. "
                "Takes a minute or two.")
            self.banner_go.setText("Quick check now")
        else:
            self.banner.title.setText("This rod isn't calibrated yet")
            self.banner_text.setText(
                "Calibrate once per rod: the macro learns this rod's reel bar (sizes, colors and symbols) and keeps "
                f"fishing until it catches {self.ctx.get('learning.calibration_streak')} in a row (the Calibration "
                "goal on the Calibration tab). Takes a few minutes.")
            self.banner_go.setText("Calibrate now")


class TuningPage(Page):
    """Fishing setup > Cast, shake & reel."""

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Cast, shake & reel", "How the macro casts, shakes and reels. Most of these tune "
                         "themselves from your rod; the i button explains each one.", max_width=980, parent=parent)
        self.block = SettingsBlock(ctx, ["casting", "shake", "reel", "skills"])
        self.content.addWidget(self.block)
        self.add_view_toggle()
        self.content.addStretch(1)


class CalibrationPage(Page):
    """Fishing setup > Calibration: what the macro has learned about each rod, and how it learns."""

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Calibration", "What the macro has learned about this rod, and how it keeps "
                         "learning while it fishes.", max_width=980, parent=parent)
        self.content.addWidget(LearningPanel(ctx))
        self.block = SettingsBlock(ctx, ["learning"])
        self.content.addWidget(self.block)
        self.add_view_toggle()
        self.content.addStretch(1)

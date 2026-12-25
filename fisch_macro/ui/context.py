"""Shared app state: settings, history, the session and the signals the pages listen to."""
from __future__ import annotations

import logging
from collections import deque

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

from fisch_macro import paths
from fisch_macro.core import logbus, rods
from fisch_macro.core.tuning import LearningStore, RodTuner
from fisch_macro.core.engine import DemoEngine, FishingEngine, SessionController
from fisch_macro.core.history import History
from fisch_macro.core.power import PowerBook
from fisch_macro.core.hotkeys import GlobalHotkeys
from fisch_macro.settings import schema
from fisch_macro.settings.store import SettingsStore
from fisch_macro.ui import theme

log = logging.getLogger("fisch_macro")
OPTIMAL_FPS = 60                 # Roblox draws 60 frames a second unless its frame cap was raised
CLEAN_EVERY_MS = 10 * 60 * 1000  # screenshot clean up while a session runs (debug shots are on by default)


class AppContext(QObject):
    setting_changed = Signal(str, object)   # path, value
    values_reloaded = Signal()              # many values changed (profile switch, file edit, rod tuning)
    profiles_changed = Signal()
    palette_changed = Signal(object)
    settings_problem = Signal(str)          # empty string clears the banner
    history_changed = Signal()
    learned_changed = Signal()              # the self-tuning values changed (a catch, reset, calibration)
    power_changed = Signal(object)          # dict: a rod's power level was read or refilled
    calibration_progress = Signal(object)   # dict, see SessionController.calibration_info

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bus = logbus.LogBus(self)
        self.log_lines: deque[str] = deque(maxlen=500)   # survives UI rebuilds (theme change)
        self.bus.line.connect(lambda text, level: self.log_lines.append(text))
        self.store = SettingsStore(paths.settings_file())
        result = self.store.load()
        logbus.setup(self.bus, self.store.get("general.log_level"))
        self._migrate()
        self.history = History(paths.history_file())
        self.learning = LearningStore(paths.learned_file())
        self.power = PowerBook(paths.power_file())
        self.controller = SessionController(self._make_engine(), self.active_profile, self)
        self.controller.make_tuner = self._make_tuner
        self.controller.make_watch = self._make_watch
        self.controller.preflight = self.start_problems
        self.controller.catch_recorded.connect(self._catch_recorded)
        self.controller.calibration_ended.connect(self._calibration_ended)
        self.controller.calibration_progress.connect(self.calibration_progress)
        self.controller.power_read.connect(self._power_read)
        self._pending_engine = False
        self.controller.session_ended.connect(self._session_ended)
        self.controller.running_changed.connect(self._running_changed)
        self._cleaning = None
        self._clean_timer = QTimer(self)
        self._clean_timer.setInterval(CLEAN_EVERY_MS)
        self._clean_timer.timeout.connect(self._clean_while_running)
        self.controller.running_changed.connect(self._running_changed_clean)
        self.hotkeys = GlobalHotkeys()
        self.actions: dict[str, callable] = {}
        self._pending_reload = False
        self.palette = self.build_palette()

        self.watcher = QFileSystemWatcher(self)
        self._watch()
        self.watcher.fileChanged.connect(self._file_changed)
        self._initial_problem = result.error or "; ".join(result.warnings)
        from fisch_macro.ui.discord_bot import DiscordBridge
        self.discord = DiscordBridge(self, self)
        self.notifier = self.discord.hub       # the bot's channels when set up, else the webhook
        from fisch_macro.ui.appraise import AppraiseRunner
        self.appraise = AppraiseRunner(self, self)
        from fisch_macro.core.progress import ProgressBook
        from fisch_macro.ui.bookscan import BookScanRunner
        self.progress_book = ProgressBook()
        self.bookscan = BookScanRunner(self, self.progress_book, self)
        from fisch_macro.ui.alerts import AlertsController
        self.alerts = AlertsController(self, self)
        self.alerts.sync()

    # ------------------------------------------------------------ helpers
    def build_palette(self) -> theme.Palette:
        return theme.build_palette(self.store.get("appearance.accent_color"))

    def active_profile(self):
        return self.store.active_profile, self.store.profile_values()

    def _make_engine(self) -> FishingEngine:
        if self.store.get("general.engine") == "demo":
            return DemoEngine()
        from fisch_macro.core.live_engine import LiveEngine
        return LiveEngine()

    def apply_engine_mode(self) -> None:
        """Uses the engine picked in Fishing mode. Waits for the session to stop if one is running."""
        if self.controller.running:
            self._pending_engine = True
            return
        self._pending_engine = False
        engine = self._make_engine()
        if type(engine) is not type(self.controller.engine):
            self.controller.set_engine(engine)
            log.info("Fishing mode: %s", "demo (no input is sent)" if engine.demo else "real fishing")
        self.controller.stats_changed.emit()

    def _make_watch(self):
        from fisch_macro.core import gamewatch, win32
        return gamewatch.GameWatch(win32.find_roblox)

    def _make_tuner(self, name: str, profile: dict, calibrating: bool):
        if self.controller.engine.demo:
            return None     # demo catches are made up, so nothing is learned from them
        from fisch_macro.core import presets
        from fisch_macro.core.tuning import combo_key
        presets.seed(self.learning, name, combo_key(profile), profile.get("rod", {}))
        return RodTuner(self.learning, name, profile, calibrating)

    def _migrate(self) -> None:
        """One-time changes for settings saved by older versions. Each runs once (see migrations.json)."""
        import json
        path = paths.data_dir() / "migrations.json"
        try:
            done = set(json.loads(path.read_text("utf-8")))
        except (OSError, ValueError, TypeError):
            done = set()
        if "smart-controller" not in done:
            # Rod tuning used to pick Proportional or PD. Smart replaces both; Simple, picked by hand, stays.
            changed = False
            for name in self.store.profile_names():
                reel = self.store.profiles[name].get("reel", {})
                if reel.get("controller") in ("proportional", "pd"):
                    reel["controller"] = "smart"
                    self.store._table("profiles", name, "reel")["controller"] = "smart"
                    log.info("Profile \"%s\" now uses the Smart reel controller", name)
                    changed = True
            if changed:
                self.store.save()
            done.add("smart-controller")
        if "debug-shots-default" not in done:
            # Debug screenshots are now on by default with the best capture rate (60 fps), in every
            # profile once. Anyone can switch them off again in Fishing > Detection.
            for name in self.store.profile_names():
                det = self.store.profiles[name].get("detection", {})
                table = self.store._table("profiles", name, "detection")
                for key, value in (("debug_screenshots", True), ("fps", OPTIMAL_FPS)):
                    det[key] = value
                    table[key] = value
                log.info("Profile \"%s\" now saves debug screenshots at %d fps", name, OPTIMAL_FPS)
            if self.store.profile_names():
                self.store.save()
            done.add("debug-shots-default")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(sorted(done)), "utf-8")
        except OSError as exc:
            log.warning("Could not save migrations.json: %s", exc)

    def current_tuning(self):
        """The learned values for the active profile's rod and enchants, or None if nothing yet."""
        from fisch_macro.core.tuning import combo_key
        return self.learning.peek(self.store.active_profile, combo_key(self.store.profile_values()))

    def save_bar_scan(self, colors: list[str], frac: float) -> None:
        """A reel bar scan from Freeze screen, kept with what was learned for this profile's rod."""
        from fisch_macro.core.tuning import RodTuner
        RodTuner(self.learning, self.store.active_profile, self.store.profile_values()).save_bar_scan(colors, frac)
        self.learned_changed.emit()

    def calibrate(self, watch: bool = False, full: bool = False) -> bool:
        """Starts a calibration run: it learns this rod's reel (with you reeling the first few fish
        when watch is on) and fishes until it catches the goal in a row. False if it can't start."""
        if self.controller.running:
            return False
        if self.controller.engine.demo:
            log.warning("Calibration needs Real fishing. Switch Fishing mode in Settings > App & window.")
            return False
        self.controller.start(calibrate=True, watch=watch, full=full)
        return True

    def start_problems(self) -> list:
        """What stops real fishing from starting (see health.start_problems)."""
        from fisch_macro.core import health
        return health.start_problems(self.get)

    def rod_calibrated(self) -> bool:
        """True once the active profile's rod has finished a calibration, or has a learned reel look
        (from a preset counts too). Only resetting what was learned makes it False again. A finished
        calibration counts even when it learned no reel look: with a fast lure (a lure potion) the
        fish can come in without the usual minigame to learn from."""
        st = self.current_tuning()
        return bool(st and (st.look or st.calibrated_at))

    # ------------------------------------------------------------ rod presets
    def seed_preset(self) -> None:
        """Starts the active rod from a bundled preset if it has learned nothing yet."""
        from fisch_macro.core import presets
        from fisch_macro.core.tuning import combo_key
        values = self.store.profile_values()
        if presets.seed(self.learning, self.store.active_profile, combo_key(values), values.get("rod", {})):
            self.learned_changed.emit()

    def preset_check_pending(self) -> bool:
        """The active rod runs on a preset that hasn't had its short check yet."""
        from fisch_macro.core import presets
        return presets.needs_check(self.current_tuning())

    def export_preset(self, path) -> None:
        """Saves the active rod's calibration as a preset file. Raises presets.PresetError."""
        from fisch_macro.core import presets
        st = self.current_tuning()
        if st is None:
            raise presets.PresetError("This rod isn't calibrated yet, so there is nothing to export. "
                                      "Press Calibrate first.")
        with self.learning.lock:
            data = presets.export(st, self.store.profile_values().get("rod", {}))
        presets.save(data, path)
        log.info("Exported a preset for %s to %s", data["rod"], getattr(path, "name", path))

    def import_preset(self, preset) -> None:
        """Puts a checked preset (presets.load) on the active rod; it then needs only a short check."""
        from fisch_macro.core import presets
        from fisch_macro.core.tuning import combo_key
        key = combo_key(self.store.profile_values())
        with self.learning.lock:
            presets.apply(self.learning.state(self.store.active_profile, key), preset)
        self.learning.save()
        log.info("Loaded the preset for %s. Calibrate runs a quick check of it.", preset.label)
        self.learned_changed.emit()

    def reset_learning(self) -> None:
        from fisch_macro.core.tuning import combo_key
        key = combo_key(self.store.profile_values())
        self.learning.reset(self.store.active_profile, key)
        try:      # the rod's reference shots go with what was learned from them
            import shutil
            from fisch_macro.core import shots
            folder = shots.rod_folder(self.store.active_profile, key)
            if folder.is_dir():
                shutil.rmtree(folder)
        except OSError as exc:
            log.warning("Could not delete the rod's reference shots: %s", exc)
        log.info("Forgot everything learned for %s on profile \"%s\"", self.get("rod.name"), self.store.active_profile)
        self.learned_changed.emit()

    def _catch_recorded(self, rec) -> None:
        name, profile = self.controller.stats.profile, self.controller.profile
        r = profile.get("rod", {})
        enchants = " + ".join(rods.enchant_names(r))
        self.history.add_catch(rec, name, r.get("name", ""), enchants, self.controller.engine.demo)
        self.history_changed.emit()
        self.learned_changed.emit()

    def _power_read(self, info: dict) -> None:
        """The engine read (or refilled) the power of the rod in hand: kept under the session's rod."""
        rod = self.controller.profile.get("rod", {}).get("name", "")
        if not rod:
            return
        self.power.record(rod, info["power"], info.get("catches"))
        self.power_changed.emit(dict(info, rod=rod))

    def _calibration_ended(self, tuner, complete: bool) -> None:
        if complete and tuner.state.preset:
            from fisch_macro.core import presets
            with self.learning.lock:
                presets.mark_checked(tuner.state)
            log.info("The preset passed its check.")
        if not complete:
            log.info("Calibration stopped early, so no colors were saved. What it learned so far is kept.")
            self.learned_changed.emit()
            return
        colors = tuner.finish_calibration()
        if colors and tuner.profile_name == self.store.active_profile:
            self.store.set_many(colors)
            self.values_reloaded.emit()
        for path, value in colors.items():
            log.info("Calibration measured %s: %s", schema.setting(path).name, value)
        log.info("Calibration finished. Press Start to fish; the macro keeps fine-tuning as it goes.")
        self.learned_changed.emit()

    def get(self, path: str):
        return self.store.get(path)

    def startup_messages(self) -> None:
        if not self.controller.engine.demo:
            self.seed_preset()
        if self.store.get("screenshots.auto_clean"):
            self.clean_screenshots(quiet=True)
        if self._initial_problem:
            self.settings_problem.emit(self._initial_problem)
            log.warning("Settings: %s", self._initial_problem)

    # ------------------------------------------------------------ changes
    def set(self, path: str, value) -> None:
        if self.store.last_error:
            self.settings_problem.emit(
                "settings.toml has a mistake, so changes in the app are not saved until it is fixed. "
                + self.store.last_error)
            return
        value = self.store.set(path, value)
        log.debug("Setting %s = %r", path, value)
        self.setting_changed.emit(path, value)
        self._react(path)

    def _react(self, path: str) -> None:
        if path == "appearance.accent_color":
            self.palette = self.build_palette()
            self.palette_changed.emit(self.palette)
        elif path == "general.log_level":
            logbus.set_level(self.store.get(path))
        elif path == "general.engine":
            self.apply_engine_mode()
        elif path.startswith("hotkeys."):
            self.register_hotkeys()
        elif path.startswith("rod.") and path != "rod.auto_tune":
            if self.store.get("rod.auto_tune"):
                self.apply_rod_suggestions()
            if (path in ("rod.name", "rod.enchant", "rod.secondary_enchant") or path.startswith("rod.affix_")) and not self.controller.engine.demo:
                self.seed_preset()
        elif path == "rod.auto_tune" and self.store.get(path):
            self.apply_rod_suggestions()

    def rod_settings(self) -> dict:
        """The active profile's "rod" settings (rod, enchants, affixes, infusion)."""
        return {s.key: self.get(s.path) for s in schema.group("rod").settings}

    def rod_combo(self) -> rods.Combined:
        return rods.combine_profile(self.rod_settings())

    def apply_rod_suggestions(self) -> None:
        sug = rods.suggest(self.rod_combo())
        self.store.set_many(sug.values)
        log.info("Tuned settings for %s", self.get("rod.name"))
        for reason in sug.reasons:
            log.debug("  %s", reason)
        self.values_reloaded.emit()

    def switch_profile(self, name: str) -> None:
        if name == self.store.active_profile:
            return
        if self.controller.running:
            self.controller.stop("profile changed")
        self.store.set_active_profile(name)
        log.info("Switched to profile \"%s\"", name)
        if not self.controller.engine.demo:
            self.seed_preset()
        self.values_reloaded.emit()
        self.profiles_changed.emit()

    # ------------------------------------------------------------ hotkeys
    def register_hotkeys(self) -> list[str]:
        names = {s.key: s.name for s in schema.group("hotkeys").settings}
        bindings = {names[k]: (self.get(f"hotkeys.{k}"), a) for k, a in self.actions.items()}
        return self.hotkeys.register(bindings)

    # -------------------------------------------------------- file watching
    def _watch(self) -> None:
        f = str(self.store.path)
        if f not in self.watcher.files():
            self.watcher.addPath(f)

    def _file_changed(self, _path: str) -> None:
        # Editors often replace the file, which drops the watch; re-add after a moment.
        QTimer.singleShot(250, self._check_file)

    def _check_file(self) -> None:
        self._watch()
        if not self.store.path.exists() or not self.store.changed_on_disk():
            return
        if self.controller.running:
            self._pending_reload = True
            log.info("settings.toml changed; the changes apply when you stop the macro.")
            return
        self.reload_from_disk()

    def reload_from_disk(self) -> None:
        self._pending_reload = False
        result = self.store.load()
        if not result.ok:
            self.settings_problem.emit(f"Could not read your edit: {result.error}. Still using the last good settings.")
            log.warning("settings.toml: %s", result.error)
            return
        self.settings_problem.emit("; ".join(result.warnings))
        log.info("Loaded your edits from settings.toml")
        new_palette = self.build_palette()
        if new_palette != self.palette:
            self.palette = new_palette
            self.palette_changed.emit(new_palette)
        logbus.set_level(self.store.get("general.log_level"))
        self.register_hotkeys()
        self.apply_engine_mode()
        self.values_reloaded.emit()
        self.profiles_changed.emit()

    # ------------------------------------------------------------ session
    def _running_changed(self, running: bool) -> None:
        if not running and self._pending_reload:
            self.reload_from_disk()
        if not running and (self._pending_engine or
                            (self.store.get("general.engine") == "demo") != self.controller.engine.demo):
            self.apply_engine_mode()

    def _running_changed_clean(self, running: bool) -> None:
        """Keeps the screenshots folder under its size limit during long runs, not only at the end."""
        if running:
            self._clean_timer.start()
        else:
            self._clean_timer.stop()

    def _clean_while_running(self) -> None:
        if not self.store.get("screenshots.auto_clean"):
            return
        if self._cleaning and self._cleaning.is_alive():
            return
        import threading
        self._cleaning = threading.Thread(target=self.clean_screenshots, kwargs={"quiet": True},
                                          name="screenshot-clean", daemon=True)
        self._cleaning.start()

    def _session_ended(self, stats, reason: str) -> None:
        self.alert_discord(stats, reason)
        if not self.controller.terminus:         # its bosses aren't counted as catches: nothing to keep
            self.history.add(stats, reason, demo=self.controller.engine.demo)
        self.history_changed.emit()
        self.learned_changed.emit()
        if self.store.get("screenshots.auto_clean"):
            self.clean_screenshots(quiet=True)

    def alert_discord(self, stats, reason: str) -> bool:
        """Sends the Discord alert for a stopped session if Discord alert asks for it."""
        mode = self.get("goals.discord")
        if mode == "off" or (mode == "goals" and not (self.controller.goal_reached or self.controller.trouble)):
            return False
        if self.controller.engine.demo or self.controller.calibrating:
            return False
        from fisch_macro.discord.hub import DiscordHub
        if isinstance(self.notifier, DiscordHub) and self.notifier.config.ready:
            return False        # the bot posts the stop and the goal in #macro-status and #goals-and-streaks
        mins = int(stats.elapsed() // 60)
        head = ("Goal reached" if self.controller.goal_reached else
                "Roblox problem" if self.controller.trouble else "Parallax stopped")
        text = (f"**{head}:** {reason}.\nCaught {stats.caught} fish in {mins // 60} h {mins % 60} min"
                + (f" with {stats.rod}." if stats.rod else "."))
        return self.notifier.post(text, wait=True)      # sent a moment later if an event alert just went out

    # ------------------------------------------------------------ screenshots
    def kept_rod_folders(self) -> set[str]:
        """Reference shot folders of every rod that still has a learned reel look."""
        from fisch_macro.core import shots
        keep = set()
        with self.learning.lock:
            for profile, combos in self.learning.data.items():
                for key, st in combos.items():
                    if st.look:
                        keep.add(shots.rod_folder(profile, key).name)
        return keep

    def clean_screenshots(self, quiet: bool = False) -> tuple[int, int]:
        """Clean up with the Screenshots settings. Returns (files deleted, bytes freed)."""
        from fisch_macro.core import shots
        try:
            n, freed = shots.clean_up(float(self.store.get("screenshots.keep_days") or 0),
                                      float(self.store.get("screenshots.max_mb") or 0), self.kept_rod_folders())
        except OSError as exc:
            log.warning("Could not clean up screenshots: %s", exc)
            return 0, 0
        if n and not quiet:
            log.info("Cleaned up %d screenshots (%s)", n, shots.human_size(freed))
        elif n:
            log.debug("Cleaned up %d old screenshots (%s)", n, shots.human_size(freed))
        return n, freed

    def shutdown(self) -> None:
        if self.controller.running:
            self.controller.stop("app closed")
        self.alerts.shutdown()
        self.discord.shutdown()
        self.hotkeys.unregister_all()
        self.learning.flush()
        self.history.close()

"""Shared app state: settings, history, the session and the signals the pages listen to."""
from __future__ import annotations

import logging
from collections import deque

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

from fisch_macro import paths
from fisch_macro.core import logbus, rods
from fisch_macro.core.engine import DemoEngine, FishingEngine, SessionController
from fisch_macro.core.history import History
from fisch_macro.core.hotkeys import GlobalHotkeys
from fisch_macro.settings import schema
from fisch_macro.settings.store import SettingsStore
from fisch_macro.ui import theme

log = logging.getLogger("fisch_macro")


class AppContext(QObject):
    setting_changed = Signal(str, object)   # path, value
    values_reloaded = Signal()              # many values changed (profile switch, file edit, rod tuning)
    profiles_changed = Signal()
    palette_changed = Signal(object)
    settings_problem = Signal(str)          # empty string clears the banner
    history_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bus = logbus.LogBus(self)
        self.log_lines: deque[str] = deque(maxlen=500)   # survives UI rebuilds (theme change)
        self.bus.line.connect(lambda text, level: self.log_lines.append(text))
        self.store = SettingsStore(paths.settings_file())
        result = self.store.load()
        logbus.setup(self.bus, self.store.get("general.log_level"))
        self.history = History(paths.history_file())
        self.controller = SessionController(self._make_engine(), self.active_profile, self)
        self._pending_engine = False
        self.controller.session_ended.connect(self._session_ended)
        self.controller.running_changed.connect(self._running_changed)
        self.hotkeys = GlobalHotkeys()
        self.actions: dict[str, callable] = {}
        self._pending_reload = False
        self.palette = theme.PALETTES[self.store.get("general.theme")]

        self.watcher = QFileSystemWatcher(self)
        self._watch()
        self.watcher.fileChanged.connect(self._file_changed)
        self._initial_problem = result.error or "; ".join(result.warnings)

    # ------------------------------------------------------------ helpers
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

    def get(self, path: str):
        return self.store.get(path)

    def startup_messages(self) -> None:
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
        if path == "general.theme":
            self.palette = theme.PALETTES[self.store.get(path)]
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
        elif path == "rod.auto_tune" and self.store.get(path):
            self.apply_rod_suggestions()

    def rod_combo(self) -> rods.Combined:
        return rods.combine(self.get("rod.name"), self.get("rod.enchant"), self.get("rod.secondary_enchant"))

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
        new_palette = theme.PALETTES[self.store.get("general.theme")]
        if new_palette is not self.palette:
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

    def _session_ended(self, stats, reason: str) -> None:
        self.history.add(stats, reason, demo=self.controller.engine.demo)
        self.history_changed.emit()

    def shutdown(self) -> None:
        if self.controller.running:
            self.controller.stop("app closed")
        self.hotkeys.unregister_all()
        self.history.close()

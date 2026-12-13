"""Main window: top bar, sidebar, pages, and the three window modes."""
from __future__ import annotations

import base64
import json
import logging

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QHBoxLayout, QMainWindow, QMenu, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from fisch_macro import APP_NAME, __version__, paths
from fisch_macro.ui import icons, theme
from fisch_macro.ui.compact import CompactView
from fisch_macro.ui.decor import SeaBackground, SidebarSeabed, WaveLine
from fisch_macro.ui.pages.dashboard import DashboardPage
from fisch_macro.ui.pages.detection import DetectionPage
from fisch_macro.ui.pages.fishing import FishingPage
from fisch_macro.ui.pages.history import HistoryPage
from fisch_macro.ui.pages.info import AboutPage, ModulesPage, general_page, hotkeys_page, safety_page
from fisch_macro.ui.pages.profiles import ProfilesPage
from fisch_macro.ui.widgets import StateChip, label, repolish

log = logging.getLogger("fisch_macro")

PAGES = [
    ("dashboard", "Dashboard", DashboardPage), ("fishing", "Fishing", FishingPage),
    ("detection", "Detection", DetectionPage), ("safety", "Safety", safety_page),
    ("hotkeys", "Hotkeys", hotkeys_page), ("profiles", "Profiles", ProfilesPage),
    ("history", "History", HistoryPage), ("modules", "Modules", ModulesPage),
    ("general", "General", general_page), ("about", "About", AboutPage),
]
MODES = [("fullscreen", "Full screen"), ("windowed", "Windowed"), ("compact", "Compact corner")]
RAIL_BELOW = 900


def fmt_clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


class TopBar(QWidget):
    def __init__(self, ctx, window, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("TopBar")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedHeight(68)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 10, 20, 10)
        lay.setSpacing(12)
        c = ctx.controller
        self.run = QPushButton("Start")
        self.run.setObjectName("Run")
        self.run.setCursor(Qt.PointingHandCursor)
        self.run.clicked.connect(c.toggle)
        self.pause = QPushButton("Pause")
        self.pause.setObjectName("TopButton")
        self.pause.clicked.connect(c.toggle_pause)
        self.chip = StateChip()
        lay.addWidget(self.run)
        lay.addWidget(self.pause)
        lay.addWidget(self.chip)
        lay.addStretch(1)
        self.rod = label("", "Muted")
        self.rod.setToolTip("Change the rod on the Fishing page")
        lay.addWidget(self.rod)
        timer_box = QVBoxLayout()
        timer_box.setSpacing(0)
        timer_box.addWidget(label("Session", "Muted"), 0, Qt.AlignRight)
        self.timer = label("00:00:00", "TimerValue")
        timer_box.addWidget(self.timer, 0, Qt.AlignRight)
        lay.addLayout(timer_box)
        prof_box = QVBoxLayout()
        prof_box.setSpacing(2)
        prof_box.addWidget(label("Profile", "Muted"))
        self.profile = QComboBox()
        self.profile.setMinimumWidth(130)
        self.profile.activated.connect(lambda _i: ctx.switch_profile(self.profile.currentText()))
        prof_box.addWidget(self.profile)
        lay.addLayout(prof_box)
        self.mode = QPushButton()
        self.mode.setObjectName("TopButton")
        menu = QMenu(self.mode)
        for key, text in MODES:
            act = QAction(text, menu)
            act.triggered.connect(lambda _c=False, k=key: window.set_mode(k))
            menu.addAction(act)
        self.mode.setMenu(menu)
        self.mode.setProperty("hasMenu", True)
        lay.addWidget(self.mode)

        c.running_changed.connect(self._running)
        c.paused_changed.connect(lambda p: self.pause.setText("Resume" if p else "Pause"))
        c.state_changed.connect(self.chip.set_state)
        c.tick.connect(lambda s: self.timer.setText(fmt_clock(s)))
        ctx.profiles_changed.connect(self.refresh_profiles)
        ctx.values_reloaded.connect(self.refresh_rod)
        ctx.setting_changed.connect(lambda p, _v: p.startswith("rod.") and self.refresh_rod())
        self._running(c.running)
        self.chip.set_state(c.state)
        self.timer.setText(fmt_clock(c.stats.elapsed()))
        self.refresh_profiles()
        self.refresh_rod()

    def set_mode_label(self, mode: str) -> None:
        self.mode.setText(dict(MODES)[mode])
        self.mode.setToolTip("Change window mode (F9 cycles)")

    def _running(self, running: bool) -> None:
        self.run.setText("Stop" if running else "Start")
        self.run.setProperty("running", running)
        repolish(self.run)
        self.pause.setEnabled(running)
        self.pause.setText("Pause")
        self.profile.setEnabled(True)

    def refresh_profiles(self) -> None:
        self.profile.blockSignals(True)
        self.profile.clear()
        self.profile.addItems(self.ctx.store.profile_names())
        self.profile.setCurrentText(self.ctx.store.active_profile)
        self.profile.blockSignals(False)

    def refresh_rod(self) -> None:
        parts = [self.ctx.get("rod.name")]
        for key in ("rod.enchant", "rod.secondary_enchant"):
            if self.ctx.get(key):
                parts.append(self.ctx.get(key))
        self.rod.setText(" · ".join(parts))


class Sidebar(QWidget):
    def __init__(self, ctx, on_pick, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.pal = ctx.palette
        self.setObjectName("Sidebar")
        self.setAttribute(Qt.WA_StyledBackground)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 14, 10, 0)
        lay.setSpacing(4)
        self.group = QButtonGroup(self)
        self.buttons: list[QPushButton] = []
        for i, (key, text, _cls) in enumerate(PAGES):
            b = QPushButton(text)
            b.setObjectName("Nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setIcon(icons.icon(key, self.pal.mist))
            b.setIconSize(QSize(18, 18))
            b.setToolTip(text)
            b.setProperty("full_text", text)
            self.group.addButton(b, i)
            self.buttons.append(b)
            lay.addWidget(b)
        self.group.idClicked.connect(on_pick)
        lay.addStretch(1)
        self.estop = label("", "Faint")
        self.estop.setContentsMargins(12, 0, 0, 4)
        lay.addWidget(self.estop)
        self.seabed = SidebarSeabed(self.pal)
        lay.addWidget(self.seabed)
        self.set_rail(False)
        self.refresh_estop()
        ctx.setting_changed.connect(lambda p, _v: p == "hotkeys.emergency_stop" and self.refresh_estop())

    def refresh_estop(self) -> None:
        key = self.ctx.get("hotkeys.emergency_stop") or "none"
        self.estop.setText(f"Emergency stop: {key}")

    def set_rail(self, rail: bool) -> None:
        self.rail = rail
        self.setFixedWidth(64 if rail else 196)
        for b in self.buttons:
            b.setText("" if rail else b.property("full_text"))
        self.estop.setVisible(not rail)

    def set_decorations(self, on: bool) -> None:
        self.seabed.setVisible(on)


class FullView(QWidget):
    def __init__(self, ctx, window, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        pal = ctx.palette
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.top = TopBar(ctx, window)
        lay.addWidget(self.top)
        lay.addWidget(WaveLine(pal))
        self.banner = label("", "Banner", wrap=True)
        self.banner.setTextFormat(Qt.PlainText)  # shows text from the settings file, so never as HTML
        self.banner.hide()
        lay.addWidget(self.banner)
        body = QHBoxLayout()
        body.setSpacing(0)
        self.sidebar = Sidebar(ctx, self.show_page)
        body.addWidget(self.sidebar)
        self.sea = SeaBackground(pal)
        sea_lay = QVBoxLayout(self.sea)
        sea_lay.setContentsMargins(0, 0, 0, 0)
        self.pages = QStackedWidget()
        self.pages.setObjectName("Transparent")
        sea_lay.addWidget(self.pages)
        for _key, _text, factory in PAGES:
            self.pages.addWidget(factory(ctx))
        body.addWidget(self.sea, 1)
        lay.addLayout(body, 1)
        self.show_page(0)
        ctx.settings_problem.connect(self.show_problem)

    def show_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        self.sidebar.buttons[index].setChecked(True)

    def show_problem(self, text: str) -> None:
        self.banner.setText(text)
        self.banner.setVisible(bool(text))

    def set_decorations(self, on: bool) -> None:
        self.sea.set_decorations(on)
        self.sidebar.set_decorations(on)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        rail = self.width() < RAIL_BELOW
        if rail != self.sidebar.rail:
            self.sidebar.set_rail(rail)


class MainWindow(QMainWindow):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle(f"{APP_NAME} v{__version__}")
        self.setWindowIcon(icons.app_icon())
        self.setMinimumSize(320, 420)
        self._state = self._load_state()
        self._mode = None
        self._temp_compact_from: str | None = None
        self._windowed_geo: QByteArray | None = None
        geo = self._state.get("windowed_geometry")
        if geo and ctx.get("window.remember_geometry"):
            self._windowed_geo = QByteArray(base64.b64decode(geo))
        self._build()
        ctx.palette_changed.connect(lambda _p: self._rebuild())
        ctx.setting_changed.connect(self._setting_changed)
        ctx.values_reloaded.connect(self._apply_window_settings)
        ctx.controller.running_changed.connect(self._running_changed)
        ctx.actions.update({
            "start_stop": ctx.controller.toggle, "pause": ctx.controller.toggle_pause,
            "emergency_stop": ctx.controller.emergency_stop, "cycle_window": self.cycle_mode,
        })
        self._local_shortcuts: list[QShortcut] = []
        problems = ctx.register_hotkeys()
        if not ctx.hotkeys.available:
            self._bind_local_shortcuts()
        if problems:
            ctx.settings_problem.emit("Hotkeys: " + "; ".join(problems))

    # --------------------------------------------------------------- build
    def _build(self) -> None:
        pal = self.ctx.palette
        QGuiApplication.instance().setStyleSheet(theme.stylesheet(pal))
        self.stack = QStackedWidget()
        self.full = FullView(self.ctx, self)
        self.compact = CompactView(self.ctx, self)
        self.stack.addWidget(self.full)
        self.stack.addWidget(self.compact)
        self.setCentralWidget(self.stack)
        decorations = not self.ctx.get("general.reduce_decorations")
        self.full.set_decorations(decorations)
        self.compact.set_decorations(decorations)
        self._animate(not self.ctx.controller.running)

    def _rebuild(self) -> None:
        page = self.full.pages.currentIndex()
        old = self.stack
        self._build()
        old.deleteLater()
        self.full.show_page(page)
        self.full.top.set_mode_label(self._mode or "windowed")
        self.stack.setCurrentIndex(1 if self._mode == "compact" else 0)

    def _bind_local_shortcuts(self) -> None:
        for sc in self._local_shortcuts:
            sc.setParent(None)
        self._local_shortcuts = []
        for key, action in self.ctx.actions.items():
            text = self.ctx.get(f"hotkeys.{key}")
            if text:
                sc = QShortcut(QKeySequence(text), self)
                sc.setContext(Qt.ApplicationShortcut)
                sc.activated.connect(action)
                self._local_shortcuts.append(sc)

    # ---------------------------------------------------------- reactions
    def _setting_changed(self, path: str, value) -> None:
        if path == "general.reduce_decorations":
            self.full.set_decorations(not value)
            self.compact.set_decorations(not value)
        elif path == "window.mode":
            if value != self._mode:
                self._apply_mode(value)
        elif path in ("window.opacity", "general.always_on_top", "window.snap_corner"):
            self._apply_mode(self._mode, force=True)
        elif path.startswith("hotkeys.") and not self.ctx.hotkeys.available:
            self._bind_local_shortcuts()

    def _apply_window_settings(self) -> None:
        self.full.set_decorations(not self.ctx.get("general.reduce_decorations"))
        self.compact.set_decorations(not self.ctx.get("general.reduce_decorations"))
        if self.ctx.get("window.mode") != self._mode:
            self._apply_mode(self.ctx.get("window.mode"))
        if not self.ctx.hotkeys.available:
            self._bind_local_shortcuts()

    def _animate(self, on: bool) -> None:
        self.full.sea.set_animate(on)
        self.compact.sea.set_animate(on)

    def _running_changed(self, running: bool) -> None:
        self._animate(not running)  # fish stop swimming while the macro runs, to save CPU
        if running and self.ctx.get("general.compact_on_start") and self._mode != "compact":
            self._temp_compact_from = self._mode
            self._apply_mode("compact")
        elif not running and self._temp_compact_from:
            back, self._temp_compact_from = self._temp_compact_from, None
            self._apply_mode(back)

    # ------------------------------------------------------- window modes
    def start(self) -> None:
        mode = self.ctx.get("window.mode") if self.ctx.get("window.remember_geometry") else "windowed"
        self._apply_mode(mode)

    def set_mode(self, mode: str) -> None:
        self._temp_compact_from = None
        if self.ctx.get("window.mode") != mode:
            self.ctx.set("window.mode", mode)   # triggers _apply_mode through _setting_changed
        else:
            self._apply_mode(mode, force=True)

    def cycle_mode(self) -> None:
        keys = [k for k, _ in MODES]
        current = self._mode or "windowed"
        self.set_mode(keys[(keys.index(current) + 1) % len(keys)])

    def reapply_mode(self) -> None:
        self._apply_mode(self._mode or "windowed", force=True)
        self.activateWindow()

    def _remember_current(self) -> None:
        if self._mode == "windowed" and self.isVisible() and not self.isMaximized() and not self.isMinimized():
            self._windowed_geo = self.saveGeometry()
        elif self._mode == "compact" and self.isVisible() and self.ctx.get("window.snap_corner") == "free":
            self._state["compact_pos"] = [self.x(), self.y()]

    def _apply_mode(self, mode: str, force: bool = False) -> None:
        if mode == self._mode and not force:
            return
        self._remember_current()
        self._mode = mode
        on_top = mode == "compact" or self.ctx.get("general.always_on_top")
        if bool(self.windowFlags() & Qt.WindowStaysOnTopHint) != bool(on_top):
            self.setWindowFlag(Qt.WindowStaysOnTopHint, bool(on_top))
        self.stack.setCurrentIndex(1 if mode == "compact" else 0)
        self.full.top.set_mode_label(mode)
        if mode == "fullscreen":
            self.setMinimumSize(380, 520)
            self.showMaximized()
        elif mode == "windowed":
            self.setMinimumSize(380, 520)
            self.showNormal()
            if not (self._windowed_geo and self.restoreGeometry(self._windowed_geo)):
                self.resize(1120, 740)
                self._center()
        else:
            self.setMinimumSize(320, 420)
            self.showNormal()
            self.resize(360, 540)
            QTimer.singleShot(0, self._snap)
        self.setWindowOpacity(self.ctx.get("window.opacity") / 100)

    def _center(self) -> None:
        screen = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        frame = self.frameGeometry()
        frame.moveCenter(screen.center())
        self.move(frame.topLeft())

    def _snap(self) -> None:
        corner = self.ctx.get("window.snap_corner")
        screen = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        frame = self.frameGeometry()
        margin = 12
        if corner == "free":
            pos = self._state.get("compact_pos")
            if pos:
                self.move(*pos)
            return
        x = screen.left() + margin if "left" in corner else screen.right() - frame.width() - margin + 1
        y = screen.top() + margin if "top" in corner else screen.bottom() - frame.height() - margin + 1
        self.move(x, y)

    # ------------------------------------------------------------- state
    def _load_state(self) -> dict:
        try:
            return json.loads(paths.window_state_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save_state(self) -> None:
        self._remember_current()
        if self._windowed_geo is not None:
            self._state["windowed_geometry"] = base64.b64encode(bytes(self._windowed_geo)).decode()
        paths.window_state_file().write_text(json.dumps(self._state, indent=1), encoding="utf-8")

    @property
    def first_run(self) -> bool:
        return not self._state.get("first_run_done")

    def mark_first_run_done(self) -> None:
        self._state["first_run_done"] = True
        self.save_state()

    def closeEvent(self, event) -> None:
        if self._temp_compact_from:
            self._mode, self._temp_compact_from = self._temp_compact_from, None
        self.save_state()
        self.ctx.shutdown()
        super().closeEvent(event)


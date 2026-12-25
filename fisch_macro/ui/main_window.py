"""Main window: top bar, sidebar, pages, and the three window modes."""
from __future__ import annotations

import base64
import json
import logging

import shiboken6
from PySide6.QtCore import QByteArray, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QGuiApplication, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QHBoxLayout, QLabel, QMainWindow, QMenu, QPushButton, QStackedWidget,
    QStyleFactory, QVBoxLayout, QWidget,
)

from fisch_macro import APP_NAME, __version__, paths
from fisch_macro.core import rods
from fisch_macro.ui import icons, theme
from fisch_macro.ui.compact import CompactView
from fisch_macro.ui import decor
from fisch_macro.ui.decor import AlertPanel, BrandMark, GlassPanel, SeaBackground
from fisch_macro.ui.pages.bosses import BossesPage
from fisch_macro.ui.pages.calculators import CalculatorsPage
from fisch_macro.ui.pages.dashboard import DashboardPage
from fisch_macro.ui.pages.detection import DetectionPage
from fisch_macro.ui.pages.discord import discord_page
from fisch_macro.ui.pages.fishing import CalibrationPage, RodPage, TuningPage
from fisch_macro.ui.pages.gear import AccessoriesPage, EnchantFinderPage
from fisch_macro.ui.pages.help import HelpPage
from fisch_macro.ui.pages.health import HealthPage
from fisch_macro.ui.pages.history import HistoryPage
from fisch_macro.ui.pages.appraise import appraise_page
from fisch_macro.ui.pages.power import power_page
from fisch_macro.ui.pages.terminus import terminus_page
from fisch_macro.ui.pages.info import AboutPage, general_page, hotkeys_page, look_page, safety_page
from fisch_macro.ui.pages.profiles import ProfilesPage
from fisch_macro.ui.pages.progress import BestiaryProgressPage, MasteryProgressPage, RodsProgressPage
from fisch_macro.ui.pages.screenshots import screenshots_page
from fisch_macro.ui.pages.section import Section
from fisch_macro.ui.widgets import StateChip, connect_alive, label, repolish

log = logging.getLogger("fisch_macro")

# The sidebar: a few sections, each with its pages as tabs. Help sits apart at the bottom.
SECTIONS = [
    ("home", "Home", [("Dashboard", DashboardPage), ("Auto Appraise", appraise_page),
                      ("Auto Relic", power_page), ("Terminus", terminus_page)]),
    ("fishing", "Fishing setup", [("Rod", RodPage), ("Cast, shake & reel", TuningPage),
                                  ("Calibration", CalibrationPage), ("Detection", DetectionPage),
                                  ("Boss fights", BossesPage), ("Health check", HealthPage)]),
    ("stats", "Stats", [("History", HistoryPage)]),
    ("calculators", "Calculators", [("Calculators", CalculatorsPage)]),
    ("gear", "Gear guide", [("Enchant finder", EnchantFinderPage), ("Accessories", AccessoriesPage)]),
    ("progress", "Progress", [("Bestiary", BestiaryProgressPage), ("Rods", RodsProgressPage),
                              ("Mastery", MasteryProgressPage)]),
    ("alerts", "Alerts", [("Discord & events", discord_page), ("Safety & goals", safety_page)]),
    ("general", "Settings", [("Look", look_page), ("App & window", general_page), ("Hotkeys", hotkeys_page),
                             ("Profiles", ProfilesPage), ("Screenshots", screenshots_page), ("About", AboutPage)]),
    ("help", "Help", [("Help", HelpPage)]),
]
# Smallest the full dashboard may get: below this the top bar, update banner and
# page text start clipping and overlapping. Only the compact corner panel goes smaller.
FULL_MIN_SIZE = (930, 580)
COMPACT_SIZE = (360, 540)

MODES = [("fullscreen", "Full screen"), ("windowed", "Windowed"), ("compact", "Compact corner")]
RAIL_BELOW = 1080   # below this the sidebar shows icons only, leaving room for the page


def fmt_clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


class TopBar(GlassPanel):
    def __init__(self, ctx, window, parent=None):
        super().__init__(ctx.palette, radius=20, parent=parent)
        self.ctx = ctx
        self.setObjectName("TopBar")
        self.setFixedHeight(72)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)
        c = ctx.controller
        self.run = QPushButton("Start")
        self.run.setObjectName("Run")
        self.run.setCursor(Qt.PointingHandCursor)
        self.run.clicked.connect(c.toggle)
        self.pause = QPushButton("Pause")
        self.pause.setObjectName("TopButton")
        self.pause.clicked.connect(c.toggle_pause)
        self.chip = StateChip()
        lay.addWidget(self.run, 0, Qt.AlignVCenter)
        lay.addWidget(self.pause, 0, Qt.AlignVCenter)
        lay.addWidget(self.chip, 0, Qt.AlignVCenter)
        lay.addStretch(1)
        self.rod = label("", "Muted")
        self.rod.setToolTip("Change the rod under Fishing setup > Rod")
        lay.addWidget(self.rod, 0, Qt.AlignVCenter)
        lay.addSpacing(4)
        self.session_label = label("Session", "Muted")
        lay.addWidget(self.session_label, 0, Qt.AlignVCenter)
        self.timer = label("00:00:00", "TimerValue")
        self.timer.setMinimumWidth(self.timer.sizeHint().width() + 4)
        lay.addWidget(self.timer, 0, Qt.AlignVCenter)
        lay.addSpacing(4)
        prof_box = QHBoxLayout()
        prof_box.setContentsMargins(0, 0, 0, 0)
        prof_box.setSpacing(8)
        self.profile_label = label("Profile", "Muted")
        prof_box.addWidget(self.profile_label, 0, Qt.AlignVCenter)
        self.profile = QComboBox()
        self.profile.setObjectName("TopCombo")
        self.profile.setMinimumWidth(130)
        self.profile.setToolTip("Switch profile, make a new one, or manage them")
        self.profile.activated.connect(lambda i: self._profile_picked(i, window))
        prof_box.addWidget(self.profile)
        self.profile_box = QWidget()
        self.profile_box.setObjectName("Transparent")
        self.profile_box.setLayout(prof_box)
        lay.addWidget(self.profile_box, 0, Qt.AlignVCenter)
        self.mode = QPushButton()
        self.mode.setObjectName("TopButton")
        menu = QMenu(self.mode)
        for key, text in MODES:
            act = QAction(text, menu)
            act.triggered.connect(lambda _c=False, k=key: window.set_mode(k))
            menu.addAction(act)
        self.mode.setMenu(menu)
        self.mode.setProperty("hasMenu", True)
        self.mode.setMinimumWidth(self.mode.fontMetrics().horizontalAdvance("Compact corner") + 52)
        lay.addWidget(self.mode, 0, Qt.AlignVCenter)

        c.running_changed.connect(self._running)
        connect_alive(c.paused_changed, self, lambda p: self.pause.setText("Resume" if p else "Pause"))
        c.state_changed.connect(self.chip.set_state)
        connect_alive(c.tick, self, lambda s: self.timer.setText(fmt_clock(s)))
        ctx.profiles_changed.connect(self.refresh_profiles)
        ctx.values_reloaded.connect(self.refresh_rod)
        connect_alive(ctx.setting_changed, self, lambda p, _v: p.startswith("rod.") and self.refresh_rod())
        self._running(c.running)
        self.chip.set_state(c.state)
        self.timer.setText(fmt_clock(c.stats.elapsed()))
        self.refresh_profiles()
        self.refresh_rod()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        w = self.width()
        self.rod.setVisible(w >= 1060)
        self.session_label.setVisible(w >= 940)
        self.profile_label.setVisible(w >= 880)
        self.profile_box.setVisible(w >= 700)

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

    NEW_PROFILE, MANAGE_PROFILES = "+ New profile…", "Manage profiles…"

    def refresh_profiles(self) -> None:
        self.profile.blockSignals(True)
        self.profile.clear()
        for name in self.ctx.store.profile_names():
            self.profile.addItem(name, name)
        self.profile.insertSeparator(self.profile.count())
        self.profile.addItem(self.NEW_PROFILE, "__new__")
        self.profile.addItem(self.MANAGE_PROFILES, "__manage__")
        self.profile.setCurrentIndex(max(0, self.profile.findData(self.ctx.store.active_profile)))
        self.profile.blockSignals(False)

    def _profile_picked(self, index: int, window) -> None:
        """A profile switches to it; the two entries at the end make a new profile or open the Profiles tab."""
        data = self.profile.itemData(index)
        if data == "__new__":
            self.refresh_profiles()          # show the active profile again while the dialog is open
            from fisch_macro.ui.pages.profiles import new_profile
            new_profile(self.ctx, window)
        elif data == "__manage__":
            self.refresh_profiles()
            window.full.open_tab("general", "Profiles")
        elif data:
            self.ctx.switch_profile(data)

    def refresh_rod(self) -> None:
        parts = [self.ctx.get("rod.name")] + rods.enchant_names(self.ctx.rod_settings())
        if self.ctx.get("rod.infusion"):
            parts.append(f"{self.ctx.get('rod.infusion'):+d}% infused")
        self.rod.setText(" · ".join(parts))


class Sidebar(GlassPanel):
    def __init__(self, ctx, on_pick, parent=None):
        super().__init__(ctx.palette, radius=24, parent=parent)
        self.ctx = ctx
        self.pal = ctx.palette
        self.setObjectName("Sidebar")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 18, 12, 12)
        lay.setSpacing(6)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        brand.setContentsMargins(4, 0, 0, 14)
        self.mark = BrandMark(self.pal, 44)
        brand.addWidget(self.mark)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label(APP_NAME, "Brand"))
        names.addWidget(label("Cast, shake, reel.", "Tagline"))
        self.brand_text = QWidget()
        self.brand_text.setObjectName("Transparent")
        self.brand_text.setLayout(names)
        brand.addWidget(self.brand_text, 1)
        lay.addLayout(brand)

        self.group = QButtonGroup(self)
        self.buttons: list[QPushButton] = []
        for i, (key, text, _tabs) in enumerate(SECTIONS):
            if key == "help":
                lay.addStretch(1)
            b = QPushButton(text)
            b.setObjectName("Nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setIcon(icons.icon(key, icons.SECTION_COLORS.get(key, self.pal.text), 22, filled=True))
            b.setIconSize(QSize(22, 22))
            b.setToolTip(text)
            b.setProperty("full_text", text)
            self.group.addButton(b, i)
            self.buttons.append(b)
            lay.addWidget(b)
        self.group.idClicked.connect(on_pick)
        lay.addSpacing(8)

        self.estop_card = AlertPanel(radius=18)
        card = QHBoxLayout(self.estop_card)
        card.setContentsMargins(10, 10, 10, 10)
        card.setSpacing(10)
        card.addWidget(BrandMark(self.pal, 34))
        texts = QVBoxLayout()
        texts.setSpacing(0)
        texts.addWidget(label("Emergency stop", "CardTitle"))
        self.estop = label("", "Tagline")
        texts.addWidget(self.estop)
        card.addLayout(texts, 1)
        lay.addWidget(self.estop_card)
        self.set_rail(False)
        self.refresh_estop()
        connect_alive(ctx.setting_changed, self, lambda p, _v: p == "hotkeys.emergency_stop" and self.refresh_estop())

    def refresh_estop(self) -> None:
        key = self.ctx.get("hotkeys.emergency_stop") or "none"
        self.estop.setText(f"Press {key} any time")

    def set_rail(self, rail: bool) -> None:
        self.rail = rail
        self.setFixedWidth(72 if rail else 224)
        for b in self.buttons:
            b.setText("" if rail else b.property("full_text"))
        self.brand_text.setVisible(not rail)
        self.estop_card.setVisible(not rail)

    def set_decorations(self, on: bool) -> None:
        pass


class FullView(QWidget):
    def __init__(self, ctx, window, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        pal = ctx.palette
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.sea = SeaBackground(pal)
        outer.addWidget(self.sea)
        body = QHBoxLayout(self.sea)
        body.setContentsMargins(14, 14, 14, 14)
        body.setSpacing(14)
        self.sidebar = Sidebar(ctx, self.show_page)
        body.addWidget(self.sidebar)
        right = QVBoxLayout()
        right.setSpacing(10)
        self.top = TopBar(ctx, window)
        right.addWidget(self.top)
        self.banner = label("", "Banner", wrap=True)
        self.banner.setTextFormat(Qt.PlainText)  # shows text from the settings file, so never as HTML
        self.banner.hide()
        right.addWidget(self.banner)
        if getattr(ctx, "updater", None) is not None:
            from fisch_macro.ui.updates import UpdateBar
            right.addWidget(UpdateBar(ctx, ctx.updater))
        self.pages = QStackedWidget()
        self.pages.setObjectName("Transparent")
        self.sections: list[Section] = []
        for _key, text, tabs in SECTIONS:
            section = Section(ctx, text, tabs)
            self.sections.append(section)
            self.pages.addWidget(section)
        right.addWidget(self.pages, 1)
        body.addLayout(right, 1)
        self.show_page(0)
        ctx.settings_problem.connect(self.show_problem)
        ctx.controller.start_blocked.connect(self.show_start_problems)
        ctx.controller.running_changed.connect(self._clear_start_problems)

    def show_start_problems(self, problems) -> None:
        """Start was pressed but something it needs is missing: say what, in the banner."""
        lines = [f"• {f.title}. {f.detail}" for f in problems]
        self.show_problem("Can't start yet. Fix this first (or turn off Check the game before starting "
                          "in Safety):\n" + "\n".join(lines))
        self._start_banner = True

    def _clear_start_problems(self, running: bool) -> None:
        if running and getattr(self, "_start_banner", False):
            self._start_banner = False
            self.show_problem("")

    def show_page(self, index: int, tab: int | None = None) -> None:
        """Shows a sidebar section, and one of its tabs if given."""
        section = self.sections[index]
        section.show_tab(section.current_tab() if tab is None else tab)     # builds the page on its first visit
        self.pages.setCurrentIndex(index)
        self.sidebar.buttons[index].setChecked(True)

    def open_tab(self, section: str, tab: str | None = None) -> None:
        """Shows a section by key ("fishing") and a tab by name ("Detection")."""
        index = [k for k, _t, _p in SECTIONS].index(section)
        names = self.sections[index].tab_names()
        self.show_page(index, names.index(tab) if tab in names else None)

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
        self._rebuilding = False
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
            "emergency_stop": self.emergency_stop, "cycle_window": self.cycle_mode,
            "snapshot": self.freeze_screen, "reel_view": self.toggle_mirror,
            "overlay": self.toggle_overlay,
        })
        self._overlay = None
        self._snapshot = None
        self._reel_view = None
        self._mirror = None
        self._local_shortcuts: list[QShortcut] = []
        problems = ctx.register_hotkeys()
        if not ctx.hotkeys.available:
            self._bind_local_shortcuts()
        if problems:
            ctx.settings_problem.emit("Hotkeys: " + "; ".join(problems))

    def emergency_stop(self) -> None:
        """F8: stops fishing, Auto Appraise and the Bestiary scan at once."""
        self.ctx.appraise.stop()
        self.ctx.bookscan.stop()
        self.ctx.controller.emergency_stop()

    def freeze_screen(self) -> None:
        from fisch_macro.ui.snapshot import open_snapshot
        if self._snapshot is not None:
            try:
                self._snapshot.close()
            except RuntimeError:
                pass
        self._snapshot = open_snapshot(self.ctx)

    def toggle_overlay(self) -> None:
        """Shows or hides the see-through live overlay over the game."""
        from fisch_macro.ui.overlay import toggle_overlay
        self._overlay = toggle_overlay(self.ctx.controller, self._overlay)

    def toggle_mirror(self) -> None:
        """Shows or hides the reel mirror: a plain copy of the reel drawn just above the real one (F4)."""
        from fisch_macro.ui.reel_mirror import toggle_mirror
        self._mirror = toggle_mirror(self.ctx.controller, self._mirror)

    def toggle_reel_view(self) -> None:
        """Opens the Reel stats window, or closes it if it is open."""
        from fisch_macro.ui.reel_view import open_reel_view
        if self._reel_view is not None:
            try:
                if self._reel_view.isVisible():
                    self._reel_view.close()
                    self._reel_view = None
                    return
            except RuntimeError:
                self._reel_view = None
        self._reel_view = open_reel_view(self.ctx.controller, self._reel_view)

    # --------------------------------------------------------------- build
    LOOK_SETTINGS = {"appearance.glass_style": "style", "appearance.glass_blur": "blur",
                     "appearance.glass_opacity": "opacity", "appearance.background_dim": "dim",
                     "appearance.background_image": "image"}

    def _sync_look(self) -> bool:
        """Copies the Look and feel settings to the painter; True if anything changed."""
        changed = False
        for path, key in self.LOOK_SETTINGS.items():
            value = self.ctx.get(path)
            if decor.LOOK[key] != value:
                decor.LOOK[key] = value
                changed = True
                if key == "image":
                    decor.forget_image()
        return changed

    def _refresh_backgrounds(self) -> None:
        if self._rebuilding:
            return
        self.full.sea.refresh()
        self.compact.sea.refresh()

    def _build(self) -> None:
        self._sync_look()
        pal = self.ctx.palette
        app = QGuiApplication.instance()
        theme.OUTLINE["on"] = bool(self.ctx.get("general.text_outline"))
        if not isinstance(app.style(), theme.OutlineStyle):
            app.setStyle(theme.OutlineStyle(QStyleFactory.create(app.style().name())))
        app.setStyleSheet(theme.stylesheet(pal))
        qpal = app.palette()
        for role in (QPalette.Link, QPalette.LinkVisited):
            qpal.setColor(role, QColor(pal.seafoam_text))
        app.setPalette(qpal)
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
        """Rebuilds the UI in the new colors (after an accent color change).

        The old UI is removed first and the new one is built on the next event loop turn, once the
        old widgets are really gone: restyling the app while both exist takes several times longer.
        A still picture of the old UI fills the window for that moment so nothing flickers.
        """
        if self._rebuilding:
            return
        self._rebuilding = True
        self._rebuild_page = self.full.pages.currentIndex()
        self._rebuild_tab = self.full.sections[self._rebuild_page].current_tab()
        still = QLabel()
        still.setPixmap(self.stack.grab())
        still.setScaledContents(True)
        self._old_stack = self.takeCentralWidget()
        self._old_stack.hide()
        self.setCentralWidget(still)
        QTimer.singleShot(0, self._finish_rebuild)

    def _finish_rebuild(self) -> None:
        # Safe to delete now: no signal from a widget inside it is still running.
        shiboken6.delete(self._old_stack)
        self._old_stack = None
        self._build()
        self._rebuilding = False
        self.full.show_page(self._rebuild_page, self._rebuild_tab)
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
        if path == "general.text_outline":
            theme.OUTLINE["on"] = bool(value)
            for w in QApplication.allWidgets():
                w.update()
        elif path == "general.reduce_decorations" and not self._rebuilding:
            self.full.set_decorations(not value)
            self.compact.set_decorations(not value)
        elif path in self.LOOK_SETTINGS:
            if self._sync_look():
                self._refresh_backgrounds()
        elif path == "window.mode":
            if value != self._mode:
                self._apply_mode(value)
        elif path in ("window.opacity", "general.always_on_top", "window.snap_corner"):
            self._apply_mode(self._mode, force=True)
        elif path.startswith("hotkeys.") and not self.ctx.hotkeys.available:
            self._bind_local_shortcuts()

    def _apply_window_settings(self) -> None:
        if self._sync_look():
            self._refresh_backgrounds()
        if not self._rebuilding:
            self.full.set_decorations(not self.ctx.get("general.reduce_decorations"))
            self.compact.set_decorations(not self.ctx.get("general.reduce_decorations"))
        if self.ctx.get("window.mode") != self._mode:
            self._apply_mode(self.ctx.get("window.mode"))
        if not self.ctx.hotkeys.available:
            self._bind_local_shortcuts()

    def _animate(self, on: bool) -> None:
        if self._rebuilding:
            return   # _build sets it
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
        if mode not in ("fullscreen", "windowed"):
            # Never open squeezed into the compact corner: reopen in the last big mode used.
            mode = self._state.get("last_big_mode")
            if mode not in ("fullscreen", "windowed"):
                mode = "windowed"
            if self.ctx.get("window.mode") == "compact":
                self.ctx.set("window.mode", mode)   # keep the setting in step with the window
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
        if mode in ("fullscreen", "windowed"):
            self._state["last_big_mode"] = mode
        on_top = mode == "compact" or self.ctx.get("general.always_on_top")
        if bool(self.windowFlags() & Qt.WindowStaysOnTopHint) != bool(on_top):
            self.setWindowFlag(Qt.WindowStaysOnTopHint, bool(on_top))
        if not self._rebuilding:
            self.stack.setCurrentIndex(1 if mode == "compact" else 0)
            self.full.top.set_mode_label(mode)
        if mode == "fullscreen":
            self._set_full_minimum()
            self.showMaximized()
        elif mode == "windowed":
            self._set_full_minimum()
            self.showNormal()
            if not (self._windowed_geo and self.restoreGeometry(self._windowed_geo)):
                self.resize(1120, 740)
                self._center()
        else:
            self.setMinimumSize(*COMPACT_SIZE)
            self.showNormal()
            self.resize(*COMPACT_SIZE)
            QTimer.singleShot(0, self._snap)
        self.setWindowOpacity(self.ctx.get("window.opacity") / 100)

    def _set_full_minimum(self) -> None:
        """Keep the full dashboard big enough that every tab name and button reads in full."""
        self.setMinimumSize(*FULL_MIN_SIZE)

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


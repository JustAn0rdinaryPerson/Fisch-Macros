"""The update bar and the background worker behind it (see fisch_macro/updater.py)."""
from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QHBoxLayout, QProgressBar, QPushButton, QVBoxLayout

from fisch_macro import __version__, updater
from fisch_macro.ui.decor import GlassPanel
from fisch_macro.ui.widgets import label

log = logging.getLogger("fisch_macro")

FIRST_CHECK_MS = 5_000
RECHECK_MS = 6 * 60 * 60 * 1000
# Right after an update the installer can still be finishing (and its file locked) when the app
# reopens, so the downloaded installer is deleted again a little later.
CLEANUP_RETRY_MS = 90_000


class UpdateManager(QObject):
    """Checks for updates in the background and installs one when the user asks."""
    changed = Signal()
    _checked = Signal(object, str)     # UpdateInfo or None, error text
    _downloaded = Signal(object, str)  # Path or None, error text
    _progress = Signal(int)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.state = "idle"      # idle, checking, available, current, downloading, installing, error
        self.info: updater.UpdateInfo | None = None
        self.message = ""
        self.percent = 0
        self.manual = False
        self.dismissed = False
        self._checked.connect(self._on_checked)
        self._downloaded.connect(self._on_downloaded)
        self._progress.connect(self._on_progress)
        self.timer = QTimer(self)
        self.timer.setInterval(RECHECK_MS)
        self.timer.timeout.connect(lambda: self.check(manual=False))
        ctx.setting_changed.connect(self._setting_changed)

    @property
    def enabled(self) -> bool:
        return bool(self.ctx.get("general.check_for_updates"))

    def start(self) -> None:
        if self.enabled:
            QTimer.singleShot(FIRST_CHECK_MS, lambda: self.check(manual=False))
            self.timer.start()
        self.clear_downloads()
        QTimer.singleShot(CLEANUP_RETRY_MS, self.clear_downloads)

    def clear_downloads(self) -> None:
        """Deletes downloaded installers, so an update never leaves a copy behind."""
        if self.state in ("downloading", "installing"):
            return
        try:
            updater.clear_downloads()
        except OSError:
            log.debug("Could not clear old update downloads", exc_info=True)

    def _setting_changed(self, path: str, value) -> None:
        if path != "general.check_for_updates":
            return
        if value:
            self.timer.start()
            self.check(manual=False)
        else:
            self.timer.stop()

    def _set(self, state: str, message: str = "") -> None:
        self.state, self.message = state, message
        self.changed.emit()

    @property
    def busy(self) -> bool:
        return self.state in ("checking", "downloading", "installing")

    # ------------------------------------------------------------ check
    def check(self, manual: bool = True) -> None:
        if self.busy or (not manual and not self.enabled):
            return
        self.manual = manual
        if manual:
            self.dismissed = False
        self._set("checking", "Checking GitHub for a newer version...")
        threading.Thread(target=self._check_worker, name="update-check", daemon=True).start()

    def _check_worker(self) -> None:
        try:
            self._checked.emit(updater.check(), "")
        except updater.UpdateError as exc:
            self._checked.emit(None, str(exc))
        except Exception as exc:   # never let a surprise crash the app
            log.debug("Update check failed", exc_info=True)
            self._checked.emit(None, f"Update check failed ({type(exc).__name__}).")

    def _on_checked(self, info, error: str) -> None:
        if error:
            log.info("Update check: %s", error)
            self._set("error" if self.manual else "idle", error)
        elif info is None:
            log.info("Update check: %s is the newest version", __version__)
            self._set("current", f"You have the newest version ({__version__}).")
        else:
            self.info = info
            log.info("Update available: %s (you have %s)", info.version, __version__)
            self._set("available", f"Fischy Macro {info.version} is ready (you have {__version__}).")

    # ---------------------------------------------------------- install
    def update_now(self) -> None:
        if self.info is None or self.busy:
            return
        if not updater.can_self_install():
            QDesktopServices.openUrl(QUrl(self.info.page_url))
            return
        if self.ctx.controller.running:
            self.ctx.controller.stop("updating")
        self.percent = 0
        self.manual = True
        self.dismissed = False
        self._set("downloading", f"Downloading Fischy Macro {self.info.version}...")
        info = self.info
        threading.Thread(target=self._download_worker, args=(info,), name="update-download",
                         daemon=True).start()

    def _download_worker(self, info) -> None:
        try:
            path = updater.download(info, lambda done, total: self._progress.emit(int(done * 100 / total)))
            self._downloaded.emit(path, "")
        except updater.UpdateError as exc:
            self._downloaded.emit(None, str(exc))
        except Exception as exc:
            log.debug("Update download failed", exc_info=True)
            self._downloaded.emit(None, f"The download failed ({type(exc).__name__}).")

    def _on_progress(self, percent: int) -> None:
        if percent != self.percent:
            self.percent = percent
            self.changed.emit()

    def _on_downloaded(self, path, error: str) -> None:
        if error:
            log.warning("Update: %s", error)
            self._set("error", error)
            return
        try:
            updater.install(path, self.info)
        except (updater.UpdateError, OSError) as exc:
            log.warning("Update: could not start the installer: %s", exc)
            self.state = "error"
            self.clear_downloads()
            self._set("error", f"Could not start the installer: {exc}")
            return
        log.info("Installing Fischy Macro %s. The app restarts by itself.", self.info.version)
        self._set("installing", "Installing... Fischy Macro will reopen in a moment.")
        # Close normally so settings and window position are saved, then the installer takes over.
        QTimer.singleShot(400, QApplication.closeAllWindows)
        QTimer.singleShot(600, QApplication.quit)

    def open_notes(self) -> None:
        if self.info is not None:
            QDesktopServices.openUrl(QUrl(self.info.page_url))

    def dismiss(self) -> None:
        self.dismissed = True
        self.changed.emit()


class UpdateBar(GlassPanel):
    """Shows up under the top bar when an update is ready, downloading, or a check needs an answer."""

    def __init__(self, ctx, manager: UpdateManager, parent=None):
        super().__init__(ctx.palette, radius=16, parent=parent)
        self.manager = manager
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 8, 10, 8)
        lay.setSpacing(10)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.title = label("", "CardTitle")
        self.text = label("", "Muted", wrap=True)
        for lab in (self.title, self.text):
            lab.setTextFormat(Qt.PlainText)
        texts.addWidget(self.title)
        texts.addWidget(self.text)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        texts.addWidget(self.bar)
        lay.addLayout(texts, 1)
        self.notes = QPushButton("What's new")
        self.notes.setObjectName("Link")
        self.notes.clicked.connect(manager.open_notes)
        self.update_btn = QPushButton("Update now" if updater.can_self_install() else "Open download page")
        self.update_btn.setObjectName("Primary")
        self.update_btn.setCursor(Qt.PointingHandCursor)
        self.update_btn.clicked.connect(manager.update_now)
        self.retry = QPushButton("Try again")
        self.retry.clicked.connect(lambda: manager.check(manual=True))
        self.later = QPushButton("Later")
        self.later.clicked.connect(manager.dismiss)
        for b in (self.notes, self.update_btn, self.retry, self.later):
            lay.addWidget(b)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(manager.dismiss)
        manager.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        m = self.manager
        state = m.state
        shown = not m.dismissed and (state in ("available", "downloading", "installing")
                                     or (m.manual and state in ("checking", "current", "error")))
        self.setVisible(shown)
        if not shown:
            return
        titles = {"available": "Update available", "downloading": "Updating", "installing": "Updating",
                  "checking": "Checking for updates", "current": "Up to date", "error": "Update problem"}
        self.title.setText(titles.get(state, ""))
        self.text.setText(m.message)
        self.bar.setVisible(state == "downloading")
        self.bar.setValue(m.percent)
        self.notes.setVisible(state == "available")
        self.update_btn.setVisible(state == "available")
        self.retry.setVisible(state == "error")
        self.later.setVisible(state not in ("downloading", "installing", "checking"))
        self.later.setText("OK" if state == "current" else "Later")
        if state == "current":
            self._hide_timer.start(6000)

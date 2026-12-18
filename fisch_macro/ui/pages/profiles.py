"""Profiles page: saved presets, for example one per rod."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QListWidget, QMessageBox, QPushButton, QVBoxLayout,
)

from fisch_macro import paths
from fisch_macro.ui.pages.base import Page
from fisch_macro.ui.widgets import Card, label


def open_settings_file() -> None:
    """Opens settings.toml in Notepad on Windows (.toml often has no default app), else the default editor."""
    path = str(paths.settings_file())
    if sys.platform == "win32":
        # Full path to the real Notepad, so a file called notepad.exe placed next to the app is never run instead.
        notepad = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "notepad.exe"
        if notepad.is_file():
            subprocess.Popen([str(notepad), path], shell=False)
            return
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def ask_profile_name(ctx, parent, title: str, start: str = "") -> str | None:
    """Asks for a profile name until it is a valid, unused one, or the user cancels."""
    while True:
        name, ok = QInputDialog.getText(parent, title, "Profile name:", text=start)
        if not ok:
            return None
        try:
            return ctx.store.validate_profile_name(name)
        except ValueError as exc:
            QMessageBox.warning(parent, title, str(exc))
            start = name


def new_profile(ctx, parent) -> None:
    """Makes a new profile (from the Profiles tab or the top bar's profile list) and offers to use it."""
    name = ask_profile_name(ctx, parent, "New profile")
    if name:
        ctx.store.new_profile(name)
        ctx.profiles_changed.emit()
        if QMessageBox.question(
                parent, "New profile",
                f"Use \"{name}\" now? Then pick its rod and enchants under Fishing setup > Rod and press "
                "Calibrate now: the macro learns that rod's reel bar and fishes until it catches 10 in a "
                "row.") == QMessageBox.Yes:
            ctx.switch_profile(name)


class ProfilesPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Profiles",
                         "Each profile keeps its own rod, casting, shake, reel, detection and safety settings. "
                         "Make one per rod or fishing spot and switch from the top bar.", max_width=860, parent=parent)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.list = QListWidget()
        self.list.setMinimumHeight(260)
        self.list.itemDoubleClicked.connect(lambda _i: self._use())
        row.addWidget(self.list, 3)
        buttons = QVBoxLayout()
        actions = [("Use this profile", self._use, "Primary"), ("New profile", self._new, ""),
                   ("Duplicate", self._duplicate, ""), ("Rename", self._rename, ""),
                   ("Delete", self._delete, "Danger"), ("Import…", self._import, ""), ("Export…", self._export, "")]
        for text, fn, obj in actions:
            b = QPushButton(text)
            if obj:
                b.setObjectName(obj)
            b.clicked.connect(fn)
            buttons.addWidget(b)
        buttons.addStretch(1)
        row.addLayout(buttons, 1)
        self.content.addLayout(row)

        files = Card("Your files")
        files.body.addWidget(label(
            "Settings and history are stored only on this PC, in your user data folder. "
            "The settings file has a note above every line explaining it, so you can edit it in Notepad.",
            "Muted", wrap=True))
        fb = QGridLayout()
        open_file = QPushButton("Open settings file")
        open_file.clicked.connect(open_settings_file)
        open_dir = QPushButton("Open data folder")
        open_dir.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.data_dir()))))
        reload_btn = QPushButton("Reload settings file")
        reload_btn.setToolTip("The app reloads the file on its own when you save it; this forces it.")
        reload_btn.clicked.connect(ctx.reload_from_disk)
        fb.addWidget(open_file, 0, 0)
        fb.addWidget(open_dir, 0, 1)
        fb.addWidget(reload_btn, 0, 2)
        files.body.addLayout(fb)
        self.content.addWidget(files)
        self.content.addStretch(1)
        ctx.profiles_changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        self.list.clear()
        for name in self.ctx.store.profile_names():
            rod = self.ctx.store.profiles[name]["rod"]["name"]
            text = f"{name}   ·   {rod}"
            if name == self.ctx.store.active_profile:
                text += "   (in use)"
            self.list.addItem(text)
            if name == self.ctx.store.active_profile:
                self.list.setCurrentRow(self.list.count() - 1)

    def _selected(self) -> str | None:
        row = self.list.currentRow()
        names = self.ctx.store.profile_names()
        return names[row] if 0 <= row < len(names) else None

    def _ask_name(self, title: str, start: str = "") -> str | None:
        return ask_profile_name(self.ctx, self, title, start)

    def _use(self) -> None:
        name = self._selected()
        if name:
            self.ctx.switch_profile(name)

    def _new(self) -> None:
        new_profile(self.ctx, self)

    def _duplicate(self) -> None:
        src = self._selected()
        if not src:
            return
        name = self._ask_name("Duplicate profile", f"{src} copy")
        if name:
            self.ctx.store.new_profile(name, copy_from=src)
            self.ctx.profiles_changed.emit()

    def _rename(self) -> None:
        old = self._selected()
        if not old:
            return
        name = self._ask_name("Rename profile", old)
        if name:
            self.ctx.store.rename_profile(old, name)
            self.ctx.learning.rename_profile(old, name)
            self.ctx.profiles_changed.emit()

    def _delete(self) -> None:
        name = self._selected()
        if not name:
            return
        if QMessageBox.question(self, "Delete profile", f'Delete the profile "{name}"? This cannot be undone.') \
                != QMessageBox.Yes:
            return
        try:
            was_active = name == self.ctx.store.active_profile
            self.ctx.store.delete_profile(name)
        except ValueError as exc:
            QMessageBox.information(self, "Delete profile", str(exc))
            return
        if was_active:
            self.ctx.values_reloaded.emit()
        self.ctx.profiles_changed.emit()

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import profile", "", "Profile files (*.toml)")
        if not path:
            return
        try:
            added = self.ctx.store.import_profile(path)
        except Exception as exc:  # noqa: BLE001 - show any parse problem to the user
            QMessageBox.warning(self, "Import profile", f"Could not import that file:\n{exc}")
            return
        self.ctx.profiles_changed.emit()
        QMessageBox.information(self, "Import profile", "Imported: " + ", ".join(added))

    def _export(self) -> None:
        name = self._selected()
        if not name:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export profile", f"{name}.toml", "Profile files (*.toml)")
        if path:
            self.ctx.store.export_profile(name, path)

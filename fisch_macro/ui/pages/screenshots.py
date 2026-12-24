"""Screenshots page: what went wrong lately, a report of it to send, and the space the pictures take."""
from __future__ import annotations

import logging

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from fisch_macro import paths
from fisch_macro.core import clips, report, shots
from fisch_macro.ui.pages.base import SettingsPage
from fisch_macro.ui.widgets import Card, connect_alive, label


log = logging.getLogger("fisch_macro")

SHOWN = 8               # problems listed, the most frequent first


class ProblemsCard(Card):
    """Every problem the recordings showed: how often, on which rod, its newest clip, and the report."""

    def __init__(self, ctx, parent=None):
        super().__init__("What went wrong", parent)
        self.ctx = ctx
        self.body.addWidget(label(
            "The macro records each cast and reel, and keeps a short clip when something goes wrong (Record problems, "
            "under Detection). Open a clip's folder and start with overview.jpg.", "Muted", wrap=True))
        self.list = QWidget()
        self.list.setObjectName("Transparent")
        self.rows = QVBoxLayout(self.list)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.body.addWidget(self.list)
        line = QHBoxLayout()
        self.button = QPushButton("Report a problem")
        self.button.setObjectName("Primary")
        self.result = label("Packs clips, the log and this profile's settings into one file for you to send. "
                            "Nothing is uploaded.", "Faint", wrap=True)
        line.addWidget(self.button)
        line.addWidget(self.result, 1)
        self.body.addLayout(line)
        self.button.clicked.connect(self.make_report)
        self._shown = None
        self.refresh()

    def refresh(self) -> None:
        rows = clips.summary()[:SHOWN]
        if rows == self._shown:
            return
        self._shown = rows
        while self.rows.count():
            old = self.rows.takeAt(0).widget()
            if old is not None:
                old.hide()
                old.deleteLater()
        for r in rows:
            w = QWidget()
            w.setObjectName("Transparent")
            line = QHBoxLayout(w)
            line.setContentsMargins(0, 2, 0, 2)
            words = QVBoxLayout()
            words.setSpacing(0)
            words.addWidget(label(f"{r['problem'].capitalize()}: {r['count']} of {r['of']} {r['kind']}s"
                                  f" ({r['rod'] or 'no rod picked'})", "", wrap=True))
            if r["clips"]:
                words.addWidget(label("Newest clip: " + r["clips"][0]["text"], "Faint", wrap=True))
            line.addLayout(words, 1)
            if r["clips"]:
                b = QPushButton("Open clip")
                b.setObjectName("Outline")
                b.clicked.connect(lambda _=False, name=r["clips"][0]["folder"]: open_folder(clips.folder() / name))
                line.addWidget(b)
            self.rows.addWidget(w)
        if not rows:
            self.rows.addWidget(label("Nothing yet with this version.", "Faint"))

    def make_report(self) -> None:
        try:
            path = report.make(self.ctx.store.profile_values(self.ctx.store.active_profile))
        except OSError as exc:
            log.warning("Could not make the report: %s", exc)
            self.result.setText("Could not save the report. Is the disk full?")
            return
        self.result.setText(f"Saved {path.name} ({shots.human_size(path.stat().st_size)}). Text read off the screen, "
                            "Discord and your Windows user name are left out. Clips show a small part of the game, so "
                            "look through them before you send it.")
        open_folder(path.parent)


def open_folder(folder) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))


def screenshots_page(ctx) -> SettingsPage:
    problems = ProblemsCard(ctx)
    top = Card("On your PC")
    top.body.addWidget(label(
        "Clips of problems and Freeze screen pictures are cleaned up by age and size. Calibration also keeps a few reference shots of each rod's reel, to learn the rod "
        "again later without new reels. Everything stays in the app's data folder and is never uploaded. Only "
        "the Roblox window is saved, never your other screens.", "Muted", wrap=True))
    grid = QGridLayout()
    grid.setHorizontalSpacing(18)
    grid.setVerticalSpacing(4)
    cells = {}
    for row, (key, text) in enumerate((("clips", "Clips of problems"), ("loose", "Single screenshots"), ("refs", "Rod reference shots"),
                                       ("total", "Total"))):
        grid.addWidget(label(text, "Muted"), row, 0)
        cells[key] = label("", "")
        grid.addWidget(cells[key], row, 1)
    grid.setColumnStretch(2, 1)
    top.body.addLayout(grid)
    buttons = QHBoxLayout()
    clean = QPushButton("Clean up now")
    clean.setObjectName("Primary")
    open_it = QPushButton("Open folder")
    open_it.setObjectName("Outline")
    result = label("", "Faint", wrap=True)
    buttons.addWidget(clean)
    buttons.addWidget(open_it)
    buttons.addWidget(result, 1)
    top.body.addLayout(buttons)

    page = SettingsPage(ctx, "Screenshots", "What went wrong, and the clips and pictures the macro keeps.", ["screenshots"],
                        top=top)
    page.content.insertWidget(page.content.indexOf(top), problems)

    def refresh() -> None:
        u = shots.usage()
        cells["clips"].setText(f"{u.clips} clip{'s' if u.clips != 1 else ''}, {shots.human_size(u.clip_bytes)}")
        problems.refresh()
        cells["loose"].setText(f"{u.loose} files, {shots.human_size(u.loose_bytes)}")
        cells["refs"].setText(f"{u.ref_files} files for {u.rods} rod{'s' if u.rods != 1 else ''}, "
                              f"{shots.human_size(u.ref_bytes)}")
        cells["total"].setText(f"{u.files} files, {shots.human_size(u.bytes)}")

    def do_clean() -> None:
        n, freed = ctx.clean_screenshots()
        result.setText(f"Deleted {n} file{'s' if n != 1 else ''} ({shots.human_size(freed)})." if n
                       else "Nothing to delete.")
        refresh()

    clean.clicked.connect(do_clean)
    open_it.clicked.connect(lambda: open_folder(paths.debug_dir()))
    refresh()
    timer = QTimer(page)               # pictures come and go while fishing
    timer.setInterval(5000)
    timer.timeout.connect(lambda: refresh() if page.isVisible() else None)
    timer.start()
    # learned_changed comes after every catch: counting the files then is only worth it on screen.
    connect_alive(ctx.learned_changed, page, lambda: refresh() if page.isVisible() else None)
    page.refresh_usage = refresh
    page.usage_cells = cells
    page.problems = problems
    page.clean_button = clean
    page.clean_result = result
    return page

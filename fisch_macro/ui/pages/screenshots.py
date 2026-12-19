"""Screenshots page: how many debug screenshots there are, the space they take, and clean up."""
from __future__ import annotations

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QPushButton

from fisch_macro import paths
from fisch_macro.core import shots
from fisch_macro.ui.pages.base import SettingsPage
from fisch_macro.ui.widgets import Card, connect_alive, label


def screenshots_page(ctx) -> SettingsPage:
    top = Card("On your PC")
    top.body.addWidget(label(
        "Debug screenshots are saved when a catch fails (with Save debug screenshots on, under Detection) and "
        "with Freeze screen. Calibration also keeps a few reference shots of each rod's reel, to learn the rod "
        "again later without new reels. Everything stays in the app's data folder and is never uploaded. Only "
        "the Roblox window is saved, never your other screens.", "Muted", wrap=True))
    grid = QGridLayout()
    grid.setHorizontalSpacing(18)
    grid.setVerticalSpacing(4)
    cells = {}
    for row, (key, text) in enumerate((("loose", "Debug screenshots"), ("refs", "Rod reference shots"),
                                       ("total", "Total"))):
        grid.addWidget(label(text, "Muted"), row, 0)
        cells[key] = label("", "")
        grid.addWidget(cells[key], row, 1)
    grid.setColumnStretch(2, 1)
    top.body.addLayout(grid)
    buttons = QHBoxLayout()
    clean = QPushButton("Clean up now")
    clean.setObjectName("Primary")
    open_folder = QPushButton("Open folder")
    open_folder.setObjectName("Outline")
    result = label("", "Faint", wrap=True)
    buttons.addWidget(clean)
    buttons.addWidget(open_folder)
    buttons.addWidget(result, 1)
    top.body.addLayout(buttons)

    page = SettingsPage(ctx, "Screenshots", "See and tidy up the pictures the macro keeps.", ["screenshots"], top=top)

    def refresh() -> None:
        u = shots.usage()
        cells["loose"].setText(f"{u.loose} files, {shots.human_size(u.loose_bytes)}")
        cells["refs"].setText(f"{u.ref_files} files for {u.rods} rod{'s' if u.rods != 1 else ''}, "
                              f"{shots.human_size(u.ref_bytes)}")
        cells["total"].setText(f"{u.files} files, {shots.human_size(u.bytes)}")

    def do_clean() -> None:
        n, freed = ctx.clean_screenshots()
        result.setText(f"Deleted {n} file{'s' if n != 1 else ''} ({shots.human_size(freed)})." if n
                       else "Nothing to delete.")
        refresh()

    def do_open() -> None:
        folder = paths.debug_dir()
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    clean.clicked.connect(do_clean)
    open_folder.clicked.connect(do_open)
    refresh()
    timer = QTimer(page)               # pictures come and go while fishing
    timer.setInterval(5000)
    timer.timeout.connect(lambda: refresh() if page.isVisible() else None)
    timer.start()
    # learned_changed comes after every catch: counting the files then is only worth it on screen.
    connect_alive(ctx.learned_changed, page, lambda: refresh() if page.isVisible() else None)
    page.refresh_usage = refresh
    page.usage_cells = cells
    page.clean_button = clean
    page.clean_result = result
    return page

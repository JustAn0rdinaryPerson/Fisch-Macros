"""History page: every past session, filterable, with CSV export."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem,
)

from fisch_macro.ui.pages.base import Page
from fisch_macro.ui.rod_trend import RodTrendChart
from fisch_macro.ui.widgets import Card, label

HISTORY_REFRESH_MS = 5000
RANGES = [("All time", None), ("Today", 0), ("Last 7 days", 7), ("Last 30 days", 30)]
ROD_COLUMNS = ["Rod", "Reels", "Catch rate", "Fish centered in bar", "Last 7 days"]
FISH_COLUMNS = ["Rod", "Fish", "Caught", "Lost", "Heaviest", "Avg reel", "Last caught"]
COLUMNS = ["Started", "Length", "Profile", "Rod", "Caught", "Failed", "Success", "Per hour", "Best streak",
           "Stopped because"]


class HistoryPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "History", "Every finished session, newest first.", parent=parent)
        filters = QHBoxLayout()
        self.profile = QComboBox()
        self.range = QComboBox()
        for text, days in RANGES:
            self.range.addItem(text, days)
        self.demo = QCheckBox("Include demo sessions")
        self.demo.setChecked(True)
        filters.addWidget(label("Profile", "Muted"))
        filters.addWidget(self.profile)
        filters.addSpacing(10)
        filters.addWidget(label("Dates", "Muted"))
        filters.addWidget(self.range)
        filters.addSpacing(10)
        filters.addWidget(self.demo)
        filters.addStretch(1)
        export = QPushButton("Export CSV…")
        self.head_extra.addWidget(export)
        export.clicked.connect(self._export)
        clear = QPushButton("Clear history")
        clear.setObjectName("Danger")
        clear.clicked.connect(self._clear)
        self.head_extra.addWidget(clear)
        self.content.addLayout(filters)

        self.totals = label("", "Muted")
        self.content.addWidget(self.totals)
        card = Card()
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(320)
        card.body.addWidget(self.table)
        self.content.addWidget(card)
        self.empty = label("No sessions yet. Press Start to try the demo, then Stop: the session shows up here.",
                           "Faint", wrap=True)
        self.content.addWidget(self.empty)

        rod_card = Card("Rods over time")
        rod_card.body.addWidget(label(
            "How each rod does: the share of reels it catches, and how centered it keeps the fish in your bar "
            "(100% is dead center; measured during reels since this version). Uses the same filters as above. "
            "Hover the chart for each day's numbers.", "Muted", wrap=True))
        pick = QHBoxLayout()
        pick.addWidget(label("Rod", "Muted"))
        self.rod_pick = QComboBox()
        self.rod_pick.setMinimumWidth(220)
        pick.addWidget(self.rod_pick)
        pick.addStretch(1)
        rod_card.body.addLayout(pick)
        self.rod_chart = RodTrendChart(ctx.palette)
        rod_card.body.addWidget(self.rod_chart)
        self.rod_table = QTableWidget(0, len(ROD_COLUMNS))
        self.rod_table.setHorizontalHeaderLabels(ROD_COLUMNS)
        self.rod_table.verticalHeader().hide()
        self.rod_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.rod_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.rod_table.setShowGrid(False)
        self.rod_table.setAlternatingRowColors(True)
        self.rod_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.rod_table.horizontalHeader().setStretchLastSection(True)
        self.rod_table.setMinimumHeight(140)
        rod_card.body.addWidget(self.rod_table)
        self.content.addWidget(rod_card)
        self.rod_pick.currentIndexChanged.connect(self._show_rod)
        self._trend: dict[str, list] = {}

        fish_card = Card("Fish by rod")
        fish_card.body.addWidget(label(
            "Every fish each rod has caught, read from the catch message (Read fish names in Fishing settings). "
            "Uses the same filters as above.", "Muted", wrap=True))
        self.fish_table = QTableWidget(0, len(FISH_COLUMNS))
        self.fish_table.setHorizontalHeaderLabels(FISH_COLUMNS)
        self.fish_table.verticalHeader().hide()
        self.fish_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.fish_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.fish_table.setShowGrid(False)
        self.fish_table.setAlternatingRowColors(True)
        self.fish_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.fish_table.horizontalHeader().setStretchLastSection(True)
        self.fish_table.setMinimumHeight(240)
        fish_card.body.addWidget(self.fish_table)
        self.content.addWidget(fish_card)
        self.content.addStretch(1)

        for w in (self.profile, self.range):
            w.currentIndexChanged.connect(self.refresh)
        self.demo.toggled.connect(self.refresh)
        # Every catch changes the history. Rebuilding these tables (thousands of rows after a long run)
        # on every catch kept the app busy and slowed fishing down over a night, so the page is only
        # rebuilt while you look at it, at most every few seconds, and when you open it.
        self._stale = False
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(HISTORY_REFRESH_MS)
        self._soon.timeout.connect(self._refresh_if_shown)
        ctx.history_changed.connect(self._history_changed)
        self._rows = []
        self._reload_profiles()

    def _history_changed(self) -> None:
        self._stale = True
        if not self._soon.isActive():
            self._soon.start()

    def _refresh_if_shown(self) -> None:
        if self._stale and self.isVisible():
            self._reload_profiles()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._stale:
            self._reload_profiles()

    def _reload_profiles(self) -> None:
        self._stale = False
        current = self.profile.currentData()
        self.profile.blockSignals(True)
        self.profile.clear()
        self.profile.addItem("All profiles", None)
        for name in self.ctx.history.profiles():
            self.profile.addItem(name, name)
        idx = self.profile.findData(current)
        self.profile.setCurrentIndex(max(idx, 0))
        self.profile.blockSignals(False)
        self.refresh()

    def refresh(self) -> None:
        days = self.range.currentData()
        since = None
        if days is not None:
            midnight = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
            since = midnight - days * 86400
        self._rows = self.ctx.history.sessions(self.profile.currentData(), since, self.demo.isChecked())
        self.table.setRowCount(len(self._rows))
        for r, s in enumerate(self._rows):
            mins = s.active_s / 60
            cells = [time.strftime("%Y-%m-%d %H:%M", time.localtime(s.started_at)),
                     f"{mins:.0f} min" if mins >= 1 else f"{s.active_s:.0f} s",
                     s.profile + (" (demo)" if s.demo else ""), s.rod, str(s.caught), str(s.failed),
                     f"{100 * s.success_rate:.0f}%", f"{s.per_hour:.0f}", str(s.best_streak), s.stop_reason]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c in (4, 5, 6, 7, 8):
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(r, c, item)
        caught = sum(s.caught for s in self._rows)
        failed = sum(s.failed for s in self._rows)
        hours = sum(s.active_s for s in self._rows) / 3600
        self.totals.setText(f"{len(self._rows)} sessions · {caught} fish caught · {failed} failed · "
                            f"{hours:.1f} hours fishing")
        self.empty.setVisible(not self._rows)
        self._refresh_rods(since)
        fish = self.ctx.history.fish_by_rod(self.profile.currentData(), since, self.demo.isChecked())
        self.fish_table.setRowCount(len(fish))
        for r, f in enumerate(fish):
            cells = [f.rod, f.fish, str(f.caught), str(f.lost),
                     f"{f.heaviest_kg:g} kg" if f.heaviest_kg else "", f"{f.avg_reel_s:.1f} s" if f.avg_reel_s else "",
                     time.strftime("%Y-%m-%d %H:%M", time.localtime(f.last_at))]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c in (2, 3, 4, 5):
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.fish_table.setItem(r, c, item)

    def _refresh_rods(self, since) -> None:
        days = self.ctx.history.rod_trend(self.profile.currentData(), since, self.demo.isChecked())
        self._trend = {}
        for d in days:
            self._trend.setdefault(d.rod, []).append(d)
        week = time.time() - 7 * 86400
        rods = sorted(self._trend, key=lambda k: -sum(d.reels for d in self._trend[k]))
        self.rod_table.setRowCount(len(rods))
        for r, rod in enumerate(rods):
            ds = self._trend[rod]
            reels = sum(d.reels for d in ds)
            caught = sum(d.caught for d in ds)
            measured = [d for d in ds if d.centered is not None]
            cent = (sum(d.centered * d.reels for d in measured) / max(1, sum(d.reels for d in measured))
                    if measured else None)
            recent = [d for d in ds if d.day >= week - 86400]
            older = [d for d in ds if d.day < week - 86400]
            trend = ""
            if recent and older:
                rate_new = sum(d.caught for d in recent) / max(1, sum(d.reels for d in recent))
                rate_old = sum(d.caught for d in older) / max(1, sum(d.reels for d in older))
                diff = round((rate_new - rate_old) * 100)
                trend = f"{'+' if diff > 0 else ''}{diff} points catch rate" if diff else "same catch rate"
            cells = [rod, str(reels), f"{caught / reels * 100:.0f}%" if reels else "",
                     f"{cent * 100:.0f}%" if cent is not None else "not measured yet", trend]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c in (1, 2, 3):
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.rod_table.setItem(r, c, item)
        current = self.rod_pick.currentData()
        self.rod_pick.blockSignals(True)
        self.rod_pick.clear()
        for rod in rods:
            self.rod_pick.addItem(rod, rod)
        idx = self.rod_pick.findData(current)
        self.rod_pick.setCurrentIndex(max(idx, 0))
        self.rod_pick.blockSignals(False)
        self._show_rod()

    def _show_rod(self, *_a) -> None:
        self.rod_chart.set_days(self._trend.get(self.rod_pick.currentData(), []))

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export history", "fisch_history.csv", "CSV files (*.csv)")
        if path:
            self.ctx.history.export_csv(self._rows, path)

    def _clear(self) -> None:
        if QMessageBox.question(self, "Clear history", "Delete every saved session? This cannot be undone.") \
                == QMessageBox.Yes:
            self.ctx.history.clear()
            self.ctx.history_changed.emit()

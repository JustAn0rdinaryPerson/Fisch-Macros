"""History page: every past session, filterable, with CSV export."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem,
)

from fisch_macro.ui.pages.base import Page
from fisch_macro.ui.widgets import Card, label

RANGES = [("All time", None), ("Today", 0), ("Last 7 days", 7), ("Last 30 days", 30)]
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
        self.content.addStretch(1)

        for w in (self.profile, self.range):
            w.currentIndexChanged.connect(self.refresh)
        self.demo.toggled.connect(self.refresh)
        ctx.history_changed.connect(self._reload_profiles)
        self._rows = []
        self._reload_profiles()

    def _reload_profiles(self) -> None:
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

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export history", "fisch_history.csv", "CSV files (*.csv)")
        if path:
            self.ctx.history.export_csv(self._rows, path)

    def _clear(self) -> None:
        if QMessageBox.question(self, "Clear history", "Delete every saved session? This cannot be undone.") \
                == QMessageBox.Yes:
            self.ctx.history.clear()
            self.ctx.history_changed.emit()

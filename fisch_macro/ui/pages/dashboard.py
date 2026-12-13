"""Dashboard: session stats, charts, recent catches and the live log."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QGridLayout, QHBoxLayout, QHeaderView, QPlainTextEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout,
)

from fisch_macro.ui.pages.base import Page
from fisch_macro.ui.widgets import Card, Donut, LineChart, StatCard, label


def fmt_seconds(s: float) -> str:
    return f"{s:.1f} s" if s else "–"


class LogView(QPlainTextEdit):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.setObjectName("LogView")
        self.setReadOnly(True)
        self.setMaximumBlockCount(500)
        self.setMinimumHeight(150)
        self.setFrameShape(QPlainTextEdit.NoFrame)
        self.setStyleSheet("background: transparent;")
        for text in ctx.log_lines:
            self.appendPlainText(text)
        ctx.bus.line.connect(self._add)

    def _add(self, text: str, _level: int) -> None:
        self.appendPlainText(text)
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())


class DashboardPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Dashboard", parent=parent)
        self.ctx = ctx
        self.badge = label("Demo mode: simulated catches, no input sent to the game", "DemoBadge")
        self.head_extra.insertWidget(1, self.badge)
        reset = QPushButton("Reset session stats")
        reset.clicked.connect(ctx.controller.reset_stats)
        self.head_extra.addWidget(reset)

        self.cards = {
            "caught": StatCard("Fish caught"),
            "rate": StatCard("Success rate"),
            "per_hour": StatCard("Catches / hour"),
            "reel": StatCard("Avg reel time"),
            "streak": StatCard("Streak"),
        }
        self.stat_grid = QGridLayout()
        self.stat_grid.setSpacing(12)
        self.content.addLayout(self.stat_grid)

        self.chart_card = Card("Catches per 10 minutes")
        self.chart = LineChart(self.pal)
        self.chart_card.body.addWidget(self.chart)
        self.donut_card = Card("Success vs failed")
        row = QHBoxLayout()
        self.donut = Donut(self.pal)
        row.addWidget(self.donut)
        legend = QVBoxLayout()
        self.l_caught = label("", "StatSub")
        self.l_failed = label("")
        self.l_failed.setStyleSheet(f"color: {self.pal.coral_text}; font-size: 12px;")
        self.l_timeouts = label("", "Muted")
        for w in (self.l_caught, self.l_failed, self.l_timeouts):
            legend.addWidget(w)
        legend.addStretch(1)
        row.addLayout(legend)
        row.addStretch(1)
        self.donut_card.body.addLayout(row)
        self.donut_card.body.addStretch(1)
        self.mid_grid = QGridLayout()
        self.mid_grid.setSpacing(12)
        self.content.addLayout(self.mid_grid)

        self.table_card = Card("Recent catches")
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Time", "Result", "Reel", "Shake"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setMinimumHeight(180)
        self.table_card.body.addWidget(self.table)
        self.log_card = Card("Live log")
        self.log = LogView(ctx)
        self.log_card.body.addWidget(self.log)
        self.low_grid = QGridLayout()
        self.low_grid.setSpacing(12)
        self.content.addLayout(self.low_grid)
        self.content.addStretch(1)

        self._columns = 0
        self._layout_for(1100)
        ctx.controller.stats_changed.connect(self.refresh)
        ctx.controller.tick.connect(lambda _s: self.refresh(tick=True))
        ctx.controller.running_changed.connect(lambda _r: self._sync_badge())
        self._sync_badge()
        self.refresh()

    def _sync_badge(self) -> None:
        self.badge.setVisible(self.ctx.controller.engine.demo)

    # ------------------------------------------------------------- layout
    def _layout_for(self, width: int) -> None:
        cols = 5 if width >= 900 else (3 if width >= 640 else 2)
        if cols == self._columns:
            return
        self._columns = cols
        for i, card in enumerate(self.cards.values()):
            self.stat_grid.removeWidget(card)
            self.stat_grid.addWidget(card, i // cols, i % cols)
        for grid, a, b, stretch in ((self.mid_grid, self.chart_card, self.donut_card, (2, 1)),
                                   (self.low_grid, self.table_card, self.log_card, (1, 1))):
            grid.removeWidget(a)
            grid.removeWidget(b)
            for c in range(2):
                grid.setColumnStretch(c, 0)
            if cols == 5:
                grid.addWidget(a, 0, 0)
                grid.addWidget(b, 0, 1)
                grid.setColumnStretch(0, stretch[0])
                grid.setColumnStretch(1, stretch[1])
            else:
                grid.addWidget(a, 0, 0)
                grid.addWidget(b, 1, 0)
                grid.setColumnStretch(0, 1)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._layout_for(self.viewport().width())

    # ------------------------------------------------------------- values
    def refresh(self, tick: bool = False) -> None:
        st = self.ctx.controller.stats
        now = time.time()
        self.cards["caught"].set(str(st.caught), f"+{st.caught_since(600, now)} last 10 min")
        total = st.caught + st.failed
        self.cards["rate"].set(f"{round(100 * st.success_rate)}%" if total else "–", f"{st.failed} failed")
        per_hour = st.per_hour(now)
        self.cards["per_hour"].set(f"{per_hour:.0f}" if per_hour else "–", "this session")
        self.cards["reel"].set(fmt_seconds(st.avg_reel_s), f"shake {fmt_seconds(st.avg_shake_s)}")
        self.cards["streak"].set(str(st.streak), f"best {st.best_streak}")
        self.chart.set_values(st.buckets(10, 12, now))
        if tick:
            return
        self.donut.set_counts(st.caught, st.failed)
        self.l_caught.setText(f"Caught {st.caught}")
        self.l_failed.setText(f"Failed {st.failed}")
        self.l_timeouts.setText(f"Shake timeouts {st.shake_timeouts}")
        recent = list(reversed(st.records[-30:]))
        self.table.setRowCount(len(recent))
        for r, rec in enumerate(recent):
            cells = [time.strftime("%H:%M:%S", time.localtime(rec.at)),
                     "Caught" if rec.ok else f"Failed ({rec.reason})",
                     fmt_seconds(rec.reel_s), fmt_seconds(rec.shake_s)]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c == 1:
                    item.setForeground(QColor(self.pal.seafoam_text if rec.ok else self.pal.coral_text))
                self.table.setItem(r, c, item)


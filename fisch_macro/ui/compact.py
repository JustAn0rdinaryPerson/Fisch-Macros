"""Compact corner view: a small always-on-top panel next to the game."""
from __future__ import annotations

import time
from collections import deque

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from fisch_macro.ui.decor import SeaBackground
from fisch_macro.ui.widgets import Card, LineChart, StateChip, connect_alive, label, repolish


class MiniStat(Card):
    def __init__(self, title: str, parent=None):
        super().__init__(parent=parent)
        self.body.setContentsMargins(10, 6, 10, 8)
        self.body.setSpacing(0)
        self.body.addWidget(label(title, "StatLabel"))
        self.value = label("0", "CardTitle")
        self.value.setStyleSheet("font-size: 20px;")
        self.body.addWidget(self.value)


class CompactView(QWidget):
    def __init__(self, ctx, window, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        pal = ctx.palette
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.sea = SeaBackground(pal)
        outer.addWidget(self.sea)
        lay = QVBoxLayout(self.sea)
        lay.setContentsMargins(14, 12, 14, 40)
        lay.setSpacing(10)

        head = QHBoxLayout()
        title = label("Fischy Macro", "CardTitle")
        head.addWidget(title)
        head.addStretch(1)
        self.demo = label("Demo", "DemoBadge")
        self.demo.setToolTip("Demo mode: simulated catches, no input sent to the game")
        head.addWidget(self.demo)
        full = QPushButton("Full window")
        full.setToolTip("Back to the full dashboard")
        full.clicked.connect(lambda: window.set_mode("windowed"))
        head.addWidget(full)
        lay.addLayout(head)

        c = ctx.controller
        runs = QHBoxLayout()
        self.run = QPushButton("Start")
        self.run.setObjectName("Run")
        self.run.clicked.connect(c.toggle)
        self.pause = QPushButton("Pause")
        self.pause.setObjectName("TopButton")
        self.pause.clicked.connect(c.toggle_pause)
        runs.addWidget(self.run, 1)
        runs.addWidget(self.pause)
        lay.addLayout(runs)

        status = QHBoxLayout()
        self.chip = StateChip()
        status.addWidget(self.chip)
        status.addStretch(1)
        self.timer = label("00:00:00", "TimerValue")
        status.addWidget(self.timer)
        lay.addLayout(status)

        grid = QGridLayout()
        grid.setSpacing(8)
        self.stats = {k: MiniStat(t) for k, t in
                      (("caught", "Caught"), ("rate", "Success"), ("per_hour", "Per hour"), ("streak", "Streak"))}
        for i, w in enumerate(self.stats.values()):
            grid.addWidget(w, i // 2, i % 2)
        lay.addLayout(grid)

        chart_card = Card()
        chart_card.body.setContentsMargins(8, 6, 8, 6)
        chart_card.body.addWidget(label("Catches per 10 min", "StatLabel"))
        self.chart = LineChart(pal, height=60, show_axis=False)
        chart_card.body.addWidget(self.chart)
        lay.addWidget(chart_card)

        self.lines: deque[str] = deque(list(ctx.log_lines)[-3:], maxlen=3)
        self.log = label("", "LogView", wrap=True)
        self.log.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.log.setMinimumHeight(48)
        lay.addWidget(self.log)
        lay.addStretch(1)

        c.running_changed.connect(self._running)
        connect_alive(c.paused_changed, self, lambda p: self.pause.setText("Resume" if p else "Pause"))
        c.state_changed.connect(self.chip.set_state)
        c.tick.connect(self._tick)
        c.stats_changed.connect(self.refresh)
        connect_alive(c.stats_changed, self, lambda: self.demo.setVisible(c.engine.demo))
        ctx.bus.line.connect(self._log)
        self._running(c.running)
        self.chip.set_state(c.state)
        self.demo.setVisible(c.engine.demo)
        self.log.setText("\n".join(self.lines))
        self.refresh()

    def set_decorations(self, on: bool) -> None:
        self.sea.set_decorations(on)

    def _running(self, running: bool) -> None:
        self.run.setText("Stop" if running else "Start")
        self.run.setProperty("running", running)
        repolish(self.run)
        self.pause.setEnabled(running)
        self.pause.setText("Pause")

    def _tick(self, seconds: float) -> None:
        s = int(seconds)
        self.timer.setText(f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}")
        self.refresh()

    def _log(self, text: str, _level: int) -> None:
        self.lines.append(text)
        self.log.setText("\n".join(self.lines))

    def refresh(self) -> None:
        st = self.ctx.controller.stats
        now = time.time()
        total = st.caught + st.failed
        self.stats["caught"].value.setText(str(st.caught))
        self.stats["rate"].value.setText(f"{round(100 * st.success_rate)}%" if total else "–")
        ph = st.per_hour(now)
        self.stats["per_hour"].value.setText(f"{ph:.0f}" if ph else "–")
        self.stats["streak"].value.setText(str(st.streak))
        self.chart.set_values(st.buckets(10, 12, now))

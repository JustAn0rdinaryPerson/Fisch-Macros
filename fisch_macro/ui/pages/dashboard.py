"""Dashboard: session stats, charts, recent catches and the live log."""
from __future__ import annotations

import time

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QPlainTextEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from fisch_macro.ui.pages.base import Page
from fisch_macro.ui import icons
from fisch_macro.ui.widgets import (
    BarChart, Card, GlowProgress, IconBadge, LineChart, RingGauge, SpikeBars, connect_alive, label,
)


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


BADGE_COLORS = (("#4F8BFF", "#3B3BD6"), ("#9B5CFF", "#5B2BD6"), ("#2EC9C0", "#1A7FB8"), ("#FF5FD2", "#B24DFF"))


class HeroCard(Card):
    """The top of Home: what the macro is doing, a big Start/Stop button, and the painted art on the right."""

    radius = 22.0

    def __init__(self, ctx, parent=None):
        super().__init__(parent=parent)
        from fisch_macro.ui.backgrounds import art
        self.ctx = ctx
        self.setFixedHeight(220)
        picture = art("deep_glow_hero.jpg")
        self.art = QPixmap.fromImage(picture) if picture is not None else QPixmap()
        self._art_scaled = QPixmap()
        self.body.setContentsMargins(28, 22, 28, 22)
        self.body.setSpacing(8)
        self.status = label("", "HeroStatus")
        self.body.addWidget(self.status, 0, Qt.AlignLeft)
        self.title = label("Cast. Shake. Reel. Repeat.", "HeroTitle")
        self.body.addWidget(self.title)
        self.line = label("", "HeroLine", wrap=True)
        self.line.setMaximumWidth(620)
        self.body.addWidget(self.line)
        self.body.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(10)
        c = ctx.controller
        self.run = QPushButton("Start fishing")
        self.run.setObjectName("Primary")
        self.run.setMinimumHeight(42)
        self.run.setCursor(Qt.PointingHandCursor)
        self.run.clicked.connect(c.toggle)
        setup = QPushButton("Fishing setup")
        setup.setMinimumHeight(42)
        setup.setCursor(Qt.PointingHandCursor)
        setup.clicked.connect(self._open_setup)
        row.addWidget(self.run)
        row.addWidget(setup)
        row.addStretch(1)
        self.body.addLayout(row)
        connect_alive(c.running_changed, self, lambda _r: self.refresh())
        connect_alive(c.paused_changed, self, lambda _p: self.refresh())
        connect_alive(c.tick, self, lambda _s: self.refresh())
        connect_alive(ctx.setting_changed, self, lambda p, _v: p.startswith(("rod.", "hotkeys.")) and self.refresh())
        self.refresh()

    def _open_setup(self) -> None:
        full = getattr(self.window(), "full", None)
        if full is not None:
            full.open_tab("fishing")

    def refresh(self) -> None:
        from fisch_macro.ui.main_window import fmt_clock
        c = self.ctx.controller
        rod = self.ctx.get("rod.name")
        key = self.ctx.get("hotkeys.emergency_stop") or "the stop key"
        if c.running:
            self.status.setText("  Paused  " if getattr(c, "paused", False) else "  Fishing now  ")
            self.line.setText(f"Running for {fmt_clock(c.stats.elapsed())} on {rod}. Press {key} any time to stop.")
            self.run.setText("Stop fishing")
        else:
            self.status.setText("  Ready  ")
            self.line.setText(f"{rod} is set up. Open Roblox with Fisch, then press Start. {key} stops everything.")
            self.run.setText("Start fishing")

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.art.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        clip = QPainterPath()
        clip.addRoundedRect(r, self.radius, self.radius)
        p.setClipPath(clip)
        h = int(r.height())
        if self._art_scaled.height() != h:
            self._art_scaled = self._faded(self.art.scaledToHeight(h, Qt.SmoothTransformation))
        pic = self._art_scaled
        p.drawPixmap(int(r.right() - pic.width()), int(r.top()), pic)

    @staticmethod
    def _faded(pic: QPixmap) -> QPixmap:
        """The art with its left part fading out, so it melts into the glass and the words stay readable."""
        img = pic.toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied)
        p = QPainter(img)
        p.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        fade = QLinearGradient(0, 0, img.width(), 0)
        fade.setColorAt(0.0, QColor(0, 0, 0, 0))
        fade.setColorAt(0.25, QColor(0, 0, 0, 0))
        fade.setColorAt(0.6, QColor(0, 0, 0, 255))
        p.fillRect(img.rect(), QBrush(fade))
        p.end()
        return QPixmap.fromImage(img)

class StatStrip(Card):
    """The bottom strip: a few small stats, each with a round icon badge."""

    def __init__(self, pal, items, parent=None):
        super().__init__(parent=parent)
        row = QHBoxLayout()
        row.setSpacing(0)
        self.values = {}
        for i, (key, icon_name, title) in enumerate(items):
            if i:
                line = QWidget()
                line.setFixedWidth(1)
                line.setStyleSheet(f"background: {pal.glass_border};")
                row.addWidget(line)
            cell = QHBoxLayout()
            cell.setContentsMargins(14 if i else 0, 2, 14, 2)
            cell.setSpacing(12)
            cell.addWidget(IconBadge(pal, icon_name, colors=BADGE_COLORS[i % len(BADGE_COLORS)]))
            texts = QVBoxLayout()
            texts.setSpacing(0)
            texts.addWidget(label(title, "StatLabel"))
            value = label("–", "BigValue")
            sub = label("", "StatSub")
            texts.addWidget(value)
            texts.addWidget(sub)
            cell.addLayout(texts, 1)
            row.addLayout(cell, 1)
            self.values[key] = (value, sub)
        self.body.addLayout(row)

    def set(self, key: str, value: str, sub: str = "") -> None:
        v, s = self.values[key]
        v.setText(value)
        s.setText(sub)


class MetricCard(Card):
    """Title, a big number with a small change line, and a chart underneath."""

    def __init__(self, title: str, chart, icon_name: str = "", pal=None, parent=None):
        super().__init__(parent=parent)
        head = QHBoxLayout()
        head.addWidget(label(title, "CardTitle"))
        head.addStretch(1)
        if icon_name and pal is not None:
            ic = QLabel()
            ic.setPixmap(icons.icon(icon_name, pal.glow, 20).pixmap(20, 20))
            head.addWidget(ic)
        self.body.addLayout(head)
        self.value = label("–", "BigValue")
        self.sub = label("", "StatSub")
        self.body.addWidget(self.value)
        self.body.addWidget(self.sub)
        self.chart = chart
        self.body.addWidget(chart, 1)

    def set(self, value: str, sub: str = "") -> None:
        self.value.setText(value)
        self.sub.setText(sub)


class DashboardPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Dashboard", parent=parent)
        self.ctx = ctx
        self.badge = label("Demo mode: simulated catches, no input sent to the game", "DemoBadge")
        self.head_extra.insertWidget(1, self.badge)
        reset = QPushButton("Reset session stats")
        reset.clicked.connect(ctx.controller.reset_stats)
        self.head_extra.addWidget(reset)
        self.content.addWidget(label("Your fishing session, all in one place", "Muted"))
        pal = self.pal

        self.hero = HeroCard(ctx)

        from fisch_macro.ui.pages.power import PowerCard
        self.power_card = PowerCard(ctx)     # only shows for a rod with a Sovereign enchant

        # session progress ring
        self.ring_card = Card()
        head = QHBoxLayout()
        head.addWidget(label("Session progress", "CardTitle"))
        head.addStretch(1)
        self.goal = label("", "Muted")
        head.addWidget(self.goal)
        self.ring_card.body.addLayout(head)
        self.ring = RingGauge(pal, 210)
        self.ring_card.body.addWidget(self.ring, 1)
        self.ring_note = label("", "StatSub")
        self.ring_note.setAlignment(Qt.AlignCenter)
        self.ring_card.body.addWidget(self.ring_note)

        self.hour_card = MetricCard("Catches / hour", LineChart(pal, 80, show_axis=False), "history", pal)
        self.reel_card = MetricCard("Avg reel time", SpikeBars(pal, 54), "fishing", pal)

        self.bars_card = Card()
        head = QHBoxLayout()
        head.addWidget(label("Catches per 10 minutes", "CardTitle"))
        head.addStretch(1)
        self.bars_total = label("", "StatSub")
        head.addWidget(self.bars_total)
        self.bars_card.body.addLayout(head)
        self.bars_card.body.addWidget(label("The last two hours", "Muted"))
        self.bars = BarChart(pal, 150)
        self.bars_card.body.addWidget(self.bars, 1)

        self.streak_card = Card()
        head = QHBoxLayout()
        head.addWidget(label("Catch streak", "CardTitle"))
        head.addStretch(1)
        ic = QLabel()
        ic.setPixmap(icons.icon("safety", pal.glow, 20).pixmap(20, 20))
        head.addWidget(ic)
        self.streak_card.body.addLayout(head)
        self.streak_card.body.addStretch(1)
        self.streak_value = label("0 in a row", "BigValue")
        self.streak_card.body.addWidget(self.streak_value)
        self.streak_sub = label("", "Muted")
        self.streak_card.body.addWidget(self.streak_sub)
        bar_row = QHBoxLayout()
        self.streak_bar = GlowProgress(pal)
        bar_row.addWidget(self.streak_bar, 1)
        self.streak_pct = label("", "CardTitle")
        bar_row.addWidget(self.streak_pct)
        self.streak_card.body.addLayout(bar_row)
        self.streak_note = label("", "Faint")
        self.streak_card.body.addWidget(self.streak_note)
        self.streak_card.body.addStretch(1)

        self.strip = StatStrip(pal, [("failed", "safety", "Failed"), ("timeouts", "history", "Shake timeouts"),
                                     ("shake", "fishing", "Avg shake time")])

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

        self.grid = QGridLayout()
        self.grid.setSpacing(14)
        self.content.addLayout(self.grid)
        self.content.addStretch(1)

        self._wide = None
        self._layout_for(1100)
        ctx.controller.stats_changed.connect(self.refresh)
        connect_alive(ctx.controller.tick, self, lambda _s: self.refresh(tick=True))
        connect_alive(ctx.controller.running_changed, self, lambda _r: self._sync_badge())
        ctx.controller.stats_changed.connect(self._sync_badge)
        connect_alive(ctx.setting_changed, self,
                      lambda path, _v: path == "safety.stop_after_catches" and self.refresh())
        self._sync_badge()
        self.refresh()

    def _sync_badge(self) -> None:
        self.badge.setVisible(self.ctx.controller.engine.demo)

    # ------------------------------------------------------------- layout
    def _layout_for(self, width: int) -> None:
        wide = width >= 780
        if wide == self._wide:
            return
        self._wide = wide
        cards = [self.hero, self.power_card, self.ring_card, self.hour_card, self.reel_card, self.bars_card, self.streak_card,
                 self.strip, self.table_card, self.log_card]
        for c in cards:
            self.grid.removeWidget(c)
        for c in range(3):
            self.grid.setColumnStretch(c, 0)
        g = self.grid
        if wide:
            g.addWidget(self.hero, 0, 0, 1, 3)
            g.addWidget(self.power_card, 1, 0, 1, 3)
            g.addWidget(self.ring_card, 2, 0, 2, 2)
            g.addWidget(self.hour_card, 2, 2)
            g.addWidget(self.reel_card, 3, 2)
            g.addWidget(self.bars_card, 4, 0, 1, 2)
            g.addWidget(self.streak_card, 4, 2)
            g.addWidget(self.strip, 5, 0, 1, 3)
            g.addWidget(self.table_card, 6, 0, 1, 2)
            g.addWidget(self.log_card, 6, 2)
            g.setColumnStretch(0, 1)
            g.setColumnStretch(1, 1)
            g.setColumnStretch(2, 1)
        else:
            for i, c in enumerate(cards):
                g.addWidget(c, i, 0)
            g.setColumnStretch(0, 1)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._layout_for(self.viewport().width())

    # ------------------------------------------------------------- values
    def refresh(self, tick: bool = False) -> None:
        st = self.ctx.controller.stats
        now = time.time()
        total = st.caught + st.failed
        goal = self.ctx.get("safety.stop_after_catches")
        if goal:
            self.goal.setText(f"Goal: {goal} fish")
            self.ring.set(st.caught / goal, str(st.caught), "fish caught",
                          f"{round(100 * st.success_rate)}% success" if total else "")
            self.ring_note.setText(f"{max(0, goal - st.caught)} to go")
        else:
            self.goal.setText("Ring: success rate")
            self.ring.set(st.success_rate if total else 0, str(st.caught), "fish caught",
                          f"{round(100 * st.success_rate)}% success" if total else "no casts yet")
            recent = st.caught_since(600, now)
            self.ring_note.setText(f"+{recent} in the last 10 minutes" if total else "Press Start to begin")
        per_hour = st.per_hour(now)
        self.hour_card.set(f"{per_hour:.0f}" if per_hour else "–", "this session")
        buckets = st.buckets(10, 12, now)
        self.hour_card.chart.set_values([b * 6 for b in buckets])
        self.reel_card.set(fmt_seconds(st.avg_reel_s), f"last {min(40, len(st.records))} catches")
        self.reel_card.chart.set_values([r.reel_s for r in st.records[-40:] if r.ok])
        labels = ["" if i % 2 == 0 else f"{(11 - i) * 10}m" for i in range(11)] + ["now"]
        self.bars.set_values(buckets, labels)
        self.bars_total.setText(f"{sum(buckets)} fish")
        target = max(st.best_streak, 10)
        self.streak_value.setText(f"{st.streak} in a row")
        self.streak_sub.setText(f"Best this session: {st.best_streak}")
        self.streak_bar.set_fraction(st.streak / target)
        self.streak_pct.setText(f"{round(100 * st.streak / target)}%")
        self.streak_note.setText("A new best!" if st.streak and st.streak >= st.best_streak and st.streak >= 3
                                 else f"Target: {target}")
        self.strip.set("failed", str(st.failed), f"{st.failed_in_row} in a row now")
        self.strip.set("timeouts", str(st.shake_timeouts), "shake took too long")
        self.strip.set("shake", fmt_seconds(st.avg_shake_s), "per catch")
        if tick:
            return
        recent_rows = list(reversed(st.records[-30:]))
        self.table.setRowCount(len(recent_rows))
        for r, rec in enumerate(recent_rows):
            cells = [time.strftime("%H:%M:%S", time.localtime(rec.at)),
                     "Caught" if rec.ok else f"Failed ({rec.reason})",
                     fmt_seconds(rec.reel_s), fmt_seconds(rec.shake_s)]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c == 1:
                    item.setForeground(QColor(self.pal.seafoam_text if rec.ok else self.pal.coral_text))
                self.table.setItem(r, c, item)

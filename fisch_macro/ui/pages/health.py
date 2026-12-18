"""Health check page: tests the setup and what the macro can see, and explains problems plainly."""
from __future__ import annotations

import html

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton

from fisch_macro.core import health
from fisch_macro.ui.pages.base import Page
from fisch_macro.ui.widgets import Card, label

MARKS = {health.OK: ("✓", "#5FE39A"), health.WARN: ("!", "#FFC857"), health.FAIL: ("✗", "#FF6B6B"),
         health.INFO: ("i", "#7FC8FF")}


class _Relay(QObject):
    """Carries results from the watching thread to the window."""
    tick = Signal(float)
    done = Signal(object)


def render(findings: list[health.Finding]) -> str:
    rows = []
    for f in findings:
        mark, color = MARKS.get(f.level, ("•", "#cccccc"))
        detail = f"<br><span style='opacity:0.75'>{html.escape(f.detail)}</span>" if f.detail else ""
        rows.append(f"<p><b style='color:{color}'>{mark}</b>&nbsp; <b>{html.escape(f.title)}</b>{detail}</p>")
    return "".join(rows)


class HealthPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, "Health check", "Checks that the macro is set up right and can see the game, and "
                         "says in plain words what to fix.", max_width=860, parent=parent)
        setup = Card("1. Setup")
        setup.body.addWidget(label("Checks Roblox, its settings, the resolution, your rod and its calibration, and lists the Fisch "
                                   "settings to check by hand. Instant.",
                                   "Muted", wrap=True))
        self.setup_button = QPushButton("Check setup")
        self.setup_button.setObjectName("Primary")
        self.setup_button.clicked.connect(self.check_setup)
        row = QHBoxLayout()
        row.addWidget(self.setup_button)
        row.addStretch(1)
        setup.body.addLayout(row)
        self.setup_result = label("", "", wrap=True)
        setup.body.addWidget(self.setup_result)
        self.content.addWidget(setup)

        watch = Card("2. Can the macro see fishing?")
        watch.body.addWidget(label(
            f"Press Watch, go to Roblox and fish one fish yourself: cast, shake and reel. For "
            f"{int(health.WATCH_S)} seconds the macro only looks at the screen (it clicks nothing and keeps no "
            "pictures), then tells you which parts it could see.", "Muted", wrap=True))
        self.watch_button = QPushButton("Watch")
        self.watch_button.setObjectName("Primary")
        self.watch_button.clicked.connect(self.toggle_watch)
        row = QHBoxLayout()
        row.addWidget(self.watch_button)
        self.watch_status = label("", "Faint")
        row.addWidget(self.watch_status, 1)
        watch.body.addLayout(row)
        self.watch_result = label("", "", wrap=True)
        watch.body.addWidget(self.watch_result)
        self.content.addWidget(watch)
        self.content.addStretch(1)

        self._relay = _Relay(self)
        self._relay.tick.connect(lambda left: self.watch_status.setText(f"Watching… {left:.0f} s left"))
        self._relay.done.connect(self._watch_done)
        self._watch: health.Watch | None = None

    def check_setup(self) -> list[health.Finding]:
        ctx = self.ctx
        findings = health.setup_checks(ctx.get, calibrated=ctx.rod_calibrated(),
                                       preset_pending=getattr(ctx, "preset_check_pending", lambda: False)(),
                                       hotkeys_ok=ctx.hotkeys.available, demo=ctx.controller.engine.demo)
        findings += health.game_checks(ctx.get) + health.fisch_checklist()
        self.setup_result.setText(render(findings))
        return findings

    def toggle_watch(self) -> None:
        if self._watch is not None:
            self._watch.stop()
            return
        if self.ctx.controller.running:
            self.watch_status.setText("Stop the macro first: the check watches you fish by hand.")
            return
        self.watch_result.setText("")
        self.watch_button.setText("Stop")
        self._watch = health.Watch(self.ctx.get, self._relay.done.emit, self._relay.tick.emit)
        self._watch.start()

    def _watch_done(self, findings) -> None:
        self._watch = None
        self.watch_button.setText("Watch")
        self.watch_status.setText("")
        self.watch_result.setText(render(findings))

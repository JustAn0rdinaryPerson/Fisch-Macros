"""Sell & appraise page: Auto Appraise (Start/Stop, how it's going) and the Auto Sell settings."""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QPushButton

from fisch_macro.ui.pages.base import SettingsPage
from fisch_macro.ui.widgets import Card, connect_alive, label

STEPS = ("Needs the Appraise Anywhere gamepass (the Appraise Fish button in your inventory).\n"
         "1. In Roblox, open the inventory with ` and click the fish to appraise, so you hold it.\n"
         "2. Set what to stop on below, then press Start and click back into Roblox within 10 seconds.\n"
         "It reads every button before clicking it and stops if anything looks wrong. Emergency stop (F8) "
         "or Stop here end it at once.")


def appraise_page(ctx) -> SettingsPage:
    card = Card("Auto Appraise")
    card.body.addWidget(label(STEPS, "Muted", wrap=True))
    row = QHBoxLayout()
    button = QPushButton("Start")
    button.setObjectName("Primary")
    row.addWidget(button)
    row.addStretch(1)
    card.body.addLayout(row)
    status = label("", "", wrap=True)
    card.body.addWidget(status)
    runner = ctx.appraise

    def toggle():
        if runner.running:
            runner.stop()
            status.setText("Stopping…")
            return
        problem = runner.start()
        status.setText(problem or "Click into Roblox now. Appraising…")

    def show_progress(info: dict):
        kg = f", {info['kg']:g} kg" if info.get("kg") is not None else ""
        status.setText(f"Try {info['tries']}: spent {info['spent']:,} C$ so far{kg}.")

    button.clicked.connect(toggle)
    connect_alive(runner.running_changed, button, lambda on: button.setText("Stop" if on else "Start"))
    connect_alive(runner.progress, status, show_progress)
    connect_alive(runner.finished, status, lambda reason: status.setText(f"Stopped: {reason}."))
    button.setText("Stop" if runner.running else "Start")
    return SettingsPage(ctx, "Sell & appraise", "Appraises the fish you hold until it gets the mutation or "
                        "weight you want, and sells your fish while fishing.", ["appraise", "selling"], top=card)

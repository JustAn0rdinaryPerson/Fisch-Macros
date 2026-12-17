"""The Discord alert card: enter, test or remove your webhook. The address never goes in settings."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton

from fisch_macro import notify
from fisch_macro.ui.widgets import Card, label


class _Relay(QObject):
    result = Signal(bool, str)


class DiscordCard(Card):
    def __init__(self, ctx, parent=None):
        super().__init__("Discord alert", parent)
        self.ctx = ctx
        self.body.addWidget(label(
            "Paste a webhook from your own Discord channel (channel settings > Integrations > Webhooks > Copy "
            "Webhook URL). It stays on this PC only, encrypted with your Windows account: it is never put in "
            "settings.toml, a shared profile or the log. The same webhook is used for event alerts (Alerts page) and "
            "for the stop and goal alert (Safety page).",
            "Muted", wrap=True))
        self.status = label("", "Faint", wrap=True)
        self.body.addWidget(self.status)
        self.edit = QLineEdit()
        self.edit.setEchoMode(QLineEdit.Password)
        self.edit.setPlaceholderText("https://discord.com/api/webhooks/…")
        self.edit.setMaxLength(300)
        self.body.addWidget(self.edit)
        row = QHBoxLayout()
        self.save = QPushButton("Save")
        self.save.setObjectName("Primary")
        self.test = QPushButton("Send a test")
        self.test.setObjectName("Outline")
        self.remove = QPushButton("Remove")
        self.remove.setObjectName("Danger")
        for b in (self.save, self.test, self.remove):
            row.addWidget(b)
        row.addStretch(1)
        self.body.addLayout(row)
        self.save.clicked.connect(self._save)
        self.test.clicked.connect(self._test)
        self.remove.clicked.connect(self._remove)
        self._relay = _Relay(self)
        self._relay.result.connect(lambda ok, msg: self.status.setText(
            "Test sent: check your Discord channel." if ok else msg))
        self.refresh()

    def showEvent(self, event) -> None:      # the card is on two pages; show what's saved now
        self.refresh()
        super().showEvent(event)

    def refresh(self) -> None:
        url = notify.load_webhook()
        self.status.setText(f"Webhook saved: {notify.masked(url)}" if url else "No webhook saved.")
        self.test.setEnabled(bool(url))
        self.remove.setEnabled(bool(url))

    def _save(self) -> None:
        try:
            notify.save_webhook(self.edit.text())
        except (notify.NotifyError, OSError) as exc:
            self.status.setText(str(exc) if isinstance(exc, notify.NotifyError) else "Couldn't save it on this PC.")
            return
        self.edit.clear()
        self.refresh()

    def _test(self) -> None:
        if not hasattr(self.ctx, "notifier"):
            self.ctx.notifier = notify.Notifier()
        if self.ctx.notifier.post("Test from Fischy Macro: alerts will show up here.", self._relay.result.emit):
            self.status.setText("Sending…")
        else:
            self.status.setText("Wait a few seconds between messages.")

    def _remove(self) -> None:
        notify.forget_webhook()
        self.refresh()

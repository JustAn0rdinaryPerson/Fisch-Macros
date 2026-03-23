"""Discord webhook integration for notifications and screenshots"""

import io
import json
import threading
from datetime import datetime

import requests


class DiscordWebhook:
    def __init__(self, config_manager):
        self.config = config_manager

    @property
    def enabled(self):
        return self.config.get("discord.enabled", False)

    @property
    def webhook_url(self):
        return self.config.get("discord.webhook_url", "")

    def send_message(self, content: str):
        if not self.enabled or not self.webhook_url:
            return
        threading.Thread(
            target=self._post,
            args=({"content": content, "username": "APEX Fisch Macro"},),
            daemon=True,
        ).start()

    def send_embed(self, title: str, description: str, color: int = 0xFF2D2D, fields=None):
        if not self.enabled or not self.webhook_url:
            return

        embed = {
            "title": title,
            "description": description,
            "color": color,
            "timestamp": datetime.utcnow().isoformat(),
            "footer": {"text": "APEX Fisch Macro v1.0.0"},
        }
        if fields:
            embed["fields"] = fields

        payload = {
            "username": "APEX Fisch Macro",
            "embeds": [embed],
        }
        threading.Thread(target=self._post, args=(payload,), daemon=True).start()

    def send_screenshot(self, image_bytes: bytes, message: str = ""):
        if not self.enabled or not self.webhook_url:
            return

        def _send():
            try:
                files = {"file": ("screenshot.png", io.BytesIO(image_bytes), "image/png")}
                data = {"username": "APEX Fisch Macro"}
                if message:
                    data["content"] = message
                requests.post(self.webhook_url, data=data, files=files, timeout=10)
            except Exception as e:
                print(f"Webhook screenshot error: {e}")

        threading.Thread(target=_send, daemon=True).start()

    def test_webhook(self):
        if not self.webhook_url:
            return False, "No webhook URL configured"
        try:
            payload = {
                "username": "APEX Fisch Macro",
                "embeds": [{
                    "title": "Webhook Test",
                    "description": "APEX Fisch Macro webhook is working!",
                    "color": 0xFF2D2D,
                    "footer": {"text": "APEX v1.0.0"},
                }],
            }
            resp = requests.post(self.webhook_url, json=payload, timeout=10)
            if resp.status_code in (200, 204):
                return True, "Webhook test successful!"
            return False, f"HTTP {resp.status_code}"
        except Exception as e:
            return False, str(e)

    def _post(self, payload: dict):
        try:
            requests.post(self.webhook_url, json=payload, timeout=10)
        except Exception as e:
            print(f"Webhook error: {e}")

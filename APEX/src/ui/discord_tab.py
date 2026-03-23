"""Discord Tab - Webhook notifications and screenshots"""

import customtkinter as ctk
from src.ui.theme import COLORS, FONTS
from src.ui.widgets import SectionHeader, SettingToggle, SettingDropdown, SettingEntry, SettingSlider


class DiscordTab(ctk.CTkScrollableFrame):
    def __init__(self, parent, config, webhook=None, **kwargs):
        super().__init__(
            parent, fg_color=COLORS["bg_dark"],
            scrollbar_button_color=COLORS["scrollbar"],
            scrollbar_button_hover_color=COLORS["scrollbar_hover"],
            **kwargs
        )
        self.config = config
        self.webhook = webhook
        self._build_ui()

    def _build_ui(self):
        # === DISCORD WEBHOOK ===
        SectionHeader(self, "DISCORD WEBHOOK", "\U0001f4ac").pack(fill="x", padx=10)

        self.enabled = SettingToggle(
            self, "Enable Discord Notifications",
            initial=self.config.get("discord.enabled", False),
            command=self._on_toggle
        )
        self.enabled.pack(fill="x", padx=15, pady=2)

        # Webhook URL
        url_frame = ctk.CTkFrame(self, fg_color="transparent")
        url_frame.pack(fill="x", padx=15, pady=(10, 2))

        ctk.CTkLabel(
            url_frame, text="Webhook URL",
            font=FONTS["body"], text_color=COLORS["text_primary"]
        ).pack(anchor="w")

        self.url_var = ctk.StringVar(value=self.config.get("discord.webhook_url", ""))
        self.url_entry = ctk.CTkEntry(
            url_frame, textvariable=self.url_var,
            height=35, fg_color=COLORS["bg_input"],
            border_color=COLORS["border"],
            text_color=COLORS["text_primary"],
            font=FONTS["small"],
            corner_radius=6,
            placeholder_text="https://discord.com/api/webhooks/..."
        )
        self.url_entry.pack(fill="x", pady=5)
        self.url_var.trace_add("write", lambda *_: self.config.set("discord.webhook_url", self.url_var.get()))

        # Message style
        self.msg_style = SettingDropdown(
            self, "Message Style",
            values=["Screenshot", "Embed", "Text"],
            initial=self.config.get("discord.message_style", "Screenshot"),
            command=lambda v: self.config.set("discord.message_style", v)
        )
        self.msg_style.pack(fill="x", padx=15, pady=2)

        # === SCREENSHOT OPTIONS ===
        SectionHeader(self, "SCREENSHOT OPTIONS", "\U0001f4f8").pack(fill="x", padx=10, pady=(15, 0))

        self.loops_per = SettingSlider(
            self, "Loops Per Screenshot",
            from_=1, to=50, initial=self.config.get("discord.loops_per_screenshot", 10),
            command=lambda v: self.config.set("discord.loops_per_screenshot", int(v))
        )
        self.loops_per.pack(fill="x", padx=15, pady=2)

        # Test webhook button
        self.test_btn = ctk.CTkButton(
            self, text="Test Webhook", width=200, height=40,
            font=FONTS["subheading"],
            fg_color=COLORS["bg_card"],
            hover_color=COLORS["bg_card_hover"],
            border_color=COLORS["accent_red"],
            border_width=1,
            text_color=COLORS["text_primary"],
            corner_radius=8,
            command=self._test_webhook
        )
        self.test_btn.pack(pady=20)

        self.test_result = ctk.CTkLabel(
            self, text="", font=FONTS["small"],
            text_color=COLORS["text_secondary"]
        )
        self.test_result.pack()

        # Spacer
        ctk.CTkFrame(self, height=20, fg_color="transparent").pack()

    def _on_toggle(self):
        self.config.set("discord.enabled", self.enabled.value)

    def _test_webhook(self):
        if not self.webhook:
            self.test_result.configure(text="Webhook not initialized", text_color=COLORS["error"])
            return

        self.test_btn.configure(text="Testing...", state="disabled")
        self.test_result.configure(text="", text_color=COLORS["text_secondary"])

        import threading
        def _do_test():
            success, msg = self.webhook.test_webhook()
            self.after(0, lambda: self._show_test_result(success, msg))

        threading.Thread(target=_do_test, daemon=True).start()

    def _show_test_result(self, success, message):
        self.test_btn.configure(text="Test Webhook", state="normal")
        color = COLORS["success"] if success else COLORS["error"]
        self.test_result.configure(text=message, text_color=color)

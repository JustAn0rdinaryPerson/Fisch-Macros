"""Totem Tab - Auto totem, auto potions, totem sequences"""

import customtkinter as ctk
from src.ui.theme import COLORS, FONTS
from src.ui.widgets import SectionHeader, SettingDropdown, SettingSlider, SequenceStep


class TotemTab(ctk.CTkScrollableFrame):
    def __init__(self, parent, config, **kwargs):
        super().__init__(
            parent, fg_color=COLORS["bg_dark"],
            scrollbar_button_color=COLORS["scrollbar"],
            scrollbar_button_hover_color=COLORS["scrollbar_hover"],
            **kwargs
        )
        self.config = config
        self._build_ui()

    def _build_ui(self):
        # === AUTO TOTEM ===
        SectionHeader(self, "AUTO TOTEM", "\U0001f9ff").pack(fill="x", padx=10)

        self.auto_totem = SettingDropdown(
            self, "Auto Totem",
            values=["Disabled", "Aurora", "Night", "Glow", "Rainbow", "Shiny", "Sparkling", "Mutation"],
            initial=self.config.get("totem.auto_totem", "Disabled"),
            command=self._on_totem_change
        )
        self.auto_totem.pack(fill="x", padx=15, pady=2)

        # Trigger mode & cycle count
        self.totem_options = ctk.CTkFrame(self, fg_color="transparent")

        self.trigger_mode = SettingDropdown(
            self.totem_options, "Trigger Mode",
            values=["Cycles", "Timer"],
            initial=self.config.get("totem.trigger_mode", "Cycles"),
            command=lambda v: self.config.set("totem.trigger_mode", v)
        )
        self.trigger_mode.pack(fill="x", padx=15, pady=2)

        self.check_every = SettingSlider(
            self.totem_options, "Check Every (Cycles)",
            from_=1, to=100, initial=self.config.get("totem.check_every_cycles", 30),
            command=lambda v: self.config.set("totem.check_every_cycles", int(v))
        )
        self.check_every.pack(fill="x", padx=15, pady=2)

        # === AURORA SEQUENCE ===
        self.aurora_frame = ctk.CTkFrame(self, fg_color="transparent")

        ctk.CTkLabel(
            self.aurora_frame, text="AURORA SEQUENCE",
            font=FONTS["small"], text_color=COLORS["text_muted"]
        ).pack(anchor="w", padx=15, pady=(10, 5))

        aurora_steps = [
            ("\u2753", "If Day Detected", None),
            ("\U0001f392", "Equipment Bag", None),
            ("\u23f1", "Delay", "0.1"),
            ("\U0001f392", "Equipment Bag", None),
            ("\u2600", "Equip Sundial", None),
            ("\u23f1", "Delay", "0.075"),
            ("\U0001f392", "Equipment Bag", None),
            ("\u2728", "Equip Special Totem", None),
            ("\u23f1", "Delay", "0.075"),
            ("\U0001f392", "Equipment Bag", None),
            ("\U0001f389", "Pop Special Totem", None),
            ("\U0001f319", "Pull for Moon", "02"),
        ]

        for icon, label, value in aurora_steps:
            step = SequenceStep(
                self.aurora_frame, icon, label,
                value=value if value else ""
            )
            step.pack(fill="x", padx=15, pady=2)

        # === GENERIC TOTEM SEQUENCE ===
        self.generic_frame = ctk.CTkFrame(self, fg_color="transparent")

        ctk.CTkLabel(
            self.generic_frame, text="TOTEM SEQUENCE",
            font=FONTS["small"], text_color=COLORS["text_muted"]
        ).pack(anchor="w", padx=15, pady=(10, 5))

        generic_steps = [
            ("\U0001f392", "Equipment Bag", None),
            ("\u23f1", "Delay", "0.1"),
            ("\u2728", "Equip Special Totem", None),
            ("\u23f1", "Delay", "0.075"),
            ("\U0001f392", "Equipment Bag", None),
            ("\U0001f389", "Pop Special Totem", None),
        ]

        for icon, label, value in generic_steps:
            step = SequenceStep(
                self.generic_frame, icon, label,
                value=value if value else ""
            )
            step.pack(fill="x", padx=15, pady=2)

        # === AUTO POTIONS ===
        SectionHeader(self, "AUTO POTIONS", "\U0001f9ea").pack(fill="x", padx=10, pady=(15, 0))

        self.auto_potions = SettingDropdown(
            self, "Auto Potions",
            values=["Disabled", "Enabled"],
            initial=self.config.get("totem.auto_potions", "Disabled"),
            command=lambda v: self.config.set("totem.auto_potions", v)
        )
        self.auto_potions.pack(fill="x", padx=15, pady=2)

        # Spacer
        ctk.CTkFrame(self, height=20, fg_color="transparent").pack()

        self._on_totem_change(self.config.get("totem.auto_totem", "Disabled"))

    def _on_totem_change(self, totem_type):
        self.config.set("totem.auto_totem", totem_type)

        self.totem_options.pack_forget()
        self.aurora_frame.pack_forget()
        self.generic_frame.pack_forget()

        if totem_type != "Disabled":
            self.totem_options.pack(fill="x")
            if totem_type == "Aurora":
                self.aurora_frame.pack(fill="x")
            else:
                self.generic_frame.pack(fill="x")

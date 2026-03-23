"""Main Tab - Display capture, hotkeys, GUI settings, auto-select rod"""

import customtkinter as ctk
from src.ui.theme import COLORS, FONTS
from src.ui.widgets import (
    SectionHeader, SettingToggle, SettingDropdown,
    HotkeyButton, SettingEntry, SettingSlider, SequenceStep
)


class MainTab(ctk.CTkScrollableFrame):
    def __init__(self, parent, config, capture=None, **kwargs):
        super().__init__(
            parent, fg_color=COLORS["bg_dark"],
            scrollbar_button_color=COLORS["scrollbar"],
            scrollbar_button_hover_color=COLORS["scrollbar_hover"],
            **kwargs
        )
        self.config = config
        self.capture = capture
        self._build_ui()

    def _build_ui(self):
        # === DISPLAY CAPTURE ===
        SectionHeader(self, "DISPLAY CAPTURE", "\U0001f5b5").pack(fill="x", padx=10)

        self.capture_mode = SettingDropdown(
            self, "Capture Mode",
            values=["MSS", "DXCAM"],
            initial=self.config.get("capture_mode", "MSS"),
            command=self._on_capture_mode
        )
        self.capture_mode.pack(fill="x", padx=15, pady=2)

        # === HOTKEY CONFIGURATION ===
        SectionHeader(self, "HOTKEY CONFIGURATION", "\u2328").pack(fill="x", padx=10, pady=(15, 0))

        hotkeys_data = [
            ("Start/Stop", "start_stop"),
            ("Change Area", "change_area"),
            ("Exit", "exit"),
            ("Fishing Rod", "fishing_rod"),
            ("Equipment Bag", "equipment_bag"),
            ("Mystic Mirror", "mystic_mirror"),
            ("Special Totem", "special_totem"),
            ("Sundial", "sundial"),
            ("Potion", "potion"),
        ]

        self.hotkey_widgets = {}
        for label, key_name in hotkeys_data:
            current = self.config.get(f"hotkeys.{key_name}", "")
            hk = HotkeyButton(
                self, label, current,
                on_rebind=lambda new_key, k=key_name: self._on_hotkey_rebind(k, new_key)
            )
            hk.pack(fill="x", padx=15, pady=2)
            self.hotkey_widgets[key_name] = hk

        # === GUI SETTINGS ===
        SectionHeader(self, "GUI SETTINGS", "\U0001f527").pack(fill="x", padx=10, pady=(15, 0))

        gui_toggles = [
            ("Always On Top", "always_on_top"),
            ("Auto Minimize", "auto_minimize"),
            ("Auto Focus", "auto_focus"),
            ("Auto Maximize", "auto_maximize"),
            ("Perfect Cast Overlay", "perfect_cast_overlay"),
            ("Fishing Overlay", "fishing_overlay"),
            ("Status Overlay", "status_overlay"),
        ]

        self.gui_toggles = {}
        for label, key in gui_toggles:
            initial = self.config.get(f"gui_settings.{key}", False)
            toggle = SettingToggle(
                self, label, initial=initial,
                command=lambda k=key: self._on_gui_toggle(k)
            )
            toggle.pack(fill="x", padx=15, pady=2)
            self.gui_toggles[key] = toggle

        # === AUTO SELECT ROD ===
        SectionHeader(self, "AUTO SELECT ROD", "\U0001f3a3").pack(fill="x", padx=10, pady=(15, 0))

        self.auto_rod = SettingToggle(
            self, "Auto Select Rod",
            initial=self.config.get("auto_select_rod", True),
            command=self._on_auto_rod_toggle
        )
        self.auto_rod.pack(fill="x", padx=15, pady=2)

        # Auto select rod sequence
        ctk.CTkLabel(
            self, text="AUTO SELECT ROD SEQUENCE",
            font=FONTS["small"], text_color=COLORS["text_muted"]
        ).pack(anchor="w", padx=15, pady=(10, 5))

        seq = self.config.get("auto_select_rod_sequence", {})

        self.rod_delay_step = SequenceStep(
            self, "\u23f1", "Delay",
            value=str(seq.get("rod_delay", 1.25)),
            on_change=lambda v: self.config.set("auto_select_rod_sequence.rod_delay", float(v) if v else 0)
        )
        self.rod_delay_step.pack(fill="x", padx=15, pady=2)

        self.bag_step = SequenceStep(
            self, "\U0001f392", "Equipment Bag",
            value=""
        )
        self.bag_step.pack(fill="x", padx=15, pady=2)

        self.bag_delay_step = SequenceStep(
            self, "\u23f1", "Delay",
            value=str(seq.get("bag_delay", 0.5)),
            on_change=lambda v: self.config.set("auto_select_rod_sequence.bag_delay", float(v) if v else 0)
        )
        self.bag_delay_step.pack(fill="x", padx=15, pady=2)

        # Spacer
        ctk.CTkFrame(self, height=20, fg_color="transparent").pack()

    def _on_capture_mode(self, value):
        self.config.set("capture_mode", value)
        if self.capture:
            self.capture.set_mode(value)

    def _on_hotkey_rebind(self, key_name, new_key):
        self.config.set(f"hotkeys.{key_name}", new_key)

    def _on_gui_toggle(self, key):
        val = self.gui_toggles[key].value
        self.config.set(f"gui_settings.{key}", val)

    def _on_auto_rod_toggle(self):
        self.config.set("auto_select_rod", self.auto_rod.value)

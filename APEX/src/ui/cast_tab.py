"""Cast Tab - Cast configuration, perfect cast settings, sequences"""

import customtkinter as ctk
from src.ui.theme import COLORS, FONTS
from src.ui.widgets import (
    SectionHeader, SettingDropdown, SettingSlider,
    SettingToggle, SequenceStep
)


class CastTab(ctk.CTkScrollableFrame):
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
        # === CAST CONFIGURATION ===
        SectionHeader(self, "CAST CONFIGURATION", "\U0001f3af").pack(fill="x", padx=10)

        self.cast_style = SettingDropdown(
            self, "Cast Style",
            values=["Normal", "Perfect", "Disabled"],
            initial=self.config.get("cast.style", "Normal"),
            command=self._on_style_change
        )
        self.cast_style.pack(fill="x", padx=15, pady=2)

        # === PERFECT CAST RELEASE SETTINGS ===
        self.perfect_frame = ctk.CTkFrame(self, fg_color="transparent")

        SectionHeader(self.perfect_frame, "PERFECT CAST RELEASE SETTINGS", "\u2728").pack(fill="x", padx=10)

        self.release_style = SettingDropdown(
            self.perfect_frame, "Release Style",
            values=["Idiotproof", "Velocity-Percentage", "Prediction", "GigaDigitalBrainMode"],
            initial=self.config.get("cast.perfect_cast.release_style", "Idiotproof"),
            command=lambda v: self.config.set("cast.perfect_cast.release_style", v)
        )
        self.release_style.pack(fill="x", padx=15, pady=2)

        pc = self.config.get("cast.perfect_cast", {})

        self.green_tol = SettingSlider(
            self.perfect_frame, "Green Color Tolerance",
            from_=0, to=50, initial=pc.get("green_color_tolerance", 15),
            command=lambda v: self.config.set("cast.perfect_cast.green_color_tolerance", int(v))
        )
        self.green_tol.pack(fill="x", padx=15, pady=2)

        self.white_tol = SettingSlider(
            self.perfect_frame, "White Color Tolerance",
            from_=0, to=50, initial=pc.get("white_color_tolerance", 15),
            command=lambda v: self.config.set("cast.perfect_cast.white_color_tolerance", int(v))
        )
        self.white_tol.pack(fill="x", padx=15, pady=2)

        self.fail_timeout = SettingSlider(
            self.perfect_frame, "Fail Scan Timeout",
            from_=1, to=10, initial=pc.get("fail_scan_timeout", 3),
            command=lambda v: self.config.set("cast.perfect_cast.fail_scan_timeout", int(v))
        )
        self.fail_timeout.pack(fill="x", padx=15, pady=2)

        self.scan_fps = SettingSlider(
            self.perfect_frame, "Scan FPS",
            from_=30, to=300, initial=pc.get("scan_fps", 150),
            command=lambda v: self.config.set("cast.perfect_cast.scan_fps", int(v))
        )
        self.scan_fps.pack(fill="x", padx=15, pady=2)

        # Idiotproof description
        self.idiotproof_label = ctk.CTkLabel(
            self.perfect_frame,
            text="IDIOTPROOF\nFill%-based release with predictive offset. Uses both white edges\nfor accurate detection. Single slider replaces velocity bands.",
            font=FONTS["small"],
            text_color=COLORS["text_muted"],
            justify="left"
        )
        self.idiotproof_label.pack(anchor="w", padx=15, pady=5)

        self.release_timing = SettingSlider(
            self.perfect_frame, "Release Timing",
            from_=-10, to=10, initial=pc.get("release_timing", 0), step=0.5,
            command=lambda v: self.config.set("cast.perfect_cast.release_timing", float(v))
        )
        self.release_timing.pack(fill="x", padx=15, pady=2)

        ctk.CTkLabel(
            self.perfect_frame,
            text="Negative = release earlier (stronger on fast bars).\nPositive = release later (threshold shifts toward 100%).",
            font=FONTS["tiny"],
            text_color=COLORS["text_muted"],
            justify="left"
        ).pack(anchor="w", padx=15, pady=(0, 10))

        # === NORMAL CAST SEQUENCE ===
        self.normal_frame = ctk.CTkFrame(self, fg_color="transparent")

        ctk.CTkLabel(
            self.normal_frame, text="NORMAL CAST SEQUENCE",
            font=FONTS["small"], text_color=COLORS["text_muted"]
        ).pack(anchor="w", padx=15, pady=(10, 5))

        ns = self.config.get("cast.normal_sequence", {})

        SequenceStep(self.normal_frame, "\u23f1", "Delay", value=str(ns.get("initial_delay", 1.25)),
                     on_change=lambda v: self.config.set("cast.normal_sequence.initial_delay", float(v) if v else 0)
                     ).pack(fill="x", padx=15, pady=2)

        SequenceStep(self.normal_frame, "\U0001f5b1", "Hold Left Click", value=""
                     ).pack(fill="x", padx=15, pady=2)

        SequenceStep(self.normal_frame, "\u23f1", "Delay", value=str(ns.get("hold_delay", 0.5)),
                     on_change=lambda v: self.config.set("cast.normal_sequence.hold_delay", float(v) if v else 0)
                     ).pack(fill="x", padx=15, pady=2)

        SequenceStep(self.normal_frame, "\u25cb", "Release Left Click", value=""
                     ).pack(fill="x", padx=15, pady=2)

        SequenceStep(self.normal_frame, "\u23f1", "Delay", value=str(ns.get("release_delay", 1)),
                     on_change=lambda v: self.config.set("cast.normal_sequence.release_delay", float(v) if v else 0)
                     ).pack(fill="x", padx=15, pady=2)

        # === PERFECT CAST SEQUENCE ===
        self.perfect_seq_frame = ctk.CTkFrame(self, fg_color="transparent")

        ctk.CTkLabel(
            self.perfect_seq_frame, text="PERFECT CAST SEQUENCE",
            font=FONTS["small"], text_color=COLORS["text_muted"]
        ).pack(anchor="w", padx=15, pady=(10, 5))

        ps = self.config.get("cast.perfect_sequence", {})

        seq_steps = [
            ("\u23f1", "Delay", "delay_1", 0),
            ("\U0001f50d", "Zoom Out", "zoom_out", 13),
            ("\u23f1", "Delay", "delay_2", 0),
            ("\U0001f50d", "Zoom In", "zoom_in", 6),
            ("\u23f1", "Delay", "delay_3", 8),
            ("\u2b07", "Look Down", "look_down", 2000),
            ("\u23f1", "Delay", "delay_4", 0.2),
            ("\u2b06", "Look Up", "look_up", 900),
            ("\u23f1", "Delay", "delay_5", 0.2),
            ("\U0001f5b1", "Hold Left Click", None, None),
            ("\u23f1", "Delay", "hold_delay", 0),
            ("\u2728", "Perfect Cast Release", None, None),
            ("\u23f1", "Delay", "delay_6", 0),
            ("\U0001f50d", "Zoom In", "zoom_in_2", 5),
            ("\u23f1", "Delay", "delay_7", 0),
            ("\u2b06", "Look Up", "look_up_2", 2000),
            ("\u23f1", "Delay", "delay_8", 0.2),
        ]

        for icon, label, key, default in seq_steps:
            if key is None:
                SequenceStep(self.perfect_seq_frame, icon, label, value=""
                             ).pack(fill="x", padx=15, pady=2)
            else:
                val = ps.get(key, default)
                SequenceStep(
                    self.perfect_seq_frame, icon, label, value=str(val),
                    on_change=lambda v, k=key: self.config.set(f"cast.perfect_sequence.{k}", float(v) if v else 0)
                ).pack(fill="x", padx=15, pady=2)

        # Spacer
        ctk.CTkFrame(self, height=20, fg_color="transparent").pack()

        # Show appropriate frames
        self._on_style_change(self.config.get("cast.style", "Normal"))

    def _on_style_change(self, style):
        self.config.set("cast.style", style)

        self.normal_frame.pack_forget()
        self.perfect_frame.pack_forget()
        self.perfect_seq_frame.pack_forget()

        if style == "Normal":
            self.normal_frame.pack(fill="x")
        elif style == "Perfect":
            self.perfect_frame.pack(fill="x")
            self.perfect_seq_frame.pack(fill="x")

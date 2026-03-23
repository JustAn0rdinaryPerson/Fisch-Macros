"""Shake Tab - Shake minigame configuration"""

import customtkinter as ctk
from src.ui.theme import COLORS, FONTS
from src.ui.widgets import SectionHeader, SettingDropdown, SettingSlider


class ShakeTab(ctk.CTkScrollableFrame):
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
        # === SHAKE CONFIGURATION ===
        SectionHeader(self, "SHAKE CONFIGURATION", "\U0001f4a5").pack(fill="x", padx=10)

        self.shake_style = SettingDropdown(
            self, "Shake Style",
            values=["Pixel", "Navigation", "Circle", "Disabled"],
            initial=self.config.get("shake.style", "Pixel"),
            command=self._on_style_change
        )
        self.shake_style.pack(fill="x", padx=15, pady=2)

        # === PIXEL OPTIONS ===
        self.pixel_frame = ctk.CTkFrame(self, fg_color="transparent")

        SectionHeader(self.pixel_frame, "PIXEL OPTIONS", "\U0001f534").pack(fill="x", padx=10)

        opts = self.config.get("shake.pixel_options", {})

        self.click_count = SettingSlider(
            self.pixel_frame, "Click Count",
            from_=1, to=5, initial=opts.get("click_count", 1),
            command=lambda v: self.config.set("shake.pixel_options.click_count", int(v))
        )
        self.click_count.pack(fill="x", padx=15, pady=2)

        self.color_tol = SettingSlider(
            self.pixel_frame, "Color Tolerance",
            from_=0, to=50, initial=opts.get("color_tolerance", 0),
            command=lambda v: self.config.set("shake.pixel_options.color_tolerance", int(v))
        )
        self.color_tol.pack(fill="x", padx=15, pady=2)

        self.pixel_dist = SettingSlider(
            self.pixel_frame, "Pixel Distance Tolerance",
            from_=0, to=50, initial=opts.get("pixel_distance_tolerance", 0),
            command=lambda v: self.config.set("shake.pixel_options.pixel_distance_tolerance", int(v))
        )
        self.pixel_dist.pack(fill="x", padx=15, pady=2)

        self.scan_fps = SettingSlider(
            self.pixel_frame, "Scan FPS",
            from_=30, to=300, initial=opts.get("scan_fps", 150),
            command=lambda v: self.config.set("shake.pixel_options.scan_fps", int(v))
        )
        self.scan_fps.pack(fill="x", padx=15, pady=2)

        # Show FPS hint
        ctk.CTkLabel(
            self.pixel_frame,
            text=f"{opts.get('scan_fps', 150)} ({1000/max(opts.get('scan_fps', 150),1):.1f}ms)",
            font=FONTS["tiny"], text_color=COLORS["text_muted"]
        ).pack(anchor="e", padx=15)

        self.dup_timeout = SettingSlider(
            self.pixel_frame, "Duplicate Circle Timeout",
            from_=0, to=5, initial=opts.get("duplicate_circle_timeout", 0), step=0.1,
            command=lambda v: self.config.set("shake.pixel_options.duplicate_circle_timeout", float(v))
        )
        self.dup_timeout.pack(fill="x", padx=15, pady=2)

        self.fail_timeout = SettingSlider(
            self.pixel_frame, "Fail Cast Timeout",
            from_=1, to=10, initial=opts.get("fail_cast_timeout", 3),
            command=lambda v: self.config.set("shake.pixel_options.fail_cast_timeout", int(v))
        )
        self.fail_timeout.pack(fill="x", padx=15, pady=2)

        # Spacer
        ctk.CTkFrame(self, height=20, fg_color="transparent").pack()

        self._on_style_change(self.config.get("shake.style", "Pixel"))

    def _on_style_change(self, style):
        self.config.set("shake.style", style)
        self.pixel_frame.pack_forget()

        if style in ("Pixel", "Navigation", "Circle"):
            self.pixel_frame.pack(fill="x")

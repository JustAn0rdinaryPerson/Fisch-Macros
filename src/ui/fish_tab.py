"""Fish Tab - Fish tracking, rod configuration, fish settings"""

import customtkinter as ctk
from src.ui.theme import COLORS, FONTS
from src.ui.widgets import SectionHeader, SettingDropdown, SettingSlider, SettingEntry, SettingToggle


class ColorRow(ctk.CTkFrame):
    """Row for color configuration with color preview"""
    def __init__(self, parent, label, color, tolerance, default_val, on_change=None, **kwargs):
        super().__init__(parent, fg_color="transparent", height=40, **kwargs)
        self.pack_propagate(False)
        self._on_change = on_change

        ctk.CTkLabel(
            self, text=label, font=FONTS["body"],
            text_color=COLORS["text_primary"], anchor="w", width=80
        ).pack(side="left")

        # Color preview swatch
        self.swatch = ctk.CTkFrame(self, width=24, height=24, corner_radius=4, fg_color=color)
        self.swatch.pack(side="left", padx=5)

        self.color_var = ctk.StringVar(value=color)
        ctk.CTkEntry(
            self, textvariable=self.color_var, width=70, height=26,
            fg_color=COLORS["bg_input"], border_color=COLORS["border"],
            text_color=COLORS["text_primary"], font=FONTS["mono"],
            corner_radius=4
        ).pack(side="left", padx=2)

        self.tol_var = ctk.StringVar(value=str(tolerance))
        ctk.CTkOptionMenu(
            self, values=["None", "S", "M", "L"], variable=self.tol_var,
            width=60, height=26, fg_color=COLORS["bg_input"],
            button_color=COLORS["bg_card"], font=FONTS["small"],
            dropdown_fg_color=COLORS["bg_card"],
            text_color=COLORS["text_primary"],
            command=self._changed
        ).pack(side="left", padx=2)

        ctk.CTkLabel(self, text="Default", font=FONTS["tiny"],
                      text_color=COLORS["text_muted"]).pack(side="left", padx=2)

        self.default_var = ctk.StringVar(value=str(default_val))
        ctk.CTkEntry(
            self, textvariable=self.default_var, width=30, height=26,
            fg_color=COLORS["bg_input"], border_color=COLORS["border"],
            text_color=COLORS["accent_red"], font=FONTS["mono"],
            corner_radius=4, justify="center"
        ).pack(side="left", padx=2)

        # Bind color change to update swatch
        self.color_var.trace_add("write", self._update_swatch)

    def _update_swatch(self, *args):
        try:
            self.swatch.configure(fg_color=self.color_var.get())
        except Exception:
            pass
        self._changed()

    def _changed(self, *args):
        if self._on_change:
            self._on_change(self.color_var.get(), self.tol_var.get(), self.default_var.get())


class FishTab(ctk.CTkScrollableFrame):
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
        # === FISH CONFIGURATION ===
        SectionHeader(self, "FISH CONFIGURATION", "\U0001f41f").pack(fill="x", padx=10)

        self.track_style = SettingDropdown(
            self, "Fish Track Style",
            values=["Line", "Color", "YOLO", "Disabled"],
            initial=self.config.get("fish.track_style", "Line"),
            command=self._on_style_change
        )
        self.track_style.pack(fill="x", padx=15, pady=2)

        # Rod type
        rod_frame = ctk.CTkFrame(self, fg_color="transparent", height=40)
        rod_frame.pack(fill="x", padx=15, pady=2)
        rod_frame.pack_propagate(False)

        ctk.CTkLabel(
            rod_frame, text="Rod Type", font=FONTS["body"],
            text_color=COLORS["text_primary"], anchor="w"
        ).pack(side="left", fill="x", expand=True)

        ctk.CTkButton(
            rod_frame, text="Delete Rod", width=80, height=28,
            font=FONTS["small"],
            fg_color=COLORS["error"], hover_color="#ff4466",
            corner_radius=6
        ).pack(side="right", padx=5)

        self.rod_type = ctk.CTkOptionMenu(
            rod_frame, values=["Default", "Tryhard", "Custom"],
            width=120, height=28,
            fg_color=COLORS["bg_input"], button_color=COLORS["bg_card"],
            font=FONTS["body"], text_color=COLORS["text_primary"],
            dropdown_fg_color=COLORS["bg_card"],
            command=lambda v: self.config.set("fish.rod_type", v)
        )
        self.rod_type.set(self.config.get("fish.rod_type", "Default"))
        self.rod_type.pack(side="right", padx=5)

        ctk.CTkButton(
            self, text="Add Rod", width=80, height=30,
            font=FONTS["small"],
            fg_color=COLORS["bg_card"], hover_color=COLORS["bg_card_hover"],
            border_color=COLORS["border"], border_width=1,
            corner_radius=6
        ).pack(anchor="w", padx=15, pady=5)

        # === LINE OPTIONS (shown for Line style) ===
        self.line_frame = ctk.CTkFrame(self, fg_color="transparent")

        SectionHeader(self.line_frame, "LINE TRACKING SETTINGS", "\u2500").pack(fill="x", padx=10)

        line_opts = self.config.get("fish.line_options", {})

        self.line_fps = SettingSlider(
            self.line_frame, "Scan FPS",
            from_=30, to=300, initial=line_opts.get("scan_fps", 150),
            command=lambda v: self.config.set("fish.line_options.scan_fps", int(v))
        )
        self.line_fps.pack(fill="x", padx=15, pady=2)

        self.fish_lost = SettingSlider(
            self.line_frame, "Fish Lost Timeout",
            from_=1, to=10, initial=line_opts.get("fish_lost_timeout", 3),
            command=lambda v: self.config.set("fish.line_options.fish_lost_timeout", int(v))
        )
        self.fish_lost.pack(fill="x", padx=15, pady=2)

        self.bar_ratio = SettingSlider(
            self.line_frame, "Bar Ratio From Side",
            from_=0, to=1, initial=line_opts.get("bar_ratio_from_side", 0.6), step=0.05,
            command=lambda v: self.config.set("fish.line_options.bar_ratio_from_side", float(v))
        )
        self.bar_ratio.pack(fill="x", padx=15, pady=2)

        self.min_density = SettingSlider(
            self.line_frame, "Min Line Density",
            from_=0, to=100, initial=line_opts.get("min_line_density", 80),
            command=lambda v: self.config.set("fish.line_options.min_line_density", int(v))
        )
        self.min_density.pack(fill="x", padx=15, pady=2)

        # === COLOR OPTIONS (shown for Color style) ===
        self.color_frame = ctk.CTkFrame(self, fg_color="transparent")

        SectionHeader(self.color_frame, "COLOR OPTIONS", "\U0001f3a8").pack(fill="x", padx=10)

        colors = self.config.get("fish.color_options", {})

        color_rows = [
            ("Target Line", "target_line"),
            ("Arrow", "arrow"),
            ("Left Bar", "left_bar"),
            ("Right Bar", "right_bar"),
        ]

        for label, key in color_rows:
            c = colors.get(key, {})
            ColorRow(
                self.color_frame, label,
                color=c.get("color", "#ffffff"),
                tolerance=c.get("tolerance", "None"),
                default_val=c.get("default", 5),
                on_change=lambda col, tol, defv, k=key: self._on_color_change(k, col, tol, defv)
            ).pack(fill="x", padx=15, pady=2)

        # === FISH SETTINGS ===
        SectionHeader(self, "FISH SETTINGS", "\u2699").pack(fill="x", padx=10, pady=(15, 0))

        fish_s = self.config.get("fish.fish_settings", {})

        self.control_mode = SettingDropdown(
            self, "Control Mode",
            values=["Steady", "Click"],
            initial=fish_s.get("control_mode", "Steady"),
            command=lambda v: self.config.set("fish.fish_settings.control_mode", v)
        )
        self.control_mode.pack(fill="x", padx=15, pady=2)

        self.kp = SettingSlider(
            self, "KP", from_=0, to=2, initial=fish_s.get("kp", 0.45), step=0.01,
            command=lambda v: self.config.set("fish.fish_settings.kp", round(float(v), 2))
        )
        self.kp.pack(fill="x", padx=15, pady=2)

        self.kd = SettingSlider(
            self, "KD", from_=0, to=1, initial=fish_s.get("kd", 0.05), step=0.01,
            command=lambda v: self.config.set("fish.fish_settings.kd", round(float(v), 2))
        )
        self.kd.pack(fill="x", padx=15, pady=2)

        self.bag_spam = SettingToggle(
            self, "Bag Spam",
            initial=fish_s.get("bag_spam", False),
            command=lambda: self.config.set("fish.fish_settings.bag_spam", self.bag_spam.value)
        )
        self.bag_spam.pack(fill="x", padx=15, pady=2)

        # Spacer
        ctk.CTkFrame(self, height=20, fg_color="transparent").pack()

        self._on_style_change(self.config.get("fish.track_style", "Line"))

    def _on_style_change(self, style):
        self.config.set("fish.track_style", style)
        self.line_frame.pack_forget()
        self.color_frame.pack_forget()

        if style == "Line":
            self.line_frame.pack(fill="x", before=self.winfo_children()[-3])
        elif style == "Color":
            self.color_frame.pack(fill="x", before=self.winfo_children()[-3])

    def _on_color_change(self, key, color, tolerance, default):
        self.config.set(f"fish.color_options.{key}.color", color)
        self.config.set(f"fish.color_options.{key}.tolerance", tolerance)
        try:
            self.config.set(f"fish.color_options.{key}.default", int(default))
        except ValueError:
            pass

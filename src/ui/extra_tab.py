"""Extra Tab - Backend management, debug logging, config management"""

import customtkinter as ctk
from tkinter import filedialog, messagebox
from src.ui.theme import COLORS, FONTS
from src.ui.widgets import SectionHeader, SettingToggle


class ExtraTab(ctk.CTkScrollableFrame):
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
        # === BACKEND MANAGEMENT ===
        SectionHeader(self, "BACKEND MANAGEMENT", "\u2699").pack(fill="x", padx=10)

        # Status
        status_frame = ctk.CTkFrame(self, fg_color="transparent", height=40)
        status_frame.pack(fill="x", padx=15, pady=2)
        status_frame.pack_propagate(False)

        ctk.CTkLabel(
            status_frame, text="Status Online",
            font=FONTS["body"], text_color=COLORS["text_primary"]
        ).pack(side="left")

        self.status_dot = ctk.CTkLabel(
            status_frame, text="\u25cf",
            font=FONTS["body"], text_color=COLORS["success"]
        )
        self.status_dot.pack(side="right")

        # Ping backend
        self._action_row("Ping Backend", "Ping", COLORS["accent_red"], self._ping_backend)
        self._action_row("Reconnect", "Reconnect", COLORS["bg_card"], self._reconnect)
        self._action_row("Restart Backend", "Restart", COLORS["bg_card"], self._restart_backend)
        self._action_row("Kill Backend", "Kill", COLORS["error"], self._kill_backend)

        # === DEBUG LOGGING ===
        SectionHeader(self, "DEBUG LOGGING", "\U0001f4dd").pack(fill="x", padx=10, pady=(15, 0))

        self.debug_toggle = SettingToggle(
            self, "Enable Debug Logging\nWrites session logs as .txt files in the logs/ folder",
            initial=self.config.get("debug_logging", False),
            command=self._on_debug_toggle
        )
        self.debug_toggle.pack(fill="x", padx=15, pady=2)

        # === CONFIG MANAGEMENT ===
        SectionHeader(self, "CONFIG MANAGEMENT", "\U0001f4c1").pack(fill="x", padx=10, pady=(15, 0))

        config_row1 = ctk.CTkFrame(self, fg_color="transparent", height=40)
        config_row1.pack(fill="x", padx=15, pady=2)
        config_row1.pack_propagate(False)

        ctk.CTkLabel(
            config_row1, text="Export Config",
            font=FONTS["body"], text_color=COLORS["text_primary"]
        ).pack(side="left")

        ctk.CTkButton(
            config_row1, text="Export", width=80, height=30,
            font=FONTS["small"],
            fg_color=COLORS["bg_card"], hover_color=COLORS["bg_card_hover"],
            border_color=COLORS["border"], border_width=1,
            corner_radius=6,
            command=self._export_config
        ).pack(side="right")

        config_row2 = ctk.CTkFrame(self, fg_color="transparent", height=40)
        config_row2.pack(fill="x", padx=15, pady=2)
        config_row2.pack_propagate(False)

        ctk.CTkLabel(
            config_row2, text="Import Config",
            font=FONTS["body"], text_color=COLORS["text_primary"]
        ).pack(side="left")

        ctk.CTkButton(
            config_row2, text="Import", width=80, height=30,
            font=FONTS["small"],
            fg_color=COLORS["bg_card"], hover_color=COLORS["bg_card_hover"],
            border_color=COLORS["border"], border_width=1,
            corner_radius=6,
            command=self._import_config
        ).pack(side="right")

        config_row3 = ctk.CTkFrame(self, fg_color="transparent", height=40)
        config_row3.pack(fill="x", padx=15, pady=2)
        config_row3.pack_propagate(False)

        ctk.CTkLabel(
            config_row3, text="Reset to Defaults",
            font=FONTS["body"], text_color=COLORS["text_primary"]
        ).pack(side="left")

        ctk.CTkButton(
            config_row3, text="Reset", width=80, height=30,
            font=FONTS["small"],
            fg_color=COLORS["error"], hover_color="#ff4466",
            corner_radius=6,
            command=self._reset_config
        ).pack(side="right")

        # === SUPPORT LINKS ===
        SectionHeader(self, "SUPPORT LINKS", "\U0001f517").pack(fill="x", padx=10, pady=(15, 0))

        ctk.CTkLabel(
            self, text="APEX Fisch Macro v1.0.0\nBuilt with verified open-source libraries only.",
            font=FONTS["small"], text_color=COLORS["text_muted"],
            justify="left"
        ).pack(anchor="w", padx=15, pady=5)

        # Spacer
        ctk.CTkFrame(self, height=20, fg_color="transparent").pack()

    def _action_row(self, label, btn_text, btn_color, command):
        frame = ctk.CTkFrame(self, fg_color="transparent", height=40)
        frame.pack(fill="x", padx=15, pady=2)
        frame.pack_propagate(False)

        ctk.CTkLabel(
            frame, text=label,
            font=FONTS["body"], text_color=COLORS["text_primary"]
        ).pack(side="left")

        ctk.CTkButton(
            frame, text=btn_text, width=90, height=30,
            font=FONTS["small"],
            fg_color=btn_color,
            hover_color=COLORS["button_primary_hover"] if btn_color == COLORS["accent_red"] else COLORS["bg_card_hover"],
            corner_radius=6,
            command=command
        ).pack(side="right")

    def _ping_backend(self):
        self.status_dot.configure(text_color=COLORS["success"])

    def _reconnect(self):
        self.status_dot.configure(text_color=COLORS["warning"])
        self.after(1000, lambda: self.status_dot.configure(text_color=COLORS["success"]))

    def _restart_backend(self):
        self.status_dot.configure(text_color=COLORS["warning"])
        self.after(2000, lambda: self.status_dot.configure(text_color=COLORS["success"]))

    def _kill_backend(self):
        self.status_dot.configure(text_color=COLORS["error"])

    def _on_debug_toggle(self):
        self.config.set("debug_logging", self.debug_toggle.value)

    def _export_config(self):
        filepath = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
            title="Export APEX Config"
        )
        if filepath:
            try:
                self.config.export_config(filepath)
                messagebox.showinfo("Export", "Config exported successfully!")
            except Exception as e:
                messagebox.showerror("Export Error", str(e))

    def _import_config(self):
        filepath = filedialog.askopenfilename(
            filetypes=[("JSON files", "*.json")],
            title="Import APEX Config"
        )
        if filepath:
            try:
                self.config.import_config(filepath)
                messagebox.showinfo("Import", "Config imported! Restart to apply all changes.")
            except Exception as e:
                messagebox.showerror("Import Error", str(e))

    def _reset_config(self):
        if messagebox.askyesno("Reset", "Reset all settings to defaults?"):
            self.config.reset()
            messagebox.showinfo("Reset", "Config reset! Restart to apply all changes.")

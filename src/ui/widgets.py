"""Reusable APEX-styled widgets"""

import customtkinter as ctk
from src.ui.theme import COLORS, FONTS


class SectionHeader(ctk.CTkFrame):
    """Section header with icon and title"""
    def __init__(self, parent, title: str, icon: str = "\u2699", **kwargs):
        super().__init__(parent, fg_color="transparent", **kwargs)
        ctk.CTkLabel(
            self, text=f"{icon}  {title}",
            font=FONTS["subheading"],
            text_color=COLORS["text_secondary"]
        ).pack(anchor="w", pady=(10, 5))
        # Separator line
        ctk.CTkFrame(
            self, height=1, fg_color=COLORS["border"]
        ).pack(fill="x", pady=(0, 10))


class SettingRow(ctk.CTkFrame):
    """A single setting row with label and value widget"""
    def __init__(self, parent, label: str, **kwargs):
        super().__init__(parent, fg_color="transparent", height=40, **kwargs)
        self.pack_propagate(False)

        self.label = ctk.CTkLabel(
            self, text=label,
            font=FONTS["body"],
            text_color=COLORS["text_primary"],
            anchor="w"
        )
        self.label.pack(side="left", fill="x", expand=True)


class SettingToggle(SettingRow):
    """Setting row with a toggle switch"""
    def __init__(self, parent, label: str, initial: bool = False, command=None, **kwargs):
        super().__init__(parent, label, **kwargs)
        self.var = ctk.BooleanVar(value=initial)
        self.switch = ctk.CTkSwitch(
            self, text="", variable=self.var,
            onvalue=True, offvalue=False,
            fg_color=COLORS["toggle_off"],
            progress_color=COLORS["accent_red"],
            button_color=COLORS["text_primary"],
            button_hover_color=COLORS["text_primary"],
            width=44, height=22,
            command=command
        )
        self.switch.pack(side="right")

    @property
    def value(self):
        return self.var.get()

    @value.setter
    def value(self, val):
        self.var.set(val)


class SettingSlider(SettingRow):
    """Setting row with a slider and value display"""
    def __init__(self, parent, label: str, from_: float = 0, to: float = 100,
                 initial: float = 50, step: float = 1, command=None, **kwargs):
        super().__init__(parent, label, **kwargs)
        self.configure(height=40)

        self.value_label = ctk.CTkLabel(
            self, text=str(initial), width=50,
            font=FONTS["body"],
            text_color=COLORS["accent_red"],
            anchor="e"
        )
        self.value_label.pack(side="right", padx=(5, 0))

        self.slider = ctk.CTkSlider(
            self, from_=from_, to=to, width=120,
            fg_color=COLORS["bg_input"],
            progress_color=COLORS["accent_red"],
            button_color=COLORS["text_primary"],
            button_hover_color=COLORS["accent_red"],
            number_of_steps=int((to - from_) / step) if step else None,
            command=self._on_change
        )
        self.slider.set(initial)
        self.slider.pack(side="right", padx=5)
        self._external_command = command
        self._step = step

    def _on_change(self, val):
        if self._step >= 1:
            display = str(int(val))
        else:
            display = f"{val:.2f}"
        self.value_label.configure(text=display)
        if self._external_command:
            self._external_command(val)

    @property
    def value(self):
        return self.slider.get()

    @value.setter
    def value(self, val):
        self.slider.set(val)
        self._on_change(val)


class SettingDropdown(SettingRow):
    """Setting row with a dropdown menu"""
    def __init__(self, parent, label: str, values: list, initial: str = "",
                 command=None, **kwargs):
        super().__init__(parent, label, **kwargs)

        self.var = ctk.StringVar(value=initial or values[0])
        self.dropdown = ctk.CTkOptionMenu(
            self, values=values, variable=self.var,
            width=140, height=30,
            fg_color=COLORS["bg_input"],
            button_color=COLORS["bg_card"],
            button_hover_color=COLORS["bg_card_hover"],
            dropdown_fg_color=COLORS["bg_card"],
            dropdown_hover_color=COLORS["bg_card_hover"],
            dropdown_text_color=COLORS["text_primary"],
            text_color=COLORS["text_primary"],
            font=FONTS["body"],
            dropdown_font=FONTS["body"],
            corner_radius=6,
            command=command
        )
        self.dropdown.pack(side="right")

    @property
    def value(self):
        return self.var.get()

    @value.setter
    def value(self, val):
        self.var.set(val)


class SettingEntry(SettingRow):
    """Setting row with a text entry"""
    def __init__(self, parent, label: str, initial: str = "", width: int = 80,
                 command=None, **kwargs):
        super().__init__(parent, label, **kwargs)

        self.var = ctk.StringVar(value=initial)
        self.entry = ctk.CTkEntry(
            self, textvariable=self.var,
            width=width, height=30,
            fg_color=COLORS["bg_input"],
            border_color=COLORS["border"],
            text_color=COLORS["text_primary"],
            font=FONTS["body"],
            corner_radius=6
        )
        self.entry.pack(side="right")
        if command:
            self.var.trace_add("write", lambda *_: command(self.var.get()))

    @property
    def value(self):
        return self.var.get()

    @value.setter
    def value(self, val):
        self.var.set(val)


class HotkeyButton(ctk.CTkFrame):
    """Hotkey binding button that can be rebound"""
    def __init__(self, parent, label: str, key: str, on_rebind=None, **kwargs):
        super().__init__(parent, fg_color="transparent", height=40, **kwargs)
        self.pack_propagate(False)
        self._on_rebind = on_rebind
        self._listening = False

        ctk.CTkLabel(
            self, text=label,
            font=FONTS["body"],
            text_color=COLORS["text_primary"],
            anchor="w"
        ).pack(side="left", fill="x", expand=True)

        self.rebind_btn = ctk.CTkButton(
            self, text="Rebind", width=60, height=28,
            font=FONTS["small"],
            fg_color=COLORS["accent_red"],
            hover_color=COLORS["button_primary_hover"],
            corner_radius=6,
            command=self._start_rebind
        )
        self.rebind_btn.pack(side="right", padx=(5, 0))

        self.key_label = ctk.CTkLabel(
            self, text=key, width=50,
            font=FONTS["mono"],
            text_color=COLORS["accent_red"],
            fg_color=COLORS["bg_input"],
            corner_radius=4
        )
        self.key_label.pack(side="right", padx=5)

    def _start_rebind(self):
        if self._listening:
            return
        self._listening = True
        self.key_label.configure(text="...", text_color=COLORS["warning"])
        self.rebind_btn.configure(text="Press key", state="disabled")
        self.winfo_toplevel().bind("<Key>", self._on_key_press)

    def _on_key_press(self, event):
        if not self._listening:
            return
        self._listening = False
        key_name = event.keysym.upper()

        self.key_label.configure(text=key_name, text_color=COLORS["accent_red"])
        self.rebind_btn.configure(text="Rebind", state="normal")
        self.winfo_toplevel().unbind("<Key>")

        if self._on_rebind:
            self._on_rebind(key_name)

    @property
    def current_key(self):
        return self.key_label.cget("text")


class SequenceStep(ctk.CTkFrame):
    """A step in an action sequence"""
    def __init__(self, parent, icon: str, label: str, value: str = "",
                 value_width: int = 60, on_change=None, **kwargs):
        super().__init__(parent, fg_color=COLORS["bg_input"], corner_radius=8,
                         height=38, **kwargs)
        self.pack_propagate(False)

        ctk.CTkLabel(
            self, text=icon, width=30,
            font=FONTS["body"], text_color=COLORS["text_secondary"]
        ).pack(side="left", padx=(10, 5))

        ctk.CTkLabel(
            self, text=label,
            font=FONTS["body"], text_color=COLORS["text_primary"]
        ).pack(side="left", fill="x", expand=True)

        if value != "":
            self.var = ctk.StringVar(value=str(value))
            self.entry = ctk.CTkEntry(
                self, textvariable=self.var,
                width=value_width, height=26,
                fg_color=COLORS["bg_dark"],
                border_color=COLORS["border"],
                text_color=COLORS["accent_red"],
                font=FONTS["mono"],
                corner_radius=4,
                justify="center"
            )
            self.entry.pack(side="right", padx=10)
            if on_change:
                self.var.trace_add("write", lambda *_: on_change(self.var.get()))


class StatusBadge(ctk.CTkLabel):
    """Status indicator badge"""
    def __init__(self, parent, **kwargs):
        super().__init__(
            parent, text="  Idle  ",
            font=FONTS["small"],
            text_color=COLORS["text_secondary"],
            fg_color=COLORS["bg_card"],
            corner_radius=10,
            **kwargs
        )

    def set_status(self, text: str, color: str = None):
        self.configure(
            text=f"  {text}  ",
            text_color=color or COLORS["text_secondary"]
        )

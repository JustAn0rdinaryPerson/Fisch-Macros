"""APEX Fisch Macro - Main Application Window"""

import os
import sys
import logging
import customtkinter as ctk
from PIL import Image

from src import __version__, __app_name__
from src.ui.theme import COLORS, FONTS
from src.ui.splash import SplashScreen
from src.ui.main_tab import MainTab
from src.ui.cast_tab import CastTab
from src.ui.shake_tab import ShakeTab
from src.ui.fish_tab import FishTab
from src.ui.totem_tab import TotemTab
from src.ui.discord_tab import DiscordTab
from src.ui.extra_tab import ExtraTab
from src.ui.widgets import StatusBadge
from src.utils.config import ConfigManager
from src.utils.webhook import DiscordWebhook
from src.core.capture import ScreenCapture
from src.core.fishing import FishingEngine, FishingState
from src.core.hotkeys import HotkeyManager
from src.core.totem import TotemManager

logger = logging.getLogger("apex")


class APEXApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        # Initialize systems
        self.config = ConfigManager()
        self.capture = ScreenCapture()
        self.capture.set_mode(self.config.get("capture_mode", "MSS"))
        self.webhook = DiscordWebhook(self.config)
        self.hotkeys = HotkeyManager()
        self.totem_mgr = TotemManager(self.config)
        self.fishing = FishingEngine(self.config, self.capture, self.webhook)
        self.fishing.on_state_change(self._on_fishing_state)

        # Configure logging
        if self.config.get("debug_logging"):
            logging.basicConfig(
                level=logging.DEBUG,
                format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
                handlers=[
                    logging.FileHandler("logs/apex_session.txt"),
                    logging.StreamHandler()
                ]
            )

        # Window setup
        self.title(f"{__app_name__} - The Ultimate Fishing Macro")
        self.geometry("520x680")
        self.minsize(480, 500)
        self.configure(fg_color=COLORS["bg_dark"])

        # Set appearance
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        # Try to load icon
        self._load_icon()

        # Hide main window, show splash first
        self.withdraw()
        self._show_splash()

    def _load_icon(self):
        icon_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "APEX macro Icon.png")
        if os.path.exists(icon_path):
            try:
                img = Image.open(icon_path)
                self._icon_image = ctk.CTkImage(light_image=img, dark_image=img, size=(32, 32))
            except Exception:
                self._icon_image = None
        else:
            self._icon_image = None

    def _show_splash(self):
        self.splash = SplashScreen(self, on_complete=self._on_splash_complete)

    def _on_splash_complete(self):
        self.deiconify()
        self._build_ui()
        self._setup_hotkeys()

        # Apply GUI settings
        if self.config.get("gui_settings.always_on_top"):
            self.attributes("-topmost", True)

    def _build_ui(self):
        # === HEADER BAR ===
        header = ctk.CTkFrame(self, fg_color=COLORS["bg_main"], corner_radius=0, height=50)
        header.pack(fill="x")
        header.pack_propagate(False)

        # Logo/title
        title_frame = ctk.CTkFrame(header, fg_color="transparent")
        title_frame.pack(side="left", padx=15)

        if self._icon_image:
            ctk.CTkLabel(title_frame, text="", image=self._icon_image).pack(side="left", padx=(0, 8))

        ctk.CTkLabel(
            title_frame, text="APEX",
            font=("Segoe UI", 18, "bold"),
            text_color=COLORS["accent_red"]
        ).pack(side="left")

        ctk.CTkLabel(
            title_frame, text="  The Ultimate Fishing Macro",
            font=FONTS["small"],
            text_color=COLORS["text_secondary"]
        ).pack(side="left")

        # Version badge
        ctk.CTkLabel(
            header, text=f"V{__version__}",
            font=FONTS["small"],
            text_color=COLORS["text_muted"],
            fg_color=COLORS["bg_card"],
            corner_radius=6,
            width=50
        ).pack(side="right", padx=(5, 10))

        # Status badge
        self.status_badge = StatusBadge(header)
        self.status_badge.pack(side="right", padx=5)

        # === TAB NAVIGATION ===
        tab_bar = ctk.CTkFrame(self, fg_color=COLORS["bg_main"], corner_radius=0, height=35)
        tab_bar.pack(fill="x")
        tab_bar.pack_propagate(False)

        self.tab_buttons = {}
        self.tab_frames = {}
        tab_names = ["Main", "Cast", "Shake", "Fish", "Totem", "Discord", "Extra"]

        for name in tab_names:
            btn = ctk.CTkButton(
                tab_bar, text=name, width=65, height=28,
                font=FONTS["small"],
                fg_color="transparent",
                hover_color=COLORS["bg_card_hover"],
                text_color=COLORS["tab_text_inactive"],
                corner_radius=6,
                command=lambda n=name: self._switch_tab(n)
            )
            btn.pack(side="left", padx=2, pady=3)
            self.tab_buttons[name] = btn

        # === TAB CONTENT AREA ===
        self.content_frame = ctk.CTkFrame(self, fg_color=COLORS["bg_dark"], corner_radius=0)
        self.content_frame.pack(fill="both", expand=True)

        # Create all tab frames
        self.tab_frames["Main"] = MainTab(self.content_frame, self.config, capture=self.capture)
        self.tab_frames["Cast"] = CastTab(self.content_frame, self.config)
        self.tab_frames["Shake"] = ShakeTab(self.content_frame, self.config)
        self.tab_frames["Fish"] = FishTab(self.content_frame, self.config)
        self.tab_frames["Totem"] = TotemTab(self.content_frame, self.config)
        self.tab_frames["Discord"] = DiscordTab(self.content_frame, self.config, self.webhook)
        self.tab_frames["Extra"] = ExtraTab(self.content_frame, self.config)

        # Show default tab
        self._switch_tab("Main")

    def _switch_tab(self, tab_name):
        # Hide all tabs
        for frame in self.tab_frames.values():
            frame.pack_forget()

        # Reset all tab button styles
        for name, btn in self.tab_buttons.items():
            if name == tab_name:
                btn.configure(
                    fg_color=COLORS["accent_red"],
                    text_color=COLORS["tab_text_active"]
                )
            else:
                btn.configure(
                    fg_color="transparent",
                    text_color=COLORS["tab_text_inactive"]
                )

        # Show selected tab
        self.tab_frames[tab_name].pack(fill="both", expand=True)

    def _setup_hotkeys(self):
        hotkeys = self.config.get("hotkeys", {})

        self.hotkeys.bind(
            hotkeys.get("start_stop", "F3"),
            self._toggle_fishing
        )
        self.hotkeys.bind(
            hotkeys.get("exit", "F4"),
            self._exit_app
        )

        self.hotkeys.start()

    def _toggle_fishing(self):
        if self.fishing.running:
            self.fishing.stop()
            self.totem_mgr.reset()
        else:
            self.capture.start()
            self.fishing.start()

    def _on_fishing_state(self, state: FishingState):
        color_map = {
            FishingState.IDLE: COLORS["text_secondary"],
            FishingState.CASTING: COLORS["info"],
            FishingState.WAITING: COLORS["warning"],
            FishingState.SHAKING: COLORS["accent_orange"],
            FishingState.REELING: COLORS["accent_red"],
            FishingState.CAUGHT: COLORS["success"],
            FishingState.FAILED: COLORS["error"],
        }
        try:
            self.after(0, lambda: self.status_badge.set_status(
                state.value, color_map.get(state, COLORS["text_secondary"])
            ))
        except Exception:
            pass

    def _exit_app(self):
        self.fishing.stop()
        self.hotkeys.stop()
        self.capture.stop()
        self.config.save()
        self.after(0, self.destroy)

    def run(self):
        self.protocol("WM_DELETE_WINDOW", self._exit_app)
        self.mainloop()

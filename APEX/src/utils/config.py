"""Configuration management - save/load/export/import settings"""

import json
import os
import copy
from pathlib import Path


CONFIG_DIR = Path.home() / ".apex_fisch"
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULT_CONFIG = {
    "version": "1.0.0",

    # Main tab
    "capture_mode": "MSS",
    "hotkeys": {
        "start_stop": "F3",
        "change_area": "F1",
        "exit": "F4",
        "fishing_rod": "1",
        "equipment_bag": "2",
        "mystic_mirror": "7",
        "special_totem": "3",
        "sundial": "4",
        "potion": "5",
    },
    "gui_settings": {
        "always_on_top": True,
        "auto_minimize": True,
        "auto_focus": True,
        "auto_maximize": True,
        "perfect_cast_overlay": False,
        "fishing_overlay": True,
        "status_overlay": True,
    },
    "auto_select_rod": True,
    "auto_select_rod_sequence": {
        "rod_delay": 1.25,
        "bag_delay": 0.5,
    },

    # Cast tab
    "cast": {
        "style": "Normal",
        "normal_sequence": {
            "initial_delay": 1.25,
            "hold_delay": 0.5,
            "release_delay": 1,
        },
        "perfect_cast": {
            "release_style": "Idiotproof",
            "green_color_tolerance": 15,
            "white_color_tolerance": 15,
            "fail_scan_timeout": 3,
            "scan_fps": 150,
            "release_timing": 0,
        },
        "perfect_sequence": {
            "delay_1": 0,
            "zoom_out": 13,
            "delay_2": 0,
            "zoom_in": 6,
            "delay_3": 8,
            "look_down": 2000,
            "delay_4": 0.2,
            "look_up": 900,
            "delay_5": 0.2,
            "hold_delay": 0,
            "perfect_release": True,
            "delay_6": 0,
            "zoom_in_2": 5,
            "delay_7": 0,
            "look_up_2": 2000,
            "delay_8": 0.2,
        },
    },

    # Shake tab
    "shake": {
        "style": "Pixel",
        "pixel_options": {
            "click_count": 1,
            "color_tolerance": 0,
            "pixel_distance_tolerance": 0,
            "scan_fps": 150,
            "duplicate_circle_timeout": 0,
            "fail_cast_timeout": 3,
        },
    },

    # Fish tab
    "fish": {
        "track_style": "Line",
        "rod_type": "Default",
        "rods": [],
        "line_options": {
            "scan_fps": 150,
            "fish_lost_timeout": 3,
            "bar_ratio_from_side": 0.6,
            "min_line_density": 80,
        },
        "color_options": {
            "target_line": {"color": "#63d65b", "tolerance": "None", "default": 5},
            "arrow": {"color": "#840f47", "tolerance": "None", "default": 2},
            "left_bar": {"color": "#c50000", "tolerance": "None", "default": 2},
            "right_bar": {"color": "#434758", "tolerance": "None", "default": 1},
        },
        "fish_settings": {
            "control_mode": "Steady",
            "kp": 0.45,
            "kd": 0.05,
            "bag_spam": False,
        },
    },

    # Totem tab
    "totem": {
        "auto_totem": "Disabled",
        "trigger_mode": "Cycles",
        "check_every_cycles": 30,
        "auto_potions": "Disabled",
    },

    # Discord tab
    "discord": {
        "enabled": False,
        "webhook_url": "",
        "message_style": "Screenshot",
        "loops_per_screenshot": 10,
    },

    # Extra tab
    "debug_logging": False,
}


class ConfigManager:
    def __init__(self):
        self._config = copy.deepcopy(DEFAULT_CONFIG)
        self._ensure_config_dir()
        self.load()

    def _ensure_config_dir(self):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    def load(self):
        if CONFIG_FILE.exists():
            try:
                with open(CONFIG_FILE, "r") as f:
                    saved = json.load(f)
                self._deep_merge(self._config, saved)
            except (json.JSONDecodeError, IOError):
                pass

    def save(self):
        try:
            with open(CONFIG_FILE, "w") as f:
                json.dump(self._config, f, indent=2)
        except IOError as e:
            print(f"Failed to save config: {e}")

    def get(self, key_path: str, default=None):
        keys = key_path.split(".")
        val = self._config
        for k in keys:
            if isinstance(val, dict) and k in val:
                val = val[k]
            else:
                return default
        return val

    def set(self, key_path: str, value):
        keys = key_path.split(".")
        d = self._config
        for k in keys[:-1]:
            if k not in d or not isinstance(d[k], dict):
                d[k] = {}
            d = d[k]
        d[keys[-1]] = value
        self.save()

    def export_config(self, filepath: str):
        with open(filepath, "w") as f:
            json.dump(self._config, f, indent=2)

    def import_config(self, filepath: str):
        with open(filepath, "r") as f:
            imported = json.load(f)
        self._config = copy.deepcopy(DEFAULT_CONFIG)
        self._deep_merge(self._config, imported)
        self.save()

    def reset(self):
        self._config = copy.deepcopy(DEFAULT_CONFIG)
        self.save()

    def _deep_merge(self, base: dict, override: dict):
        for k, v in override.items():
            if k in base and isinstance(base[k], dict) and isinstance(v, dict):
                self._deep_merge(base[k], v)
            else:
                base[k] = v

    @property
    def data(self):
        return self._config

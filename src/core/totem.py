"""Auto totem and potion activation"""

import time
import threading
import logging

from pynput.keyboard import Controller as KeyboardController

logger = logging.getLogger("apex.totem")


class TotemManager:
    def __init__(self, config):
        self.config = config
        self.kb = KeyboardController()
        self._cycle_count = 0
        self.running = False

    def on_cycle_complete(self):
        self._cycle_count += 1
        totem_type = self.config.get("totem.auto_totem", "Disabled")
        if totem_type == "Disabled":
            return

        trigger = self.config.get("totem.trigger_mode", "Cycles")
        check_every = self.config.get("totem.check_every_cycles", 30)

        if trigger == "Cycles" and self._cycle_count % check_every == 0:
            self._activate_totem(totem_type)

    def _activate_totem(self, totem_type: str):
        logger.info(f"Activating {totem_type} totem sequence")
        sequences = {
            "Aurora": self._aurora_sequence,
            "Night": self._night_sequence,
            "Glow": self._glow_sequence,
            "Rainbow": self._rainbow_sequence,
            "Shiny": self._shiny_sequence,
            "Sparkling": self._sparkling_sequence,
            "Mutation": self._mutation_sequence,
        }
        seq_func = sequences.get(totem_type)
        if seq_func:
            threading.Thread(target=seq_func, daemon=True).start()

    def _press_key(self, key_config_path: str, delay_after: float = 0.1):
        key = self.config.get(f"hotkeys.{key_config_path}", "")
        if key:
            self.kb.press(key)
            self.kb.release(key)
            time.sleep(delay_after)

    def _aurora_sequence(self):
        self._press_key("equipment_bag", 0.1)
        time.sleep(0.1)
        self._press_key("equipment_bag", 0.1)
        self._press_key("sundial", 0.075)
        time.sleep(0.075)
        self._press_key("equipment_bag", 0.1)
        self._press_key("special_totem", 0.075)
        time.sleep(0.075)
        self._press_key("equipment_bag", 0.1)

    def _night_sequence(self):
        self._press_key("equipment_bag", 0.1)
        self._press_key("special_totem", 0.1)
        self._press_key("equipment_bag", 0.1)

    def _glow_sequence(self):
        self._night_sequence()

    def _rainbow_sequence(self):
        self._night_sequence()

    def _shiny_sequence(self):
        self._night_sequence()

    def _sparkling_sequence(self):
        self._night_sequence()

    def _mutation_sequence(self):
        self._night_sequence()

    def activate_potion(self):
        potion_type = self.config.get("totem.auto_potions", "Disabled")
        if potion_type == "Disabled":
            return
        self._press_key("equipment_bag", 0.1)
        self._press_key("potion", 0.1)
        self._press_key("equipment_bag", 0.1)

    def reset(self):
        self._cycle_count = 0

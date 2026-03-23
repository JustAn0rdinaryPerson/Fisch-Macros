"""Hotkey management using pynput"""

import threading
from pynput import keyboard


# Map common key names to pynput keys
SPECIAL_KEYS = {
    "F1": keyboard.Key.f1,
    "F2": keyboard.Key.f2,
    "F3": keyboard.Key.f3,
    "F4": keyboard.Key.f4,
    "F5": keyboard.Key.f5,
    "F6": keyboard.Key.f6,
    "F7": keyboard.Key.f7,
    "F8": keyboard.Key.f8,
    "F9": keyboard.Key.f9,
    "F10": keyboard.Key.f10,
    "F11": keyboard.Key.f11,
    "F12": keyboard.Key.f12,
    "Esc": keyboard.Key.esc,
    "Space": keyboard.Key.space,
    "Tab": keyboard.Key.tab,
    "Enter": keyboard.Key.enter,
}


class HotkeyManager:
    def __init__(self):
        self._bindings = {}
        self._listener = None
        self._running = False

    def bind(self, key_name: str, callback):
        self._bindings[key_name.upper()] = callback

    def unbind(self, key_name: str):
        self._bindings.pop(key_name.upper(), None)

    def clear_all(self):
        self._bindings.clear()

    def start(self):
        if self._running:
            return
        self._running = True
        self._listener = keyboard.Listener(on_press=self._on_press)
        self._listener.daemon = True
        self._listener.start()

    def stop(self):
        self._running = False
        if self._listener:
            self._listener.stop()
            self._listener = None

    def _on_press(self, key):
        if not self._running:
            return
        key_name = self._key_to_name(key)
        if key_name and key_name in self._bindings:
            cb = self._bindings[key_name]
            threading.Thread(target=cb, daemon=True).start()

    def _key_to_name(self, key):
        try:
            if hasattr(key, "char") and key.char:
                return key.char.upper()
            for name, k in SPECIAL_KEYS.items():
                if key == k:
                    return name.upper()
        except AttributeError:
            pass
        return None

    def rebind_key(self, old_key: str, new_key: str, callback):
        self.unbind(old_key)
        self.bind(new_key, callback)

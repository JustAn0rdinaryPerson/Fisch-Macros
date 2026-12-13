"""Global hotkeys that work while Roblox has focus.

Uses the Windows RegisterHotKey API through ctypes, so no extra package and
no keyboard hook is needed. On other systems the hotkeys only work while
the app window is focused (handled by Qt shortcuts in the main window).
"""
from __future__ import annotations

import logging
import sys
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, Qt

log = logging.getLogger("fisch_macro")

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x4000
WM_HOTKEY = 0x0312

NAMED_VK = {
    "SPACE": 0x20, "PGUP": 0x21, "PGDOWN": 0x22, "END": 0x23, "HOME": 0x24,
    "INS": 0x2D, "DEL": 0x2E, "PAUSE": 0x13, "ESC": 0x1B,
}
NAMED_VK.update({f"F{n}": 0x6F + n for n in range(1, 25)})
NAMED_VK.update({chr(c): c for c in range(ord("A"), ord("Z") + 1)})
NAMED_VK.update({str(d): ord(str(d)) for d in range(10)})
NAMED_VK.update({"INSERT": 0x2D, "DELETE": 0x2E, "ESCAPE": 0x1B, "PAGEUP": 0x21, "PAGEDOWN": 0x22})


def parse(text: str) -> tuple[int, int]:
    """'Ctrl+Shift+F6' -> (modifiers, virtual key). Raises ValueError for unknown keys."""
    mods = 0
    parts = [p.strip().upper() for p in text.split("+") if p.strip()]
    if not parts:
        raise ValueError("empty hotkey")
    for p in parts[:-1]:
        if p in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif p == "ALT":
            mods |= MOD_ALT
        elif p == "SHIFT":
            mods |= MOD_SHIFT
        else:
            raise ValueError(f"unknown modifier {p}")
    key = parts[-1]
    if key not in NAMED_VK:
        raise ValueError(f"unsupported key {key}")
    return mods, NAMED_VK[key]


def from_qt(key: int, modifiers) -> str | None:
    """Turns a Qt key press into the text form used in settings, or None if unsupported."""
    names = {Qt.Key_Space: "Space", Qt.Key_PageUp: "PgUp", Qt.Key_PageDown: "PgDown", Qt.Key_End: "End",
             Qt.Key_Home: "Home", Qt.Key_Insert: "Ins", Qt.Key_Delete: "Del", Qt.Key_Pause: "Pause"}
    if Qt.Key_F1 <= key <= Qt.Key_F24:
        name = f"F{key - Qt.Key_F1 + 1}"
    elif Qt.Key_A <= key <= Qt.Key_Z or Qt.Key_0 <= key <= Qt.Key_9:
        name = chr(key)
    elif key in names:
        name = names[key]
    else:
        return None
    prefix = ""
    if modifiers & Qt.ControlModifier:
        prefix += "Ctrl+"
    if modifiers & Qt.AltModifier:
        prefix += "Alt+"
    if modifiers & Qt.ShiftModifier:
        prefix += "Shift+"
    if not prefix and len(name) == 1:
        return None  # a bare letter or digit would fire while typing in chat
    return prefix + name


class _Filter(QAbstractNativeEventFilter):
    def __init__(self, on_hotkey: Callable[[int], None]):
        super().__init__()
        self.on_hotkey = on_hotkey

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) == b"windows_generic_MSG":
            import ctypes.wintypes
            msg = ctypes.wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY:
                self.on_hotkey(int(msg.wParam))
                return True, 0
        return False, 0


class GlobalHotkeys:
    def __init__(self):
        self.available = sys.platform == "win32"
        self._actions: dict[int, Callable[[], None]] = {}
        self._filter: _Filter | None = None
        if self.available:
            self._filter = _Filter(self._dispatch)
            QCoreApplication.instance().installNativeEventFilter(self._filter)

    def _dispatch(self, hotkey_id: int) -> None:
        action = self._actions.get(hotkey_id)
        if action:
            action()

    def register(self, bindings: dict[str, tuple[str, Callable[[], None]]]) -> list[str]:
        """bindings: name -> (key text, action). Returns a list of problems (e.g. key taken)."""
        self.unregister_all()
        problems: list[str] = []
        if not self.available:
            return problems
        import ctypes
        user32 = ctypes.windll.user32
        for i, (name, (text, action)) in enumerate(bindings.items(), start=1):
            if not text:
                continue
            try:
                mods, vk = parse(text)
            except ValueError as exc:
                problems.append(f"{name}: {exc}")
                continue
            if user32.RegisterHotKey(None, i, mods | MOD_NOREPEAT, vk):
                self._actions[i] = action
            else:
                problems.append(f"{name}: {text} is already used by another program")
        for p in problems:
            log.warning("Hotkey problem: %s", p)
        return problems

    def unregister_all(self) -> None:
        if self.available and self._actions:
            import ctypes
            for i in self._actions:
                ctypes.windll.user32.UnregisterHotKey(None, i)
        self._actions.clear()

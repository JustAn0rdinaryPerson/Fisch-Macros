"""Talks to Windows: finds the Roblox window and sends mouse and keyboard input.

Uses only the Windows API through ctypes (no extra packages, no hooks, no
drivers). Every input call first checks a guard, and the engine's guard only
passes while the macro is running, not paused, and Roblox is the focused
window, so input can never land in another program.

On other systems everything here reports "no Roblox window" and sends nothing.
"""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
from typing import Callable

log = logging.getLogger("fisch_macro")

IS_WINDOWS = sys.platform == "win32"

# Roblox from roblox.com, and the Microsoft Store version.
ROBLOX_EXES = ("robloxplayerbeta.exe", "windows10universal.exe")
ROBLOX_TITLE = "Roblox"

if IS_WINDOWS:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    ULONG_PTR = ctypes.c_size_t

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
    user32.SendInput.restype = wintypes.UINT
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetClientRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    user32.ClientToScreen.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.POINT))
    user32.IsIconic.argtypes = (wintypes.HWND,)
    user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
    user32.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
    user32.FindWindowW.restype = wintypes.HWND
    user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.WindowFromPoint.argtypes = (wintypes.POINT,)
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
    user32.GetAncestor.restype = wintypes.HWND
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_MOVE, MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x1, 0x2, 0x4
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x8, 0x10
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_DELTA = 120             # one notch of the mouse wheel
GA_ROOT = 2
KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE = 0x2, 0x8
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

# Keyboard scan codes (set 1). Roblox reads scan codes, so these work in game.
SCAN = {"enter": 0x1C, "backslash": 0x2B, **{str(n): 0x01 + n for n in range(1, 10)}}   # "1".."9" = 0x02..0x0A
SCAN["grave"] = 0x29          # the ` key: opens and closes Fisch's inventory
SCAN |= {"space": 0x39, "backspace": 0x0E}
SCAN |= {"shift": 0x2A, "ctrl": 0x1D, "alt": 0x38, ",": 0x33, ".": 0x34}     # the Special Action key, Tranquility's lanes
for _first, _row in ((0x10, "qwertyuiop"), (0x1E, "asdfghjkl"), (0x2C, "zxcvbnm")):     # for the inventory's search, H: Bestiary
    SCAN |= {ch: _first + i for i, ch in enumerate(_row)}


def _exe_name(hwnd) -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value.replace("/", "\\").rsplit("\\", 1)[-1].lower()
        return ""
    finally:
        kernel32.CloseHandle(handle)


def _title(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, len(buf))
    return buf.value


def is_roblox(hwnd) -> bool:
    """True if this window belongs to the Roblox game client (checked by program name, not just title)."""
    if not IS_WINDOWS or not hwnd:
        return False
    exe = _exe_name(hwnd)
    if exe == "robloxplayerbeta.exe":
        return True
    return exe in ROBLOX_EXES and _title(hwnd) == ROBLOX_TITLE


def foreground_roblox():
    """The Roblox window if it is the focused window, else None."""
    if not IS_WINDOWS:
        return None
    hwnd = user32.GetForegroundWindow()
    return hwnd if is_roblox(hwnd) else None


def find_roblox():
    """The Roblox window, focused or not, else None."""
    if not IS_WINDOWS:
        return None
    hwnd = foreground_roblox()
    if hwnd:
        return hwnd
    hwnd = user32.FindWindowW(None, ROBLOX_TITLE)
    return hwnd if is_roblox(hwnd) else None


def roblox_at(x: int, y: int) -> bool:
    """True if the window under this screen point is Roblox (not the macro's own window or another one)."""
    if not IS_WINDOWS:
        return False
    hwnd = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
    root = user32.GetAncestor(hwnd, GA_ROOT) if hwnd else None
    return is_roblox(root or hwnd)


def left_button_down() -> bool:
    """True while the left mouse button is held (read only: used to notice you reeling by hand)."""
    if not IS_WINDOWS:
        return False
    return bool(user32.GetAsyncKeyState(0x01) & 0x8000)


def client_rect(hwnd) -> tuple[int, int, int, int] | None:
    """The game area of a window (no title bar or borders) as screen x, y, width, height."""
    if not IS_WINDOWS or not hwnd or user32.IsIconic(hwnd):
        return None
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None
    origin = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w <= 0 or h <= 0:
        return None
    return origin.x, origin.y, w, h


class Input:
    """Mouse and keyboard output. Does nothing unless `guard()` returns True at the moment of sending.

    Remembers whether the mouse button is held so it can always be released,
    even when the guard no longer passes (releasing never hurts another window).
    """

    def __init__(self, guard: Callable[[], bool]):
        self.guard = guard
        self._lock = threading.Lock()
        self.mouse_held = False
        self.right_held = False
        self.min_gap = 0.0          # set_held leaves the button alone this long after its last change
        self.changed_at = 0.0       # when the left button last went down or up (time.monotonic)

    # -- low level
    def _send(self, *inputs) -> None:
        if not IS_WINDOWS:
            return
        arr = (INPUT * len(inputs))(*inputs)
        user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))

    @staticmethod
    def _mouse(flags: int, dx: int = 0, dy: int = 0):
        return INPUT(INPUT_MOUSE, _INPUTUNION(mi=MOUSEINPUT(dx, dy, 0, flags, 0, 0))) if IS_WINDOWS else None

    @staticmethod
    def _wheel(notches: int):
        data = (int(notches) * WHEEL_DELTA) & 0xFFFFFFFF       # mouseData is unsigned: down = negative
        return INPUT(INPUT_MOUSE, _INPUTUNION(mi=MOUSEINPUT(0, 0, data, MOUSEEVENTF_WHEEL, 0, 0))) if IS_WINDOWS else None

    @staticmethod
    def _key(scan: int, up: bool):
        flags = KEYEVENTF_SCANCODE | (KEYEVENTF_KEYUP if up else 0)
        return INPUT(INPUT_KEYBOARD, _INPUTUNION(ki=KEYBDINPUT(0, scan, flags, 0, 0))) if IS_WINDOWS else None

    # -- actions
    def mouse_down(self) -> bool:
        with self._lock:
            if self.mouse_held or not self.guard():
                return self.mouse_held
            self._send(self._mouse(MOUSEEVENTF_LEFTDOWN))
            self.mouse_held = True
            self.changed_at = time.monotonic()
            return True

    def mouse_up(self) -> None:
        with self._lock:
            if self.mouse_held:
                self._send(self._mouse(MOUSEEVENTF_LEFTUP))
                self.mouse_held = False
                self.changed_at = time.monotonic()

    def set_held(self, hold: bool) -> None:
        """Holds or lets go of the left button. Within `min_gap` seconds of its last change it does
        nothing (the Requiem's reel snaps otherwise). mouse_up() and release_all() always let go."""
        if hold != self.mouse_held and time.monotonic() - self.changed_at < self.min_gap:
            return
        self.mouse_down() if hold else self.mouse_up()

    def set_right(self, hold: bool) -> None:
        """Holds or lets go of the right mouse button (the second reel of Bellona's Waraxe)."""
        with self._lock:
            if hold and not self.right_held and self.guard():
                self._send(self._mouse(MOUSEEVENTF_RIGHTDOWN))
                self.right_held = True
            elif not hold and self.right_held:
                self._send(self._mouse(MOUSEEVENTF_RIGHTUP))
                self.right_held = False

    def tap_right(self, press_ms: float = 30) -> bool:
        """One click of the right mouse button."""
        with self._lock:
            if self.right_held or not self.guard():
                return False
            self._send(self._mouse(MOUSEEVENTF_RIGHTDOWN))
            self.right_held = True
        time.sleep(press_ms / 1000)
        self.set_right(False)
        return True

    def click_at(self, x: int, y: int, press_ms: float = 25) -> bool:
        """Moves to a screen point and clicks. Roblox only notices a click after the mouse has moved."""
        with self._lock:
            if not self.guard():
                return False
            if IS_WINDOWS:
                user32.SetCursorPos(int(x), int(y))
                self._send(self._mouse(MOUSEEVENTF_MOVE, 1, 0))
                self._send(self._mouse(MOUSEEVENTF_MOVE, -1, 0))
        time.sleep(0.01)
        with self._lock:
            if not self.guard():
                return False
            self._send(self._mouse(MOUSEEVENTF_LEFTDOWN))
            self.mouse_held = True
        time.sleep(press_ms / 1000)
        self.mouse_up()
        return True

    def point_at(self, x: int, y: int) -> bool:
        """Puts the cursor on a screen point (the mouse wheel goes to the window under the cursor). Like
        click_at it also nudges the mouse, because Roblox only notices where the cursor is after a mouse
        move: without one the wheel zooms the camera instead of scrolling the list under the cursor."""
        with self._lock:
            if not self.guard():
                return False
            if IS_WINDOWS:
                user32.SetCursorPos(int(x), int(y))
                self._send(self._mouse(MOUSEEVENTF_MOVE, 1, 0))
                self._send(self._mouse(MOUSEEVENTF_MOVE, -1, 0))
        return True

    def scroll(self, notches: int) -> bool:
        """Turns the mouse wheel by this many notches: up (zoom in) when positive, down when negative."""
        with self._lock:
            if not self.guard():
                return False
            self._send(self._wheel(notches))
        return True

    def right_drag(self, dx: int, dy: int, step: int = 20, gap_s: float = 0.008) -> bool:
        """Holds the right mouse button and moves the mouse by dx, dy in small steps (turns the Roblox camera).

        Small steps keep Windows mouse acceleration from changing how far the camera turns. The button is
        always let go at the end, also when the guard stops passing part way.
        """
        with self._lock:
            if self.right_held or not self.guard():
                return False
            self._send(self._mouse(MOUSEEVENTF_RIGHTDOWN))
            self.right_held = True
        ok = True
        try:
            time.sleep(0.03)
            n = max(1, int(max(abs(dx), abs(dy)) / max(1, step)))
            sent_x = sent_y = 0
            for i in range(1, n + 1):
                tx, ty = round(dx * i / n), round(dy * i / n)
                with self._lock:
                    if not self.guard():
                        ok = False
                        break
                    self._send(self._mouse(MOUSEEVENTF_MOVE, tx - sent_x, ty - sent_y))
                sent_x, sent_y = tx, ty
                time.sleep(gap_s)
        finally:
            self.set_right(False)
        return ok

    def tap_key(self, name: str, press_ms: float = 30) -> bool:
        scan = SCAN[name]
        with self._lock:
            if not self.guard():
                return False
            self._send(self._key(scan, False))
        time.sleep(press_ms / 1000)
        with self._lock:
            self._send(self._key(scan, True))   # always let go of a key we pressed
        return True

    def release_all(self) -> None:
        self.mouse_up()
        self.set_right(False)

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
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_MOVE, MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x1, 0x2, 0x4
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x8, 0x10
KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE = 0x2, 0x8
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

# Keyboard scan codes (set 1). Roblox reads scan codes, so these work in game.
SCAN = {"enter": 0x1C, "backslash": 0x2B, **{str(n): 0x01 + n for n in range(1, 10)}}   # "1".."9" = 0x02..0x0A
SCAN["grave"] = 0x29          # the ` key: opens and closes Fisch's inventory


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
            return True

    def mouse_up(self) -> None:
        with self._lock:
            if self.mouse_held:
                self._send(self._mouse(MOUSEEVENTF_LEFTUP))
                self.mouse_held = False

    def set_held(self, hold: bool) -> None:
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

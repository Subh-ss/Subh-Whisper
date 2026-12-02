"""Universal live keyboard typing on Windows via Win32 SendInput."""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from typing import Optional

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
VK_TAB = 0x09
VK_RETURN = 0x0D

ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_int32),
        ("dy", ctypes.c_int32),
        ("mouseData", ctypes.c_uint32),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_uint16),
        ("wScan", ctypes.c_uint16),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", ctypes.c_uint32),
        ("wParamL", ctypes.c_uint16),
        ("wParamH", ctypes.c_uint16),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_uint32),
        ("u", _INPUT_UNION),
    ]


class WindowsTyper:
    """Types English, Hindi, and Unicode text into the active Windows cursor via SendInput."""

    def __init__(self) -> None:
        self._user32 = ctypes.windll.user32 if sys.platform == "win32" else None
        if self._user32 is not None:
            self._user32.SendInput.argtypes = [
                ctypes.c_uint,
                ctypes.POINTER(INPUT),
                ctypes.c_int,
            ]
            self._user32.SendInput.restype = ctypes.c_uint

    @property
    def is_ready(self) -> bool:
        return self._user32 is not None

    def ensure_session(self, timeout_sec: float = 1.0) -> bool:
        return self._user32 is not None

    def _send_vk(self, vk: int) -> None:
        assert self._user32 is not None
        pair = (INPUT * 2)()
        pair[0].type = INPUT_KEYBOARD
        pair[0].u.ki = KEYBDINPUT(vk, 0, 0, 0, 0)
        pair[1].type = INPUT_KEYBOARD
        pair[1].u.ki = KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP, 0, 0)
        self._user32.SendInput(2, pair, ctypes.sizeof(INPUT))

    def _send_unicode_unit(self, code_unit: int) -> None:
        assert self._user32 is not None
        pair = (INPUT * 2)()
        pair[0].type = INPUT_KEYBOARD
        pair[0].u.ki = KEYBDINPUT(0, code_unit, KEYEVENTF_UNICODE, 0, 0)
        pair[1].type = INPUT_KEYBOARD
        pair[1].u.ki = KEYBDINPUT(0, code_unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0)
        self._user32.SendInput(2, pair, ctypes.sizeof(INPUT))

    def type_text(
        self, text: str, abort_event: Optional[threading.Event] = None
    ) -> bool:
        """Send live Unicode keystrokes into whichever Windows window has focus."""
        if not text:
            return True
        if self._user32 is None:
            return False
        if abort_event is not None and abort_event.is_set():
            return False

        try:
            for ch in text:
                if abort_event is not None and abort_event.is_set():
                    return False
                if ch == "\n":
                    self._send_vk(VK_RETURN)
                elif ch == "\t":
                    self._send_vk(VK_TAB)
                else:
                    utf16 = ch.encode("utf-16-le")
                    for i in range(0, len(utf16), 2):
                        unit = int.from_bytes(utf16[i : i + 2], "little")
                        self._send_unicode_unit(unit)
                time.sleep(0.003)
            return True
        except Exception as exc:
            print(f"[WindowsTyper] type_text failed: {exc}", file=sys.stderr, flush=True)
            return False

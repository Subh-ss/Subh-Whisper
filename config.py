"""Configuration persistence, Win32 hotkey parsing, and Windows autostart helpers."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

APPDATA_DIR = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
LOCALAPPDATA_DIR = Path(
    os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")
)
CONFIG_DIR = APPDATA_DIR / "SubhWhisper"
CONFIG_FILE = CONFIG_DIR / "config.json"
CACHE_DIR = LOCALAPPDATA_DIR / "SubhWhisper"
PORT_FILE = CACHE_DIR / "control.port"

MODEL_OPTIONS = [
    ("tiny", "Ultra-Light (tiny)"),
    ("base", "Balanced-Light (base)"),
    ("small", "Accurate (small)"),
    ("medium", "Heavy (medium)"),
    ("large-v3-turbo", "Max (large-v3-turbo)"),
]

LANGUAGE_OPTIONS = [
    ("auto", "Auto-Detect"),
    ("en", "English"),
    ("hi", "Hindi"),
    ("es", "Spanish"),
    ("fr", "French"),
    ("de", "German"),
    ("ja", "Japanese"),
    ("zh", "Chinese"),
]

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_SPECIAL_VK = {
    "space": 0x20,
    "return": 0x0D,
    "enter": 0x0D,
    "tab": 0x09,
    "escape": 0x1B,
    "esc": 0x1B,
    "insert": 0x2D,
    "delete": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "page_up": 0x21,
    "page_down": 0x22,
    "pause": 0x13,
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
}


@dataclass
class AppConfig:
    model: str = "tiny"
    language: str = "auto"
    hotkey: str = "<Control><Alt>w"
    ui_hotkey: str = "<Control><Alt>u"
    auto_copy: bool = True
    live_type: bool = True
    last_transcript: str = ""


def resource_path(*parts: str) -> Path:
    """Resolve bundled resource paths in both source and PyInstaller --onefile builds."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base.joinpath(*parts)


def load_config() -> AppConfig:
    """Load configuration from disk, returning defaults on missing or invalid data."""
    if not CONFIG_FILE.exists():
        return AppConfig()
    try:
        raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        defaults = asdict(AppConfig())
        merged = {k: raw.get(k, v) for k, v in defaults.items()}
        return AppConfig(**merged)
    except (OSError, json.JSONDecodeError, TypeError):
        return AppConfig()


def save_config(cfg: AppConfig) -> None:
    """Persist configuration to disk."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(asdict(cfg), indent=2), encoding="utf-8")


def parse_win32_hotkey(accel: str) -> Optional[tuple[int, int]]:
    """Convert '<Control><Alt>w' into (win32_modifiers, virtual_key_code)."""
    if not accel:
        return None
    mods = MOD_NOREPEAT
    rest = accel
    token_map = {
        "<Control>": MOD_CONTROL,
        "<Primary>": MOD_CONTROL,
        "<Ctrl>": MOD_CONTROL,
        "<Alt>": MOD_ALT,
        "<Shift>": MOD_SHIFT,
        "<Super>": MOD_WIN,
        "<Win>": MOD_WIN,
    }
    for tok, flag in token_map.items():
        if tok.lower() in rest.lower():
            mods |= flag
            idx = rest.lower().find(tok.lower())
            rest = rest[:idx] + rest[idx + len(tok) :]

    key = rest.strip().lower()
    if not key:
        return None
    if len(key) == 1 and ("a" <= key <= "z" or "0" <= key <= "9"):
        return mods, ord(key.upper())
    if key in _SPECIAL_VK:
        return mods, _SPECIAL_VK[key]
    return None


def set_windows_autostart(enabled: bool, command: Optional[str] = None) -> bool:
    """Register or remove Subh Whisper from HKCU Run autostart on Windows."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            if enabled and command:
                winreg.SetValueEx(key, "SubhWhisper", 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, "SubhWhisper")
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def format_hotkey_label(accel: str) -> str:
    """Convert '<Control><Alt>w' to 'Ctrl + Alt + W'."""
    if not accel:
        return "Not set"
    replacements = {
        "<Primary>": "Ctrl + ",
        "<Control>": "Ctrl + ",
        "<Ctrl>": "Ctrl + ",
        "<Alt>": "Alt + ",
        "<Shift>": "Shift + ",
        "<Super>": "Win + ",
        "<Win>": "Win + ",
    }
    label = accel
    for token, pretty in replacements.items():
        label = label.replace(token, pretty)
    parts = [p.strip() for p in label.split("+") if p.strip()]
    if parts:
        parts[-1] = parts[-1].upper() if len(parts[-1]) == 1 else parts[-1]
    return " + ".join(parts)

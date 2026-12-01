"""Configuration persistence and GNOME custom keyboard shortcut management."""

from __future__ import annotations

import ast
import json
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

CONFIG_DIR = Path.home() / ".config" / "whisper-flow"
CONFIG_FILE = CONFIG_DIR / "config.json"
CACHE_DIR = Path.home() / ".cache" / "whisper-flow"
SOCKET_PATH = CACHE_DIR / "control.sock"
LAUNCHER_PATH = Path.home() / ".local" / "bin" / "subh-whisper"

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

GNOME_MEDIA_KEYS_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
GNOME_CUSTOM_KEY_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
GNOME_DIRECT_KEY_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/whisper-flow/"
GNOME_UI_KEY_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/subh-whisper-ui/"


@dataclass
class AppConfig:
    model: str = "tiny"
    language: str = "auto"
    hotkey: str = "<Control><Alt>w"
    ui_hotkey: str = "<Control><Alt>u"
    auto_copy: bool = True
    live_type: bool = True
    auto_hide_on_copy: bool = False
    last_transcript: str = ""
    portal_restore_token: str = ""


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


def _run_gsettings(args: list[str]) -> Optional[str]:
    try:
        res = subprocess.run(
            ["gsettings", *args],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return res.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def _set_custom_key(path: str, name: str, command: str, binding: str) -> bool:
    current_raw = _run_gsettings(["get", GNOME_MEDIA_KEYS_SCHEMA, "custom-keybindings"])
    if current_raw is None:
        return False

    if current_raw.startswith("@as "):
        current_list: list[str] = []
    else:
        try:
            parsed = ast.literal_eval(current_raw)
            current_list = list(parsed) if isinstance(parsed, (list, tuple)) else []
        except (SyntaxError, ValueError):
            current_list = []

    if path not in current_list:
        current_list.append(path)
        formatted = "[" + ", ".join(f"'{p}'" for p in current_list) + "]"
        if _run_gsettings(["set", GNOME_MEDIA_KEYS_SCHEMA, "custom-keybindings", formatted]) is None:
            return False

    rel_schema = f"{GNOME_CUSTOM_KEY_SCHEMA}:{path}"
    return (
        _run_gsettings(["set", rel_schema, "name", name]) is not None
        and _run_gsettings(["set", rel_schema, "command", command]) is not None
        and _run_gsettings(["set", rel_schema, "binding", binding]) is not None
    )


def apply_gnome_hotkey(binding: str, command: Optional[str] = None) -> tuple[bool, str]:
    """Register or update the Direct-Type global shortcut in GNOME."""
    cmd = command or f"{LAUNCHER_PATH} --toggle"
    ok = _set_custom_key(GNOME_DIRECT_KEY_PATH, "Subh Whisper Direct Type", cmd, binding)
    if not ok:
        return False, "Failed to update GNOME Direct-Type shortcut."
    return True, f"Direct Type bound to {format_hotkey_label(binding)}"


def apply_gnome_ui_hotkey(binding: str, command: Optional[str] = None) -> tuple[bool, str]:
    """Register or update the Floating-UI global shortcut in GNOME."""
    cmd = command or f"{LAUNCHER_PATH} --toggle-ui"
    ok = _set_custom_key(GNOME_UI_KEY_PATH, "Subh Whisper Open UI", cmd, binding)
    if not ok:
        return False, "Failed to update GNOME UI shortcut."
    return True, f"UI mode bound to {format_hotkey_label(binding)}"


def format_hotkey_label(accel: str) -> str:
    """Convert a GTK/GNOME accelerator string like '<Control><Alt>w' to 'Ctrl + Alt + W'."""
    if not accel:
        return "Not set"
    replacements = {
        "<Primary>": "Ctrl + ",
        "<Control>": "Ctrl + ",
        "<Ctrl>": "Ctrl + ",
        "<Alt>": "Alt + ",
        "<Shift>": "Shift + ",
        "<Super>": "Super + ",
    }
    label = accel
    for token, pretty in replacements.items():
        label = label.replace(token, pretty)
    parts = [p.strip() for p in label.split("+") if p.strip()]
    if parts:
        parts[-1] = parts[-1].upper() if len(parts[-1]) == 1 else parts[-1]
    return " + ".join(parts)

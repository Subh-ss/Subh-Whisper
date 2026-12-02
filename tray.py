"""Windows taskbar notification-area icon and menu using pystray + Pillow."""

from __future__ import annotations

import threading
from typing import Callable

import pystray
from pystray import MenuItem as Item

from config import LANGUAGE_OPTIONS, MODEL_OPTIONS, AppConfig, format_hotkey_label
from icons.make_ico import draw_tray_wave_icon


class WindowsTray:
    """Renders the 3-bar Whisper soundwave icon near the Windows system clock."""

    def __init__(
        self,
        get_config: Callable[[], AppConfig],
        get_state: Callable[[], str],
        get_mode: Callable[[], str],
        on_toggle_direct: Callable[[], None],
        on_toggle_ui: Callable[[], None],
        on_show_window: Callable[[], None],
        on_select_model: Callable[[str], None],
        on_select_language: Callable[[str], None],
        on_open_hotkey_dialog: Callable[[], None],
        on_toggle_live_type: Callable[[], None],
        on_toggle_auto_copy: Callable[[], None],
        on_copy_last: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self._get_config = get_config
        self._get_state = get_state
        self._get_mode = get_mode
        self._on_toggle_direct = on_toggle_direct
        self._on_toggle_ui = on_toggle_ui
        self._on_show_window = on_show_window
        self._on_select_model = on_select_model
        self._on_select_language = on_select_language
        self._on_open_hotkey_dialog = on_open_hotkey_dialog
        self._on_toggle_live_type = on_toggle_live_type
        self._on_toggle_auto_copy = on_toggle_auto_copy
        self._on_copy_last = on_copy_last
        self._on_quit = on_quit

        self._icons = {
            "idle": draw_tray_wave_icon("idle"),
            "direct": draw_tray_wave_icon("direct"),
            "ui": draw_tray_wave_icon("ui"),
        }
        self._tray: pystray.Icon | None = None

    def _current_icon_key(self) -> str:
        state = self._get_state()
        if state in ("recording", "transcribing"):
            return "direct" if self._get_mode() == "direct" else "ui"
        return "idle"

    def _current_title(self) -> str:
        state = self._get_state()
        if state == "recording":
            return (
                "Subh Whisper (Direct Typing...)"
                if self._get_mode() == "direct"
                else "Subh Whisper (UI Listening...)"
            )
        if state == "transcribing":
            return "Subh Whisper (Finalizing...)"
        return "Subh Whisper (Ready)"

    def _build_menu(self) -> pystray.Menu:
        return pystray.Menu(
            Item(
                lambda _item: (
                    "Stop Direct Typing"
                    if self._get_state() == "recording"
                    else f"Direct Type at Cursor ({format_hotkey_label(self._get_config().hotkey)})"
                ),
                lambda _icon, _item: self._on_toggle_direct(),
                default=True,
                enabled=lambda _item: self._get_state() != "transcribing",
            ),
            Item(
                lambda _item: (
                    "Stop & Show in UI"
                    if self._get_state() == "recording"
                    else f"Dictate in Floating UI ({format_hotkey_label(self._get_config().ui_hotkey)})"
                ),
                lambda _icon, _item: self._on_toggle_ui(),
                enabled=lambda _item: self._get_state() != "transcribing",
            ),
            Item("Open Floating Panel", lambda _icon, _item: self._on_show_window()),
            pystray.Menu.SEPARATOR,
            Item(
                lambda _item: f"Model ({self._get_config().model})",
                pystray.Menu(
                    *[
                        Item(
                            label,
                            lambda _icon, _item, m=key: self._on_select_model(m),
                            checked=lambda _item, m=key: self._get_config().model == m,
                            radio=True,
                        )
                        for key, label in MODEL_OPTIONS
                    ]
                ),
            ),
            Item(
                lambda _item: f"Language ({dict(LANGUAGE_OPTIONS).get(self._get_config().language, self._get_config().language)})",
                pystray.Menu(
                    *[
                        Item(
                            label,
                            lambda _icon, _item, c=code: self._on_select_language(c),
                            checked=lambda _item, c=code: self._get_config().language == c,
                            radio=True,
                        )
                        for code, label in LANGUAGE_OPTIONS
                    ]
                ),
            ),
            Item(
                lambda _item: f"Hotkeys ({format_hotkey_label(self._get_config().hotkey)})...",
                lambda _icon, _item: self._on_open_hotkey_dialog(),
            ),
            Item(
                "Type Live Into Active App",
                lambda _icon, _item: self._on_toggle_live_type(),
                checked=lambda _item: self._get_config().live_type,
            ),
            Item(
                "Auto-Copy to Clipboard",
                lambda _icon, _item: self._on_toggle_auto_copy(),
                checked=lambda _item: self._get_config().auto_copy,
            ),
            pystray.Menu.SEPARATOR,
            Item(
                "Copy Last Transcript",
                lambda _icon, _item: self._on_copy_last(),
                enabled=lambda _item: bool(self._get_config().last_transcript),
            ),
            Item("Quit Subh Whisper", lambda _icon, _item: self._on_quit()),
        )

    def start(self) -> None:
        self._tray = pystray.Icon(
            "subh-whisper",
            self._icons["idle"],
            self._current_title(),
            self._build_menu(),
        )
        threading.Thread(target=self._tray.run, daemon=True).start()

    def refresh(self) -> None:
        if self._tray is None:
            return
        self._tray.icon = self._icons[self._current_icon_key()]
        self._tray.title = self._current_title()
        try:
            self._tray.update_menu()
        except Exception:
            pass

    def stop(self) -> None:
        if self._tray is not None:
            try:
                self._tray.stop()
            except Exception:
                pass
            self._tray = None

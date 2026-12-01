"""Antigravity-style rounded matte-black chat box UI and hotkey binder."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from config import LANGUAGE_OPTIONS, MODEL_OPTIONS, AppConfig, format_hotkey_label

CSS = b"""
window.ag-window {
    background-color: rgba(0, 0, 0, 0);
    background-image: none;
    color: #f3f4f6;
}
.ag-card {
    background-color: #0e1016;
    background-image: none;
    border-radius: 18px;
    border: 1px solid #2a2f3d;
}
.ag-title {
    font-weight: 700;
    font-size: 13px;
    color: #e5e7eb;
}
.ag-status-idle {
    color: #34d399;
    font-weight: 600;
    font-size: 12px;
}
.ag-status-rec {
    color: #ef4444;
    font-weight: 700;
    font-size: 12px;
}
.ag-status-proc {
    color: #60a5fa;
    font-weight: 700;
    font-size: 12px;
}
.ag-badge {
    background-color: #1c202c;
    border: 1px solid #2e3446;
    border-radius: 999px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
    color: #cbd5e1;
}
.ag-input-shell {
    background-color: #161922;
    border: 1px solid #262b38;
    border-radius: 14px;
}
.ag-textview, .ag-textview text {
    background-color: #161922;
    color: #f8fafc;
    font-size: 14px;
    caret-color: #60a5fa;
}
.ag-placeholder {
    color: #6b7280;
    font-size: 13px;
}
.ag-chip, .ag-chip button {
    background-color: #181b25;
    background-image: none;
    color: #d1d5db;
    border: 1px solid #2a3040;
    border-radius: 999px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 600;
    box-shadow: none;
    min-height: 24px;
}
.ag-chip:hover, .ag-chip button:hover {
    background-color: #212634;
    border-color: #3b4256;
    color: #ffffff;
}
.ag-chip-active {
    background-color: #172554;
    background-image: none;
    color: #93c5fd;
    border: 1px solid #2563eb;
    border-radius: 999px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 600;
    box-shadow: none;
    min-height: 24px;
}
.ag-btn-mic {
    background-color: #2563eb;
    background-image: none;
    color: #ffffff;
    border: none;
    border-radius: 999px;
    padding: 5px 14px;
    font-size: 12px;
    font-weight: 700;
    box-shadow: none;
    min-height: 28px;
}
.ag-btn-mic:hover {
    background-color: #3b82f6;
}
.ag-btn-mic.recording {
    background-color: #991b1b;
}
.ag-btn-mic.recording:hover {
    background-color: #b91c1c;
}
.ag-btn-icon {
    background-color: #181b25;
    background-image: none;
    color: #9ca3af;
    border: 1px solid #2a3040;
    border-radius: 999px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
    box-shadow: none;
    min-height: 24px;
}
.ag-btn-icon:hover {
    background-color: #232836;
    color: #f9fafb;
}
"""


class HotkeyDialog(Gtk.Dialog):
    """Modal dialog to bind both Direct-Type and Floating-UI global shortcuts."""

    def __init__(
        self, parent: Gtk.Window | None, direct_hotkey: str, ui_hotkey: str
    ) -> None:
        super().__init__(
            title="Global Hotkeys — Subh Whisper",
            transient_for=parent,
            modal=True,
        )
        self.set_default_size(420, 220)
        self.direct_accel = direct_hotkey
        self.ui_accel = ui_hotkey
        self._active_target = "direct"

        box = self.get_content_area()
        box.set_spacing(12)
        box.set_margin_top(16)
        box.set_margin_bottom(12)
        box.set_margin_start(18)
        box.set_margin_end(18)

        info = Gtk.Label(
            label="Select a mode below, then press your desired key combination:"
        )
        info.set_line_wrap(True)
        info.set_xalign(0.0)
        box.pack_start(info, False, False, 0)

        self._direct_btn = Gtk.ToggleButton()
        self._direct_btn.set_active(True)
        self._direct_btn.connect("toggled", self._on_target_toggled, "direct")
        box.pack_start(self._direct_btn, False, False, 0)

        self._ui_btn = Gtk.ToggleButton()
        self._ui_btn.connect("toggled", self._on_target_toggled, "ui")
        box.pack_start(self._ui_btn, False, False, 0)

        self._refresh_labels()
        self.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.add_button("Save Hotkeys", Gtk.ResponseType.OK)
        self.connect("key-press-event", self._on_key_press)
        self.show_all()

    def _refresh_labels(self) -> None:
        self._direct_btn.set_label(
            f"Direct Type at Cursor (no UI):  {format_hotkey_label(self.direct_accel)}"
        )
        self._ui_btn.set_label(
            f"Open Floating UI & Dictate:    {format_hotkey_label(self.ui_accel)}"
        )

    def _on_target_toggled(self, btn: Gtk.ToggleButton, target: str) -> None:
        if not btn.get_active():
            return
        self._active_target = target
        other = self._ui_btn if target == "direct" else self._direct_btn
        if other.get_active():
            other.set_active(False)

    def _on_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        keyval = Gdk.keyval_to_lower(event.keyval)
        modifier_keys = {
            Gdk.KEY_Control_L,
            Gdk.KEY_Control_R,
            Gdk.KEY_Shift_L,
            Gdk.KEY_Shift_R,
            Gdk.KEY_Alt_L,
            Gdk.KEY_Alt_R,
            Gdk.KEY_Super_L,
            Gdk.KEY_Super_R,
            Gdk.KEY_Meta_L,
            Gdk.KEY_Meta_R,
        }
        if event.keyval in modifier_keys:
            return True

        mask = event.state & (
            Gdk.ModifierType.CONTROL_MASK
            | Gdk.ModifierType.MOD1_MASK
            | Gdk.ModifierType.SHIFT_MASK
            | Gdk.ModifierType.SUPER_MASK
        )
        accel = Gtk.accelerator_name(keyval, mask)
        if accel:
            if self._active_target == "direct":
                self.direct_accel = accel
            else:
                self.ui_accel = accel
            self._refresh_labels()
        return True


class WhisperFlowWindow(Gtk.Window):
    """Floating Antigravity-style rounded black chat composer for live voice dictation."""

    def __init__(
        self,
        get_config: Callable[[], AppConfig],
        on_toggle: Callable[[], None],
        on_cancel_recording: Callable[[], None],
        on_change_model: Callable[[str], None],
        on_change_language: Callable[[str], None],
        on_toggle_live_type: Callable[[], None],
        on_open_hotkey: Callable[[], None],
    ) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self._get_config = get_config
        self._on_toggle = on_toggle
        self._on_cancel_recording = on_cancel_recording
        self._on_change_model = on_change_model
        self._on_change_language = on_change_language
        self._on_toggle_live_type = on_toggle_live_type
        self._on_open_hotkey = on_open_hotkey
        self._state = "idle"
        self._timer_id = 0
        self._elapsed = 0
        self._syncing_combos = False

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        self.set_title("Subh Whisper")
        self.set_wmclass("subh-whisper", "Subh Whisper")
        icon_path = Path.home() / ".local/share/icons/hicolor/scalable/apps/subh-whisper.svg"
        if icon_path.exists():
            try:
                Gtk.Window.set_default_icon_from_file(str(icon_path))
                self.set_icon_from_file(str(icon_path))
            except Exception:
                pass
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_resizable(False)
        self.set_default_size(520, -1)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.get_style_context().add_class("ag-window")

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None and screen.is_composited():
            self.set_visual(visual)

        self.connect("delete-event", self._on_delete)
        self.connect("key-press-event", self._on_key_press)
        self.connect("button-press-event", self._on_button_press)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.get_style_context().add_class("ag-card")
        card.set_margin_top(2)
        card.set_margin_bottom(2)
        card.set_margin_start(2)
        card.set_margin_end(2)
        self.add(card)

        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        inner.set_margin_top(14)
        inner.set_margin_bottom(14)
        inner.set_margin_start(16)
        inner.set_margin_end(16)
        card.add(inner)

        # Header row
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title = Gtk.Label(label="Subh Whisper")
        title.get_style_context().add_class("ag-title")
        header.pack_start(title, False, False, 0)

        self._status_label = Gtk.Label(label="● Ready")
        self._status_label.get_style_context().add_class("ag-status-idle")
        header.pack_start(self._status_label, False, False, 4)

        spacer = Gtk.Box()
        header.pack_start(spacer, True, True, 0)

        self._lang_badge = Gtk.Label(label="")
        self._lang_badge.get_style_context().add_class("ag-badge")
        self._lang_badge.set_no_show_all(True)
        header.pack_start(self._lang_badge, False, False, 0)

        close_btn = Gtk.Button(label="✕")
        close_btn.get_style_context().add_class("ag-btn-icon")
        close_btn.connect("clicked", lambda _w: self.hide_panel())
        header.pack_start(close_btn, False, False, 0)
        inner.pack_start(header, False, False, 0)

        # Antigravity chat input shell (live transcript area)
        input_shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        input_shell.get_style_context().add_class("ag-input-shell")

        scroll = Gtk.ScrolledWindow()
        scroll.set_min_content_height(76)
        scroll.set_max_content_height(160)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self._text_view = Gtk.TextView()
        self._text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._text_view.get_style_context().add_class("ag-textview")
        self._text_view.set_left_margin(12)
        self._text_view.set_right_margin(12)
        self._text_view.set_top_margin(10)
        self._text_view.set_bottom_margin(10)
        self._text_view.connect("button-press-event", self._on_text_clicked)
        scroll.add(self._text_view)
        input_shell.pack_start(scroll, True, True, 0)

        self._placeholder_hint = Gtk.Label(
            label="Speak now — live text appears here and types into your focused chat box"
        )
        self._placeholder_hint.get_style_context().add_class("ag-placeholder")
        self._placeholder_hint.set_xalign(0.0)
        self._placeholder_hint.set_margin_start(12)
        self._placeholder_hint.set_margin_end(12)
        self._placeholder_hint.set_margin_bottom(8)
        input_shell.pack_start(self._placeholder_hint, False, False, 0)
        inner.pack_start(input_shell, True, True, 0)

        # Bottom composer bar (chips on left, copy + mic on right)
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        self._model_combo = Gtk.ComboBoxText()
        self._model_combo.get_style_context().add_class("ag-chip")
        for key, label in MODEL_OPTIONS:
            self._model_combo.append(key, label)
        self._model_combo.connect("changed", self._on_model_combo_changed)
        toolbar.pack_start(self._model_combo, False, False, 0)

        self._lang_combo = Gtk.ComboBoxText()
        self._lang_combo.get_style_context().add_class("ag-chip")
        for code, label in LANGUAGE_OPTIONS:
            self._lang_combo.append(code, label)
        self._lang_combo.connect("changed", self._on_lang_combo_changed)
        toolbar.pack_start(self._lang_combo, False, False, 0)

        self._live_type_btn = Gtk.Button()
        self._live_type_btn.connect("clicked", lambda _w: self._on_toggle_live_type())
        toolbar.pack_start(self._live_type_btn, False, False, 0)

        self._hotkey_btn = Gtk.Button()
        self._hotkey_btn.get_style_context().add_class("ag-chip")
        self._hotkey_btn.connect("clicked", lambda _w: self._on_open_hotkey())
        toolbar.pack_start(self._hotkey_btn, False, False, 0)

        right_spacer = Gtk.Box()
        toolbar.pack_start(right_spacer, True, True, 0)

        self._copy_btn = Gtk.Button(label="Copy")
        self._copy_btn.set_can_focus(False)
        self._copy_btn.get_style_context().add_class("ag-btn-icon")
        self._copy_btn.connect("clicked", lambda _w: self.copy_current_text())
        toolbar.pack_start(self._copy_btn, False, False, 0)

        self._action_btn = Gtk.Button(label="🎙 Speak")
        self._action_btn.set_can_focus(False)
        self._action_btn.get_style_context().add_class("ag-btn-mic")
        self._action_btn.connect("clicked", lambda _w: self._on_toggle())
        toolbar.pack_start(self._action_btn, False, False, 0)

        inner.pack_start(toolbar, False, False, 0)
        self.sync_from_config()

    def sync_from_config(self) -> None:
        cfg = self._get_config()
        self._syncing_combos = True
        self._model_combo.set_active_id(cfg.model)
        self._lang_combo.set_active_id(cfg.language)
        self._syncing_combos = False
        self._hotkey_btn.set_label(format_hotkey_label(cfg.hotkey))

        ctx = self._live_type_btn.get_style_context()
        ctx.remove_class("ag-chip")
        ctx.remove_class("ag-chip-active")
        if cfg.live_type:
            ctx.add_class("ag-chip-active")
            self._live_type_btn.set_label("Type Live: ON")
        else:
            ctx.add_class("ag-chip")
            self._live_type_btn.set_label("Type Live: OFF")

    def show_panel(self, steal_focus: bool = False) -> None:
        self.sync_from_config()
        self.set_accept_focus(steal_focus)
        self.set_focus_on_map(steal_focus)
        self.show_all()
        self._reposition_top_center()
        if steal_focus:
            self.present()

    def hide_panel(self) -> None:
        if self._state == "recording":
            self._on_cancel_recording()
        self.hide()

    def set_state(self, state: str, status_text: str | None = None) -> None:
        self._state = state
        ctx_status = self._status_label.get_style_context()
        for cls in ("ag-status-idle", "ag-status-rec", "ag-status-proc"):
            ctx_status.remove_class(cls)

        ctx_btn = self._action_btn.get_style_context()
        self._stop_timer()

        if state == "recording":
            ctx_status.add_class("ag-status-rec")
            ctx_btn.add_class("recording")
            self._elapsed = 0
            self._status_label.set_text("● Live 00:00")
            self._action_btn.set_label("■ Stop")
            self._action_btn.set_sensitive(True)
            self._placeholder_hint.set_text(
                f"Listening... press {format_hotkey_label(self._get_config().hotkey)} to finish"
            )
            self._timer_id = GLib.timeout_add_seconds(1, self._tick_timer)
        elif state == "transcribing":
            ctx_status.add_class("ag-status-proc")
            ctx_btn.remove_class("recording")
            self._status_label.set_text(status_text or "Finalizing...")
            self._action_btn.set_label("...")
            self._action_btn.set_sensitive(False)
        else:
            ctx_status.add_class("ag-status-idle")
            ctx_btn.remove_class("recording")
            self._status_label.set_text(status_text or "● Ready")
            self._action_btn.set_label("🎙 Speak")
            self._action_btn.set_sensitive(True)
            self._placeholder_hint.set_text(
                f"Press {format_hotkey_label(self._get_config().hotkey)} anywhere to dictate live"
            )

    def set_live_text(self, text: str, detected_lang: str = "", prob: float = 0.0) -> None:
        """Update the live transcript text box while recording."""
        buf = self._text_view.get_buffer()
        buf.set_text(text)
        end_iter = buf.get_end_iter()
        self._text_view.scroll_to_iter(end_iter, 0.0, False, 0.0, 1.0)
        if detected_lang:
            pct = f" {int(prob * 100)}%" if prob > 0 else ""
            self._lang_badge.set_text(f"{detected_lang.upper()}{pct}")
            self._lang_badge.show()

    def set_result(self, text: str, detected_lang: str, prob: float, copied: bool) -> None:
        self.set_live_text(text, detected_lang, prob)
        self.set_state("idle", "✓ Copied" if copied else "✓ Done")

    def set_error(self, message: str) -> None:
        self.set_state("idle", "Error")
        self._placeholder_hint.set_text(message[:80])

    def copy_current_text(self) -> None:
        buf = self._text_view.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()
        if text:
            self.copy_text(text)
            self._status_label.set_text("✓ Copied")

    def copy_text(self, text: str) -> None:
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(text, -1)
        clipboard.store()

    def _tick_timer(self) -> bool:
        if self._state != "recording":
            self._timer_id = 0
            return False
        self._elapsed += 1
        mins, secs = divmod(self._elapsed, 60)
        self._status_label.set_text(f"● Live {mins:02d}:{secs:02d}")
        return True

    def _stop_timer(self) -> None:
        if self._timer_id:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0

    def _reposition_top_center(self) -> None:
        display = Gdk.Display.get_default()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        if monitor:
            geom = monitor.get_geometry()
            win_w, _ = self.get_size()
            x = geom.x + max(0, (geom.width - max(win_w, 520)) // 2)
            y = geom.y + 44
            self.move(x, y)

    def _on_text_clicked(self, _widget: Gtk.Widget, _event: Gdk.EventButton) -> bool:
        self.set_accept_focus(True)
        self.present()
        return False

    def _on_model_combo_changed(self, combo: Gtk.ComboBoxText) -> None:
        if not self._syncing_combos and combo.get_active_id():
            self._on_change_model(combo.get_active_id())

    def _on_lang_combo_changed(self, combo: Gtk.ComboBoxText) -> None:
        if not self._syncing_combos and combo.get_active_id():
            self._on_change_language(combo.get_active_id())

    def _on_delete(self, _widget: Gtk.Widget, _event: Gdk.Event) -> bool:
        self.hide_panel()
        return True

    def _on_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self.hide_panel()
            return True
        if event.keyval == Gdk.KEY_BackSpace and self._state == "recording":
            self._on_cancel_recording()
            self.set_live_text("", "", 0.0)
            return False
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and self._state == "recording":
            self._on_toggle()
            return True
        return False

    def _on_button_press(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 1 and event.type == Gdk.EventType.BUTTON_PRESS:
            self.begin_move_drag(event.button, int(event.x_root), int(event.y_root), event.time)
        return False

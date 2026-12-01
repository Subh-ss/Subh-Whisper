"""Main entrypoint, live streaming loop, Backspace abort watcher, and daemon for Subh Whisper."""

from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import signal
import socket
import sys
import threading

# Set process name before Gtk initializes so Wayland app_id matches subh-whisper.desktop.
sys.argv[0] = "subh-whisper"

import gi
import numpy as np

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

GLib.set_prgname("subh-whisper")
GLib.set_application_name("Subh Whisper")
Gdk.set_program_class("subh-whisper")

from config import (
    CACHE_DIR,
    SOCKET_PATH,
    AppConfig,
    apply_gnome_hotkey,
    apply_gnome_ui_hotkey,
    format_hotkey_label,
    load_config,
    save_config,
)
from recorder import SAMPLE_RATE, AudioRecorder, WhisperEngine
from tray import TopBarTray
from typer import WaylandTyper
from ui import HotkeyDialog, WhisperFlowWindow


class InputFocusWatcher:
    """Watches for Backspace, mouse clicks, window focus changes, or Alt+Tab/Super during dictation."""

    def __init__(self) -> None:
        self._x11 = None
        lib_name = ctypes.util.find_library("X11")
        if lib_name:
            try:
                x11 = ctypes.cdll.LoadLibrary(lib_name)
                x11.XOpenDisplay.restype = ctypes.c_void_p
                x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
                x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
                x11.XDefaultRootWindow.restype = ctypes.c_ulong
                x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
                x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
                x11.XQueryKeymap.argtypes = [ctypes.c_void_p, ctypes.c_char * 32]
                x11.XGetInputFocus.argtypes = [
                    ctypes.c_void_p,
                    ctypes.POINTER(ctypes.c_ulong),
                    ctypes.POINTER(ctypes.c_int),
                ]
                x11.XQueryPointer.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_ulong,
                    ctypes.POINTER(ctypes.c_ulong),
                    ctypes.POINTER(ctypes.c_ulong),
                    ctypes.POINTER(ctypes.c_int),
                    ctypes.POINTER(ctypes.c_int),
                    ctypes.POINTER(ctypes.c_int),
                    ctypes.POINTER(ctypes.c_int),
                    ctypes.POINTER(ctypes.c_uint),
                ]
                self._x11 = x11
            except Exception:
                self._x11 = None

    @staticmethod
    def _is_key_down(keymap: ctypes.Array[ctypes.c_char], keycode: int) -> bool:
        if keycode <= 0:
            return False
        return bool(keymap[keycode // 8][0] & (1 << (keycode % 8)))

    def watch(
        self,
        stop_event: threading.Event,
        watch_focus_move: bool,
        on_abort,
    ) -> None:
        if not self._x11:
            return
        dpy = self._x11.XOpenDisplay(None)
        if not dpy:
            return
        try:
            root = self._x11.XDefaultRootWindow(dpy)
            kc_bs = self._x11.XKeysymToKeycode(dpy, 0xFF08) or 22
            kc_tab = self._x11.XKeysymToKeycode(dpy, 0xFF09) or 23
            kc_alt_l = self._x11.XKeysymToKeycode(dpy, 0xFFE9) or 64
            kc_alt_r = self._x11.XKeysymToKeycode(dpy, 0xFFEA) or 108
            kc_sup_l = self._x11.XKeysymToKeycode(dpy, 0xFFEB) or 133
            kc_sup_r = self._x11.XKeysymToKeycode(dpy, 0xFFEC) or 134

            keymap = (ctypes.c_char * 32)()
            focus_win = ctypes.c_ulong()
            revert = ctypes.c_int()
            r_ret = ctypes.c_ulong()
            c_ret = ctypes.c_ulong()
            rx = ctypes.c_int()
            ry = ctypes.c_int()
            wx = ctypes.c_int()
            wy = ctypes.c_int()
            mask = ctypes.c_uint()

            # Allow 200ms grace for user to release the trigger hotkey/click
            if stop_event.wait(0.2):
                return

            self._x11.XQueryKeymap(dpy, keymap)
            self._x11.XGetInputFocus(dpy, ctypes.byref(focus_win), ctypes.byref(revert))
            self._x11.XQueryPointer(
                dpy, root, ctypes.byref(r_ret), ctypes.byref(c_ret),
                ctypes.byref(rx), ctypes.byref(ry), ctypes.byref(wx), ctypes.byref(wy),
                ctypes.byref(mask),
            )
            initial_focus = focus_win.value
            was_bs = self._is_key_down(keymap, kc_bs)
            was_btn = bool(mask.value & 0x700)
            was_super = self._is_key_down(keymap, kc_sup_l) or self._is_key_down(keymap, kc_sup_r)

            while not stop_event.wait(0.035):
                self._x11.XQueryKeymap(dpy, keymap)
                is_bs = self._is_key_down(keymap, kc_bs)
                if is_bs and not was_bs:
                    on_abort("backspace")
                    break
                was_bs = is_bs

                if not watch_focus_move:
                    continue

                is_super = self._is_key_down(keymap, kc_sup_l) or self._is_key_down(keymap, kc_sup_r)
                is_alt = self._is_key_down(keymap, kc_alt_l) or self._is_key_down(keymap, kc_alt_r)
                is_alt_tab = is_alt and self._is_key_down(keymap, kc_tab)
                if (is_super and not was_super) or is_alt_tab:
                    on_abort("window-switch")
                    break
                was_super = is_super

                self._x11.XGetInputFocus(dpy, ctypes.byref(focus_win), ctypes.byref(revert))
                if initial_focus and focus_win.value != initial_focus:
                    on_abort("focus-changed")
                    break

                self._x11.XQueryPointer(
                    dpy, root, ctypes.byref(r_ret), ctypes.byref(c_ret),
                    ctypes.byref(rx), ctypes.byref(ry), ctypes.byref(wx), ctypes.byref(wy),
                    ctypes.byref(mask),
                )
                is_btn = bool(mask.value & 0x700)
                if is_btn and not was_btn:
                    on_abort("clicked-away")
                    break
                was_btn = is_btn
        finally:
            self._x11.XCloseDisplay(dpy)


def send_ipc_command(cmd: str) -> bool:
    """Send a control command to an already-running Subh Whisper instance."""
    if not SOCKET_PATH.exists():
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(1.5)
            sock.connect(str(SOCKET_PATH))
            sock.sendall(cmd.encode("utf-8"))
        return True
    except OSError:
        SOCKET_PATH.unlink(missing_ok=True)
        return False


def _longest_common_prefix_len(a: list[str], b: list[str]) -> int:
    limit = min(len(a), len(b))
    i = 0
    while i < limit and a[i] == b[i]:
        i += 1
    return i


class WhisperFlowApp:
    """Coordinates top-bar tray, floating UI, direct typing, and CPU-light streaming."""

    def __init__(self, start_action: str = "tray") -> None:
        self.cfg: AppConfig = load_config()
        self.state: str = "idle"
        self._active_mode: str = "direct"  # "direct" (blue, no UI) or "ui" (deep red, UI only)
        self.recorder = AudioRecorder()
        self.engine = WhisperEngine()
        self.focus_watcher = InputFocusWatcher()
        self._sock_server: socket.socket | None = None
        self._stop_ipc = threading.Event()
        self._live_stop = threading.Event()
        self._abort_typing = threading.Event()
        self._live_thread: threading.Thread | None = None
        self._decode_lock = threading.Lock()

        # Live streaming session state
        self._offset_samples = 0
        self._committed_prefix_words: list[str] = []
        self._committed_tail_count = 0
        self._prev_tail_words: list[str] = []
        self._typed_word_count = 0

        self.window = WhisperFlowWindow(
            get_config=lambda: self.cfg,
            on_toggle=self.toggle_ui_dictation,
            on_cancel_recording=self.cancel_recording,
            on_change_model=self.set_model,
            on_change_language=self.set_language,
            on_toggle_live_type=self.toggle_live_type,
            on_open_hotkey=self.open_hotkey_dialog,
        )
        self.typer = WaylandTyper(
            get_restore_token=lambda: self.cfg.portal_restore_token,
            save_restore_token=self._save_portal_token,
            copy_to_clipboard=self.window.copy_text,
        )
        self.tray = TopBarTray(
            get_config=lambda: self.cfg,
            get_state=lambda: self.state,
            get_mode=lambda: self._active_mode,
            on_toggle_direct=self.toggle_direct_dictation,
            on_toggle_ui=self.toggle_ui_dictation,
            on_show_window=lambda: self.window.show_panel(steal_focus=False),
            on_select_model=self.set_model,
            on_select_language=self.set_language,
            on_open_hotkey_dialog=self.open_hotkey_dialog,
            on_toggle_live_type=self.toggle_live_type,
            on_toggle_auto_copy=self.toggle_auto_copy,
            on_copy_last=self.copy_last_transcript,
            on_quit=self.quit,
        )
        self._start_action = start_action

    def _save_portal_token(self, token: str) -> None:
        self.cfg.portal_restore_token = token
        save_config(self.cfg)

    def run(self) -> None:
        self._start_ipc_server()
        self.tray.start()
        apply_gnome_hotkey(self.cfg.hotkey)
        apply_gnome_ui_hotkey(self.cfg.ui_hotkey)
        threading.Thread(target=self._preload_live_model, daemon=True).start()

        if self._start_action == "toggle":
            GLib.idle_add(self.toggle_direct_dictation)
        elif self._start_action == "toggle-ui":
            GLib.idle_add(self.toggle_ui_dictation)
        elif self._start_action == "show":
            GLib.idle_add(lambda: self.window.show_panel(steal_focus=False))

        try:
            gi.require_version("GLibUnix", "2.0")
            from gi.repository import GLibUnix

            GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, self._on_sig)
            GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self._on_sig)
        except Exception:
            signal.signal(signal.SIGINT, lambda *_: GLib.idle_add(self.quit))
            signal.signal(signal.SIGTERM, lambda *_: GLib.idle_add(self.quit))
        Gtk.main()

    def _preload_live_model(self) -> None:
        try:
            self.engine.get_model(self._live_model_name())
            if self.cfg.live_type and self.cfg.portal_restore_token:
                self.typer.ensure_session(timeout_sec=3.0)
        except Exception:
            pass

    def _live_model_name(self) -> str:
        """Keep CPU light: use 'base' if selected, otherwise 'tiny' (~1.1s per pass)."""
        return "base" if self.cfg.model == "base" else "tiny"

    def _on_sig(self) -> bool:
        self.quit()
        return False

    def _start_ipc_server(self) -> None:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        SOCKET_PATH.unlink(missing_ok=True)
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(SOCKET_PATH))
        srv.listen(5)
        srv.settimeout(0.5)
        self._sock_server = srv

        def loop() -> None:
            while not self._stop_ipc.is_set():
                try:
                    conn, _ = srv.accept()
                except TimeoutError:
                    continue
                except OSError:
                    break
                with conn:
                    data = conn.recv(128).decode("utf-8", errors="ignore").strip()
                    if data == "toggle":
                        GLib.idle_add(self.toggle_direct_dictation)
                    elif data == "toggle-ui":
                        GLib.idle_add(self.toggle_ui_dictation)
                    elif data == "show":
                        GLib.idle_add(lambda: self.window.show_panel(steal_focus=False))
                    elif data == "quit":
                        GLib.idle_add(self.quit)

        threading.Thread(target=loop, daemon=True).start()

    def _clear_session_buffers(self) -> None:
        self._offset_samples = 0
        self._committed_prefix_words.clear()
        self._committed_tail_count = 0
        self._prev_tail_words.clear()
        self._typed_word_count = 0

    def _set_state(self, new_state: str, status_text: str | None = None) -> None:
        self.state = new_state
        if self._active_mode == "ui":
            self.window.set_state(new_state, status_text)
        self.tray.refresh()

    def toggle_direct_dictation(self) -> None:
        """Hotkey 1 (Ctrl+Alt+W): blue top-bar icon, no UI, types live at active cursor."""
        if self.state == "transcribing":
            return
        if self.state == "recording":
            self._stop_and_transcribe()
            return
        self._start_recording(mode="direct")

    def toggle_ui_dictation(self) -> None:
        """Hotkey 2 (Ctrl+Alt+U): deep red top-bar icon, writes only inside Subh Whisper UI."""
        if self.state == "transcribing":
            self.window.show_panel(steal_focus=False)
            return
        if self.state == "recording":
            self._stop_and_transcribe()
            return
        self._start_recording(mode="ui")

    def _start_recording(self, mode: str) -> None:
        self._active_mode = mode
        self._clear_session_buffers()
        self._abort_typing.clear()

        try:
            self.recorder.start()
        except Exception as exc:
            if mode == "ui":
                self.window.show_panel(steal_focus=False)
                self.window.set_error(f"Mic error: {exc}")
            return

        if mode == "direct" and self.cfg.live_type and not self.typer.is_ready:
            threading.Thread(target=self.typer.ensure_session, daemon=True).start()

        if mode == "ui":
            self.window.set_live_text("", "", 0.0)
            self.window.show_panel(steal_focus=False)

        self._set_state("recording")
        self._live_stop.clear()
        self._live_thread = threading.Thread(target=self._live_loop, daemon=True)
        self._live_thread.start()
        threading.Thread(
            target=self.focus_watcher.watch,
            args=(self._live_stop, mode == "direct", self._on_abort_trigger),
            daemon=True,
        ).start()

    def _on_abort_trigger(self, _reason: str = "abort") -> None:
        """Immediately halt typing, stop recording, and clear buffers on Backspace or cursor move."""
        if self._abort_typing.is_set():
            return
        self._abort_typing.set()
        self._live_stop.set()
        GLib.idle_add(self._finish_backspace_abort)

    def _finish_backspace_abort(self) -> bool:
        self.recorder.stop()
        self._clear_session_buffers()
        self.state = "idle"
        if self._active_mode == "ui":
            self.window.set_live_text("", "", 0.0)
            self.window.set_state("idle", "Stopped & cleared")
        self.tray.refresh()
        return False

    def _emit_typed_words(self, words: list[str]) -> None:
        if not words or self._abort_typing.is_set():
            return
        if self._active_mode == "direct" and self.cfg.live_type:
            prefix = " " if self._typed_word_count > 0 else ""
            chunk = prefix + " ".join(words)
            if self.typer.type_text(chunk, abort_event=self._abort_typing):
                self._typed_word_count += len(words)

    def _live_loop(self) -> None:
        """Lightweight CPU streaming (~1.4s interval, RMS silence gate, 6.5s sliding window)."""
        last_samples = 0
        live_model = self._live_model_name()
        lang = self.cfg.language

        try:
            self.engine.get_model(live_model)
        except Exception:
            return

        while not self._live_stop.is_set() and not self._abort_typing.is_set():
            self._live_stop.wait(1.4)
            if self._live_stop.is_set() or self._abort_typing.is_set():
                break

            total_samples = self.recorder.sample_count()
            if total_samples - last_samples < int(SAMPLE_RATE * 0.6):
                continue

            audio = self.recorder.snapshot_audio()
            new_slice = audio[last_samples:]
            last_samples = total_samples

            if new_slice.size == 0 or float(np.sqrt(np.mean(new_slice * new_slice))) < 0.004:
                continue

            tail = audio[self._offset_samples :]
            if tail.size < SAMPLE_RATE // 2:
                continue

            with self._decode_lock:
                if self._live_stop.is_set() or self._abort_typing.is_set():
                    break
                try:
                    res = self.engine.transcribe_array(tail, live_model, lang, beam_size=1)
                except Exception:
                    continue

            if self._live_stop.is_set() or self._abort_typing.is_set():
                break

            curr_words = res.text.split()
            lcp = _longest_common_prefix_len(self._prev_tail_words, curr_words)
            stable_count = max(self._committed_tail_count, max(0, lcp - 1))
            if stable_count > self._committed_tail_count:
                new_words = curr_words[self._committed_tail_count : stable_count]
                self._emit_typed_words(new_words)
                self._committed_tail_count = stable_count

            self._prev_tail_words = curr_words
            if self._active_mode == "ui":
                full_text = " ".join(self._committed_prefix_words + curr_words).strip()
                GLib.idle_add(self.window.set_live_text, full_text, res.language, res.probability)

            if tail.size > int(6.5 * SAMPLE_RATE) and len(res.segments) >= 2:
                cut_seg = res.segments[-2]
                cut_words = " ".join(s.text for s in res.segments[:-1]).split()
                if len(cut_words) <= self._committed_tail_count:
                    self._committed_prefix_words.extend(cut_words)
                    self._committed_tail_count -= len(cut_words)
                    self._prev_tail_words = curr_words[len(cut_words) :]
                    self._offset_samples += int(cut_seg.end * SAMPLE_RATE)

    def cancel_recording(self) -> None:
        if self.state == "recording":
            self._on_abort_trigger("cancel")

    def _stop_and_transcribe(self) -> None:
        if self._abort_typing.is_set():
            return
        self._live_stop.set()
        audio = self.recorder.stop()
        live_model = self._live_model_name()
        lang = self.cfg.language
        self._set_state("transcribing", "Finalizing...")

        def worker() -> None:
            if self._live_thread is not None:
                self._live_thread.join(timeout=3.0)
            if self._abort_typing.is_set():
                return
            with self._decode_lock:
                if self._abort_typing.is_set():
                    return
                try:
                    tail = audio[self._offset_samples :]
                    res = self.engine.transcribe_array(tail, live_model, lang, beam_size=3)
                    if self._abort_typing.is_set():
                        return
                    tail_words = res.text.split()
                    if len(tail_words) > self._committed_tail_count:
                        remaining = tail_words[self._committed_tail_count :]
                        self._emit_typed_words(remaining)
                    full_text = " ".join(self._committed_prefix_words + tail_words).strip()
                    GLib.idle_add(
                        self._on_transcription_done,
                        full_text,
                        res.language,
                        res.probability,
                    )
                except Exception as exc:
                    GLib.idle_add(self._on_transcription_error, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_transcription_done(self, text: str, language: str, probability: float) -> bool:
        if self._abort_typing.is_set():
            self.state = "idle"
            self.tray.refresh()
            return False
        self.state = "idle"
        if not text:
            if self._active_mode == "ui":
                self.window.set_result("", language, probability, copied=False)
                self.window.set_state("idle", "No speech detected")
            self.tray.refresh()
            return False

        self.cfg.last_transcript = text
        save_config(self.cfg)
        copied = False
        if self.cfg.auto_copy:
            self.window.copy_text(text)
            copied = True
        if self._active_mode == "ui":
            self.window.set_result(text, language, probability, copied=copied)
        self.tray.refresh()
        return False

    def _on_transcription_error(self, message: str) -> bool:
        self.state = "idle"
        if self._active_mode == "ui":
            self.window.set_error(message)
        self.tray.refresh()
        return False

    def set_model(self, model_name: str) -> None:
        self.cfg.model = model_name
        save_config(self.cfg)
        self.window.sync_from_config()
        self.tray.refresh()

    def set_language(self, lang_code: str) -> None:
        self.cfg.language = lang_code
        save_config(self.cfg)
        self.window.sync_from_config()
        self.tray.refresh()

    def toggle_live_type(self) -> None:
        self.cfg.live_type = not self.cfg.live_type
        save_config(self.cfg)
        if self.cfg.live_type and not self.typer.is_ready:
            threading.Thread(target=self.typer.ensure_session, daemon=True).start()
        self.window.sync_from_config()
        self.tray.refresh()

    def toggle_auto_copy(self) -> None:
        self.cfg.auto_copy = not self.cfg.auto_copy
        save_config(self.cfg)
        self.tray.refresh()

    def copy_last_transcript(self) -> None:
        if self.cfg.last_transcript:
            self.window.copy_text(self.cfg.last_transcript)

    def open_hotkey_dialog(self) -> None:
        self.window.show_panel(steal_focus=True)
        dialog = HotkeyDialog(self.window, self.cfg.hotkey, self.cfg.ui_hotkey)
        resp = dialog.run()
        direct_accel = dialog.direct_accel
        ui_accel = dialog.ui_accel
        dialog.destroy()
        if resp == Gtk.ResponseType.OK:
            ok1, msg1 = apply_gnome_hotkey(direct_accel)
            ok2, msg2 = apply_gnome_ui_hotkey(ui_accel)
            if ok1 and ok2:
                self.cfg.hotkey = direct_accel
                self.cfg.ui_hotkey = ui_accel
                save_config(self.cfg)
                self.window.sync_from_config()
                self.tray.refresh()
                self.window.set_state(
                    "idle",
                    f"Direct: {format_hotkey_label(direct_accel)} | UI: {format_hotkey_label(ui_accel)}",
                )
            else:
                self.window.set_error(msg1 if not ok1 else msg2)

    def quit(self) -> None:
        self._abort_typing.set()
        self._live_stop.set()
        self._stop_ipc.set()
        if self._sock_server:
            try:
                self._sock_server.close()
            except OSError:
                pass
        SOCKET_PATH.unlink(missing_ok=True)
        if self.recorder.is_recording:
            self.recorder.stop()
        self.tray.stop()
        Gtk.main_quit()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Subh Whisper for Ubuntu")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--toggle", action="store_true", help="Toggle silent direct typing at cursor")
    group.add_argument("--toggle-ui", action="store_true", help="Toggle floating UI dictation")
    group.add_argument("--show", action="store_true", help="Show floating Subh Whisper UI")
    group.add_argument("--quit", action="store_true", help="Stop running daemon")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.quit:
        send_ipc_command("quit")
        return
    if args.toggle:
        if send_ipc_command("toggle"):
            return
        WhisperFlowApp(start_action="toggle").run()
        return
    if args.toggle_ui:
        if send_ipc_command("toggle-ui"):
            return
        WhisperFlowApp(start_action="toggle-ui").run()
        return
    if args.show:
        if send_ipc_command("show"):
            return
        WhisperFlowApp(start_action="show").run()
        return

    if send_ipc_command("show"):
        return
    WhisperFlowApp(start_action="tray").run()


if __name__ == "__main__":
    main()

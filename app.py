"""Main entrypoint, Win32 global hotkeys, focus watcher, and live streaming for Windows."""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wintypes
import socket
import sys
import threading

import numpy as np
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from config import (
    CACHE_DIR,
    PORT_FILE,
    AppConfig,
    format_hotkey_label,
    load_config,
    parse_win32_hotkey,
    resource_path,
    save_config,
)
from recorder import SAMPLE_RATE, AudioRecorder, WhisperEngine
from tray import WindowsTray
from typer import WindowsTyper
from ui import HotkeyDialog, UiBridge, WhisperFlowWindow

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
HOTKEY_DIRECT_ID = 1
HOTKEY_UI_ID = 2

VK_BACK = 0x08
VK_TAB = 0x09
VK_MENU = 0x12
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_LBUTTON = 0x01
VK_RBUTTON = 0x02
VK_MBUTTON = 0x04


class WinInputFocusWatcher:
    """Polls Win32 foreground window, mouse clicks, and Backspace during active dictation."""

    def __init__(self) -> None:
        self._user32 = ctypes.windll.user32 if sys.platform == "win32" else None

    def _is_down(self, vk: int) -> bool:
        assert self._user32 is not None
        return bool(self._user32.GetAsyncKeyState(vk) & 0x8000)

    def watch(
        self,
        stop_event: threading.Event,
        watch_focus_move: bool,
        on_abort,
    ) -> None:
        if self._user32 is None:
            return
        if stop_event.wait(0.2):
            return

        initial_hwnd = self._user32.GetForegroundWindow()
        was_bs = self._is_down(VK_BACK)
        was_btn = (
            self._is_down(VK_LBUTTON)
            or self._is_down(VK_RBUTTON)
            or self._is_down(VK_MBUTTON)
        )
        was_win = self._is_down(VK_LWIN) or self._is_down(VK_RWIN)

        while not stop_event.wait(0.035):
            is_bs = self._is_down(VK_BACK)
            if is_bs and not was_bs:
                on_abort("backspace")
                break
            was_bs = is_bs

            if not watch_focus_move:
                continue

            is_win = self._is_down(VK_LWIN) or self._is_down(VK_RWIN)
            is_alt_tab = self._is_down(VK_MENU) and self._is_down(VK_TAB)
            if (is_win and not was_win) or is_alt_tab:
                on_abort("window-switch")
                break
            was_win = is_win

            if initial_hwnd and self._user32.GetForegroundWindow() != initial_hwnd:
                on_abort("focus-changed")
                break

            is_btn = (
                self._is_down(VK_LBUTTON)
                or self._is_down(VK_RBUTTON)
                or self._is_down(VK_MBUTTON)
            )
            if is_btn and not was_btn:
                on_abort("clicked-away")
                break
            was_btn = is_btn


class WinHotkeyManager:
    """Registers and listens for global Win32 RegisterHotKey events on a message thread."""

    def __init__(self, on_direct, on_ui) -> None:
        self._user32 = ctypes.windll.user32 if sys.platform == "win32" else None
        self._kernel32 = ctypes.windll.kernel32 if sys.platform == "win32" else None
        self._on_direct = on_direct
        self._on_ui = on_ui
        self._thread: threading.Thread | None = None
        self._thread_id: int = 0
        self._direct_accel: str = ""
        self._ui_accel: str = ""

    def start(self, direct_accel: str, ui_accel: str) -> None:
        self.stop()
        if self._user32 is None or self._kernel32 is None:
            return
        self._direct_accel = direct_accel
        self._ui_accel = ui_accel
        ready = threading.Event()
        self._thread = threading.Thread(
            target=self._loop, args=(ready,), daemon=True
        )
        self._thread.start()
        ready.wait(timeout=2.0)

    def _loop(self, ready: threading.Event) -> None:
        assert self._user32 is not None and self._kernel32 is not None
        self._thread_id = self._kernel32.GetCurrentThreadId()

        msg = wintypes.MSG()
        # Ensure message queue exists before returning
        self._user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)

        d_parsed = parse_win32_hotkey(self._direct_accel)
        u_parsed = parse_win32_hotkey(self._ui_accel)
        if d_parsed:
            self._user32.RegisterHotKey(None, HOTKEY_DIRECT_ID, d_parsed[0], d_parsed[1])
        if u_parsed:
            self._user32.RegisterHotKey(None, HOTKEY_UI_ID, u_parsed[0], u_parsed[1])
        ready.set()

        while self._user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                if msg.wParam == HOTKEY_DIRECT_ID:
                    self._on_direct()
                elif msg.wParam == HOTKEY_UI_ID:
                    self._on_ui()

        self._user32.UnregisterHotKey(None, HOTKEY_DIRECT_ID)
        self._user32.UnregisterHotKey(None, HOTKEY_UI_ID)

    def stop(self) -> None:
        if self._user32 is not None and self._thread_id:
            self._user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            if self._thread is not None:
                self._thread.join(timeout=1.5)
            self._thread_id = 0
            self._thread = None


def send_ipc_command(cmd: str) -> bool:
    """Send a command to an already-running Subh Whisper instance over localhost."""
    if not PORT_FILE.exists():
        return False
    try:
        port = int(PORT_FILE.read_text(encoding="utf-8").strip())
        with socket.create_connection(("127.0.0.1", port), timeout=1.0) as sock:
            sock.sendall(cmd.encode("utf-8"))
        return True
    except (OSError, ValueError):
        PORT_FILE.unlink(missing_ok=True)
        return False


def _longest_common_prefix_len(a: list[str], b: list[str]) -> int:
    limit = min(len(a), len(b))
    i = 0
    while i < limit and a[i] == b[i]:
        i += 1
    return i


class SubhWhisperWindowsApp:
    """Coordinates Windows tray, PySide6 Antigravity UI, Win32 hotkeys, and live typing."""

    def __init__(self, qt_app: QApplication, start_action: str = "tray") -> None:
        self.qt_app = qt_app
        self.cfg: AppConfig = load_config()
        self.state: str = "idle"
        self._active_mode: str = "direct"
        self.bridge = UiBridge()
        self.recorder = AudioRecorder()
        self.engine = WhisperEngine()
        self.typer = WindowsTyper()
        self.focus_watcher = WinInputFocusWatcher()

        self._ipc_srv: socket.socket | None = None
        self._stop_ipc = threading.Event()
        self._live_stop = threading.Event()
        self._abort_typing = threading.Event()
        self._live_thread: threading.Thread | None = None
        self._decode_lock = threading.Lock()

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
        self.tray = WindowsTray(
            get_config=lambda: self.cfg,
            get_state=lambda: self.state,
            get_mode=lambda: self._active_mode,
            on_toggle_direct=lambda: self.bridge.invoke(self.toggle_direct_dictation),
            on_toggle_ui=lambda: self.bridge.invoke(self.toggle_ui_dictation),
            on_show_window=lambda: self.bridge.invoke(
                lambda: self.window.show_panel(steal_focus=False)
            ),
            on_select_model=lambda m: self.bridge.invoke(lambda: self.set_model(m)),
            on_select_language=lambda l: self.bridge.invoke(lambda: self.set_language(l)),
            on_open_hotkey_dialog=lambda: self.bridge.invoke(self.open_hotkey_dialog),
            on_toggle_live_type=lambda: self.bridge.invoke(self.toggle_live_type),
            on_toggle_auto_copy=lambda: self.bridge.invoke(self.toggle_auto_copy),
            on_copy_last=lambda: self.bridge.invoke(self.copy_last_transcript),
            on_quit=lambda: self.bridge.invoke(self.quit),
        )
        self.hotkeys = WinHotkeyManager(
            on_direct=lambda: self.bridge.invoke(self.toggle_direct_dictation),
            on_ui=lambda: self.bridge.invoke(self.toggle_ui_dictation),
        )
        self._start_action = start_action

    def run(self) -> int:
        self._start_ipc_server()
        self.tray.start()
        self.hotkeys.start(self.cfg.hotkey, self.cfg.ui_hotkey)
        threading.Thread(target=self._preload_live_model, daemon=True).start()

        if self._start_action == "toggle":
            self.bridge.invoke(self.toggle_direct_dictation)
        elif self._start_action == "toggle-ui":
            self.bridge.invoke(self.toggle_ui_dictation)
        elif self._start_action == "show":
            self.bridge.invoke(lambda: self.window.show_panel(steal_focus=False))

        return self.qt_app.exec()

    def _preload_live_model(self) -> None:
        try:
            self.engine.get_model(self._live_model_name())
        except Exception:
            pass

    def _live_model_name(self) -> str:
        if self.engine.has_cuda:
            return self.cfg.model
        return "base" if self.cfg.model == "base" else "tiny"

    def _start_ipc_server(self) -> None:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(5)
        srv.settimeout(0.5)
        port = srv.getsockname()[1]
        PORT_FILE.write_text(str(port), encoding="utf-8")
        self._ipc_srv = srv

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
                        self.bridge.invoke(self.toggle_direct_dictation)
                    elif data == "toggle-ui":
                        self.bridge.invoke(self.toggle_ui_dictation)
                    elif data == "show":
                        self.bridge.invoke(lambda: self.window.show_panel(steal_focus=False))
                    elif data == "quit":
                        self.bridge.invoke(self.quit)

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
        """Hotkey 1 (Ctrl+Alt+W): blue tray icon, no UI, live-types at cursor via SendInput."""
        if self.state == "transcribing":
            return
        if self.state == "recording":
            self._stop_and_transcribe()
            return
        self._start_recording(mode="direct")

    def toggle_ui_dictation(self) -> None:
        """Hotkey 2 (Ctrl+Alt+U): deep red tray icon, streams only inside Subh Whisper UI."""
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
        if self._abort_typing.is_set():
            return
        self._abort_typing.set()
        self._live_stop.set()
        self.bridge.invoke(self._finish_abort)

    def _finish_abort(self) -> None:
        self.recorder.stop()
        self._clear_session_buffers()
        self.state = "idle"
        if self._active_mode == "ui":
            self.window.set_live_text("", "", 0.0)
            self.window.set_state("idle", "Stopped & cleared")
        self.tray.refresh()

    def _emit_typed_words(self, words: list[str]) -> None:
        if not words or self._abort_typing.is_set():
            return
        if self._active_mode == "direct" and self.cfg.live_type:
            prefix = " " if self._typed_word_count > 0 else ""
            chunk = prefix + " ".join(words)
            if self.typer.type_text(chunk, abort_event=self._abort_typing):
                self._typed_word_count += len(words)

    def _live_loop(self) -> None:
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
                self.bridge.invoke(
                    lambda ft=full_text, lg=res.language, pb=res.probability: self.window.set_live_text(
                        ft, lg, pb
                    )
                )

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
                    self.bridge.invoke(
                        lambda ft=full_text, lg=res.language, pb=res.probability: self._on_transcription_done(
                            ft, lg, pb
                        )
                    )
                except Exception as exc:
                    self.bridge.invoke(lambda msg=str(exc): self._on_transcription_error(msg))

        threading.Thread(target=worker, daemon=True).start()

    def _on_transcription_done(self, text: str, language: str, probability: float) -> None:
        if self._abort_typing.is_set():
            self.state = "idle"
            self.tray.refresh()
            return
        self.state = "idle"
        if not text:
            if self._active_mode == "ui":
                self.window.set_result("", language, probability, copied=False)
                self.window.set_state("idle", "No speech detected")
            self.tray.refresh()
            return

        self.cfg.last_transcript = text
        save_config(self.cfg)
        copied = False
        if self.cfg.auto_copy:
            self.window.copy_text(text)
            copied = True
        if self._active_mode == "ui":
            self.window.set_result(text, language, probability, copied=copied)
        self.tray.refresh()

    def _on_transcription_error(self, message: str) -> None:
        self.state = "idle"
        if self._active_mode == "ui":
            self.window.set_error(message)
        self.tray.refresh()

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
        if dialog.exec():
            direct_accel = dialog.direct_accel
            ui_accel = dialog.ui_accel
            if parse_win32_hotkey(direct_accel) and parse_win32_hotkey(ui_accel):
                self.cfg.hotkey = direct_accel
                self.cfg.ui_hotkey = ui_accel
                save_config(self.cfg)
                self.hotkeys.start(direct_accel, ui_accel)
                self.window.sync_from_config()
                self.tray.refresh()
                self.window.set_state(
                    "idle",
                    f"Direct: {format_hotkey_label(direct_accel)} | UI: {format_hotkey_label(ui_accel)}",
                )
            else:
                self.window.set_error("Unsupported hotkey combination.")

    def quit(self) -> None:
        self._abort_typing.set()
        self._live_stop.set()
        self._stop_ipc.set()
        self.hotkeys.stop()
        if self._ipc_srv:
            try:
                self._ipc_srv.close()
            except OSError:
                pass
        PORT_FILE.unlink(missing_ok=True)
        if self.recorder.is_recording:
            self.recorder.stop()
        self.tray.stop()
        self.qt_app.quit()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Subh Whisper for Windows")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--toggle", action="store_true", help="Toggle silent direct typing at cursor")
    group.add_argument("--toggle-ui", action="store_true", help="Toggle floating UI dictation")
    group.add_argument("--show", action="store_true", help="Show floating Subh Whisper UI")
    group.add_argument("--quit", action="store_true", help="Stop running instance")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.quit:
        send_ipc_command("quit")
        return
    if args.toggle and send_ipc_command("toggle"):
        return
    if args.toggle_ui and send_ipc_command("toggle-ui"):
        return
    if args.show and send_ipc_command("show"):
        return
    if not (args.toggle or args.toggle_ui or args.show) and send_ipc_command("show"):
        return

    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("Subh Whisper")
    qt_app.setQuitOnLastWindowClosed(False)

    ico = resource_path("icons", "subh-whisper.ico")
    if ico.exists():
        qt_app.setWindowIcon(QIcon(str(ico)))

    start_action = (
        "toggle"
        if args.toggle
        else "toggle-ui"
        if args.toggle_ui
        else "show"
        if args.show
        else "tray"
    )
    sys.exit(SubhWhisperWindowsApp(qt_app, start_action=start_action).run())


if __name__ == "__main__":
    main()

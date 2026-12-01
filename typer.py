"""Universal keyboard typing on Ubuntu GNOME Wayland via XDG RemoteDesktop Portal."""

from __future__ import annotations

import threading
import time
import uuid
from typing import Callable, Optional

from gi.repository import Gio, GLib

PORTAL_BUS = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
REMOTE_IFACE = "org.freedesktop.portal.RemoteDesktop"
REQUEST_IFACE = "org.freedesktop.portal.Request"

KEY_LEFTCTRL = 29
KEY_V = 47
XK_RETURN = 0xFF0D
XK_TAB = 0xFF09


class WaylandTyper:
    """Types text into whichever window/chat box currently has focus."""

    def __init__(
        self,
        get_restore_token: Callable[[], str],
        save_restore_token: Callable[[str], None],
        copy_to_clipboard: Callable[[str], None],
    ) -> None:
        self._get_restore_token = get_restore_token
        self._save_restore_token = save_restore_token
        self._copy_to_clipboard = copy_to_clipboard
        self._bus: Optional[Gio.DBusConnection] = None
        self._session_handle: Optional[str] = None
        self._lock = threading.Lock()
        self._authorizing = False

    @property
    def is_ready(self) -> bool:
        return self._session_handle is not None

    def ensure_session(self, timeout_sec: float = 25.0) -> bool:
        """Open (or reuse) a persistent keyboard-only RemoteDesktop portal session."""
        with self._lock:
            if self._session_handle is not None:
                return True
            if self._authorizing:
                return False
            self._authorizing = True

        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            self._bus = bus
            sender = bus.get_unique_name()[1:].replace(".", "_")

            # 1. CreateSession
            tok1 = f"wf_{uuid.uuid4().hex[:10]}"
            stok = f"wfs_{uuid.uuid4().hex[:10]}"
            code, res1 = self._portal_call_and_wait(
                bus,
                sender,
                tok1,
                "CreateSession",
                GLib.Variant(
                    "(a{sv})",
                    (
                        {
                            "handle_token": GLib.Variant("s", tok1),
                            "session_handle_token": GLib.Variant("s", stok),
                        },
                    ),
                ),
                timeout_sec=5.0,
            )
            if code != 0 or "session_handle" not in res1:
                return False
            session_handle = str(res1["session_handle"])

            # 2. SelectDevices (Keyboard only = 1, persist_mode = 2)
            tok2 = f"wf_{uuid.uuid4().hex[:10]}"
            opts2: dict[str, GLib.Variant] = {
                "handle_token": GLib.Variant("s", tok2),
                "types": GLib.Variant("u", 1),
                "persist_mode": GLib.Variant("u", 2),
            }
            saved_token = self._get_restore_token().strip()
            if saved_token:
                opts2["restore_token"] = GLib.Variant("s", saved_token)

            code, _res2 = self._portal_call_and_wait(
                bus,
                sender,
                tok2,
                "SelectDevices",
                GLib.Variant("(oa{sv})", (session_handle, opts2)),
                timeout_sec=5.0,
            )
            if code != 0:
                return False

            # 3. Start (shows GNOME allow dialog once if no valid restore_token)
            tok3 = f"wf_{uuid.uuid4().hex[:10]}"
            code, res3 = self._portal_call_and_wait(
                bus,
                sender,
                tok3,
                "Start",
                GLib.Variant(
                    "(osa{sv})",
                    (session_handle, "", {"handle_token": GLib.Variant("s", tok3)}),
                ),
                timeout_sec=timeout_sec,
            )
            if code != 0:
                return False

            new_token = res3.get("restore_token")
            if isinstance(new_token, str) and new_token:
                self._save_restore_token(new_token)

            self._session_handle = session_handle
            return True
        except Exception:
            self._session_handle = None
            return False
        finally:
            self._authorizing = False

    def _portal_call_and_wait(
        self,
        bus: Gio.DBusConnection,
        sender: str,
        handle_token: str,
        method: str,
        params: GLib.Variant,
        timeout_sec: float,
    ) -> tuple[int, dict[str, object]]:
        req_path = f"/org/freedesktop/portal/desktop/request/{sender}/{handle_token}"
        done = threading.Event()
        result_holder: list[tuple[int, dict[str, object]]] = [(-1, {})]

        def on_signal(
            _conn: Gio.DBusConnection,
            _sender_name: str,
            _object_path: str,
            _iface: str,
            _sig_name: str,
            parameters: GLib.Variant,
        ) -> None:
            resp_code, results = parameters.unpack()
            result_holder[0] = (int(resp_code), dict(results))
            done.set()

        sub_id = bus.signal_subscribe(
            PORTAL_BUS,
            REQUEST_IFACE,
            "Response",
            req_path,
            None,
            Gio.DBusSignalFlags.NO_MATCH_RULE,
            on_signal,
        )
        try:
            bus.call_sync(
                PORTAL_BUS,
                PORTAL_PATH,
                REMOTE_IFACE,
                method,
                params,
                None,
                Gio.DBusCallFlags.NONE,
                -1,
                None,
            )
            done.wait(timeout=timeout_sec)
        finally:
            bus.signal_unsubscribe(sub_id)
        return result_holder[0]

    def type_text(
        self, text: str, abort_event: Optional[threading.Event] = None
    ) -> bool:
        """Type or paste text into the currently focused application window."""
        if not text:
            return True
        if abort_event is not None and abort_event.is_set():
            return False
        if not self.ensure_session():
            return False

        assert self._bus is not None and self._session_handle is not None
        try:
            if all(0x20 <= ord(ch) <= 0x7E or ch in ("\n", "\t") for ch in text):
                for ch in text:
                    if abort_event is not None and abort_event.is_set():
                        return False
                    if ch == "\n":
                        keysym = XK_RETURN
                    elif ch == "\t":
                        keysym = XK_TAB
                    else:
                        keysym = ord(ch)
                    self._send_keysym(keysym)
                    time.sleep(0.004)
                return True

            # Unicode / non-ASCII (e.g. Hindi): use clipboard + Ctrl+V on main thread
            paste_done = threading.Event()

            def do_copy() -> bool:
                self._copy_to_clipboard(text)
                paste_done.set()
                return False

            GLib.idle_add(do_copy)
            paste_done.wait(timeout=1.0)
            time.sleep(0.05)
            self._send_ctrl_v()
            return True
        except Exception as exc:
            import sys

            print(f"[WaylandTyper] type_text failed: {exc}", file=sys.stderr, flush=True)
            self._session_handle = None
            return False

    def _send_keysym(self, keysym: int) -> None:
        assert self._bus is not None and self._session_handle is not None
        for state in (1, 0):
            self._bus.call_sync(
                PORTAL_BUS,
                PORTAL_PATH,
                REMOTE_IFACE,
                "NotifyKeyboardKeysym",
                GLib.Variant("(oa{sv}iu)", (self._session_handle, {}, keysym, state)),
                None,
                Gio.DBusCallFlags.NONE,
                -1,
                None,
            )

    def _send_ctrl_v(self) -> None:
        assert self._bus is not None and self._session_handle is not None
        seq = [
            (KEY_LEFTCTRL, 1),
            (KEY_V, 1),
            (KEY_V, 0),
            (KEY_LEFTCTRL, 0),
        ]
        for keycode, state in seq:
            self._bus.call_sync(
                PORTAL_BUS,
                PORTAL_PATH,
                REMOTE_IFACE,
                "NotifyKeyboardKeycode",
                GLib.Variant("(oa{sv}iu)", (self._session_handle, {}, keycode, state)),
                None,
                Gio.DBusCallFlags.NONE,
                -1,
                None,
            )
            time.sleep(0.01)

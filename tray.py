"""Native D-Bus StatusNotifierItem + DBusMenu tray indicator for Ubuntu GNOME."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from gi.repository import Gio, GLib

from config import LANGUAGE_OPTIONS, MODEL_OPTIONS, AppConfig, format_hotkey_label

ICONS_DIR = Path(__file__).resolve().parent / "icons"

SNI_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="WindowId" type="i" access="read"/>
    <property name="IconThemePath" type="s" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconPixmap" type="a(iiay)" access="read"/>
    <property name="OverlayIconName" type="s" access="read"/>
    <property name="OverlayIconPixmap" type="a(iiay)" access="read"/>
    <property name="AttentionIconName" type="s" access="read"/>
    <property name="AttentionIconPixmap" type="a(iiay)" access="read"/>
    <property name="AttentionMovieName" type="s" access="read"/>
    <method name="ContextMenu">
      <arg name="x" type="i" direction="in"/>
      <arg name="y" type="i" direction="in"/>
    </method>
    <method name="Activate">
      <arg name="x" type="i" direction="in"/>
      <arg name="y" type="i" direction="in"/>
    </method>
    <method name="ProvideXdgActivationToken">
      <arg name="token" type="s" direction="in"/>
    </method>
    <method name="SecondaryActivate">
      <arg name="x" type="i" direction="in"/>
      <arg name="y" type="i" direction="in"/>
    </method>
    <method name="XAyatanaSecondaryActivate">
      <arg name="timestamp" type="u" direction="in"/>
    </method>
    <method name="Scroll">
      <arg name="delta" type="i" direction="in"/>
      <arg name="orientation" type="s" direction="in"/>
    </method>
    <signal name="NewTitle"/>
    <signal name="NewIcon"/>
    <signal name="NewAttentionIcon"/>
    <signal name="NewOverlayIcon"/>
    <signal name="NewStatus">
      <arg name="status" type="s"/>
    </signal>
  </interface>
</node>
"""

DBUSMENU_XML = """
<node>
  <interface name="com.canonical.dbusmenu">
    <property name="Version" type="u" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
    <method name="GetLayout">
      <arg type="i" name="parentId" direction="in"/>
      <arg type="i" name="recursionDepth" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="u" name="revision" direction="out"/>
      <arg type="(ia{sv}av)" name="layout" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="a(ia{sv})" name="properties" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="name" direction="in"/>
      <arg type="v" name="value" direction="out"/>
    </method>
    <method name="Event">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="eventId" direction="in"/>
      <arg type="v" name="data" direction="in"/>
      <arg type="u" name="timestamp" direction="in"/>
    </method>
    <method name="EventGroup">
      <arg type="a(isvu)" name="events" direction="in"/>
      <arg type="ai" name="idErrors" direction="out"/>
    </method>
    <method name="AboutToShow">
      <arg type="i" name="id" direction="in"/>
      <arg type="b" name="needUpdate" direction="out"/>
    </method>
    <method name="AboutToShowGroup">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="ai" name="updatesNeeded" direction="out"/>
      <arg type="ai" name="idErrors" direction="out"/>
    </method>
    <signal name="ItemsPropertiesUpdated">
      <arg type="a(ia{sv})" name="updatedProps" direction="out"/>
      <arg type="a(ias)" name="removedProps" direction="out"/>
    </signal>
    <signal name="LayoutUpdated">
      <arg type="u" name="revision" direction="out"/>
      <arg type="i" name="parent" direction="out"/>
    </signal>
  </interface>
</node>
"""

SNI_PATH = "/StatusNotifierItem"
MENU_PATH = "/MenuBar"


class TopBarTray:
    """Exposes a StatusNotifierItem and DBusMenu in the Ubuntu GNOME top bar."""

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

        self._revision = 1
        self._bus: Gio.DBusConnection | None = None
        self._owner_id: int = 0
        self._reg_ids: list[int] = []
        self._watch_id: int = 0
        self._service_name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"

        self._sni_info = Gio.DBusNodeInfo.new_for_xml(SNI_XML)
        self._menu_info = Gio.DBusNodeInfo.new_for_xml(DBUSMENU_XML)
        self._callbacks: dict[int, Callable[[], None]] = {}

    def start(self) -> None:
        self._owner_id = Gio.bus_own_name(
            Gio.BusType.SESSION,
            self._service_name,
            Gio.BusNameOwnerFlags.NONE,
            self._on_bus_acquired,
            None,
            None,
        )

    def stop(self) -> None:
        if self._watch_id:
            Gio.bus_unwatch_name(self._watch_id)
            self._watch_id = 0
        if self._bus:
            for rid in self._reg_ids:
                self._bus.unregister_object(rid)
            self._reg_ids.clear()
        if self._owner_id:
            Gio.bus_unown_name(self._owner_id)
            self._owner_id = 0

    def refresh(self) -> None:
        """Notify GNOME top bar that the icon, title, or menu changed."""
        self._revision += 1
        if not self._bus:
            return
        self._bus.emit_signal(
            None, SNI_PATH, "org.kde.StatusNotifierItem", "NewIcon", None
        )
        self._bus.emit_signal(
            None, SNI_PATH, "org.kde.StatusNotifierItem", "NewTitle", None
        )
        self._bus.emit_signal(
            None,
            MENU_PATH,
            "com.canonical.dbusmenu",
            "LayoutUpdated",
            GLib.Variant("(ui)", (self._revision, 0)),
        )

    def _on_bus_acquired(self, conn: Gio.DBusConnection, _name: str) -> None:
        self._bus = conn
        self._reg_ids.append(
            conn.register_object(
                SNI_PATH,
                self._sni_info.interfaces[0],
                self._handle_sni_call,
                self._handle_sni_prop,
                None,
            )
        )
        self._reg_ids.append(
            conn.register_object(
                MENU_PATH,
                self._menu_info.interfaces[0],
                self._handle_menu_call,
                self._handle_menu_prop,
                None,
            )
        )
        self._watch_id = Gio.bus_watch_name_on_connection(
            conn,
            "org.kde.StatusNotifierWatcher",
            Gio.BusNameWatcherFlags.NONE,
            self._on_watcher_appeared,
            None,
        )

    def _on_watcher_appeared(
        self, conn: Gio.DBusConnection, _name: str, _owner: str
    ) -> None:
        conn.call(
            "org.kde.StatusNotifierWatcher",
            "/StatusNotifierWatcher",
            "org.kde.StatusNotifierWatcher",
            "RegisterStatusNotifierItem",
            GLib.Variant("(s)", (self._service_name,)),
            None,
            Gio.DBusCallFlags.NONE,
            -1,
            None,
            None,
        )

    def _icon_name(self) -> str:
        state = self._get_state()
        mode = self._get_mode()
        if state == "recording":
            if mode == "direct":
                return str(ICONS_DIR / "whisper-wave-direct.svg")
            return str(ICONS_DIR / "whisper-wave-ui.svg")
        if state == "transcribing":
            if mode == "direct":
                return str(ICONS_DIR / "whisper-wave-direct.svg")
            return str(ICONS_DIR / "whisper-wave-ui.svg")
        return str(ICONS_DIR / "whisper-wave-idle.svg")

    def _handle_sni_call(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _path: str,
        _iface: str,
        method: str,
        _params: GLib.Variant,
        invocation: Gio.DBusMethodInvocation,
    ) -> None:
        if method in ("Activate", "SecondaryActivate", "XAyatanaSecondaryActivate"):
            GLib.idle_add(self._on_toggle_direct)
        invocation.return_value(None)

    def _handle_sni_prop(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _path: str,
        _iface: str,
        prop: str,
    ) -> GLib.Variant:
        state = self._get_state()
        title_map = {
            "idle": "Subh Whisper (Ready)",
            "recording": "Subh Whisper (Listening...)",
            "transcribing": "Subh Whisper (Transcribing...)",
        }
        empty_pix = GLib.Variant("a(iiay)", [])
        props = {
            "Category": GLib.Variant("s", "ApplicationStatus"),
            "Id": GLib.Variant("s", "subh-whisper"),
            "Title": GLib.Variant("s", title_map.get(state, "Subh Whisper")),
            "Status": GLib.Variant("s", "Active"),
            "WindowId": GLib.Variant("i", 0),
            "IconThemePath": GLib.Variant("s", str(ICONS_DIR)),
            "Menu": GLib.Variant("o", MENU_PATH),
            "ItemIsMenu": GLib.Variant("b", False),
            "IconName": GLib.Variant("s", self._icon_name()),
            "IconPixmap": empty_pix,
            "OverlayIconName": GLib.Variant("s", ""),
            "OverlayIconPixmap": empty_pix,
            "AttentionIconName": GLib.Variant("s", str(ICONS_DIR / "whisper-wave-recording.svg")),
            "AttentionIconPixmap": empty_pix,
            "AttentionMovieName": GLib.Variant("s", ""),
        }
        return props[prop]

    def _build_menu_tree(self) -> tuple[dict[int, dict[str, GLib.Variant]], dict[int, list[int]]]:
        """Build the flat menu item dictionary and parent->children mapping."""
        cfg = self._get_config()
        state = self._get_state()
        self._callbacks.clear()
        items: dict[int, dict[str, GLib.Variant]] = {}
        children: dict[int, list[int]] = {0: []}
        next_id = 1

        def add_item(
            parent: int,
            props: dict[str, GLib.Variant],
            callback: Callable[[], None] | None = None,
        ) -> int:
            nonlocal next_id
            item_id = next_id
            next_id += 1
            items[item_id] = props
            children.setdefault(parent, []).append(item_id)
            children.setdefault(item_id, [])
            if callback is not None:
                self._callbacks[item_id] = callback
            return item_id

        def sep(parent: int) -> None:
            add_item(parent, {"type": GLib.Variant("s", "separator")})

        direct_lbl = (
            "Stop Direct Typing"
            if state == "recording"
            else f"Direct Type at Cursor ({format_hotkey_label(cfg.hotkey)})"
        )
        ui_lbl = (
            "Stop & Show in UI"
            if state == "recording"
            else f"Dictate in Floating UI ({format_hotkey_label(cfg.ui_hotkey)})"
        )
        if state == "transcribing":
            direct_lbl = "Finalizing..."
            ui_lbl = "Finalizing..."
        add_item(
            0,
            {
                "label": GLib.Variant("s", direct_lbl),
                "enabled": GLib.Variant("b", state != "transcribing"),
            },
            self._on_toggle_direct,
        )
        add_item(
            0,
            {
                "label": GLib.Variant("s", ui_lbl),
                "enabled": GLib.Variant("b", state != "transcribing"),
            },
            self._on_toggle_ui,
        )
        add_item(
            0,
            {"label": GLib.Variant("s", "Open Floating Panel")},
            self._on_show_window,
        )
        sep(0)

        model_menu = add_item(
            0,
            {
                "label": GLib.Variant("s", f"Model ({cfg.model})"),
                "children-display": GLib.Variant("s", "submenu"),
            },
        )
        for model_key, model_label in MODEL_OPTIONS:
            add_item(
                model_menu,
                {
                    "label": GLib.Variant("s", model_label),
                    "toggle-type": GLib.Variant("s", "radio"),
                    "toggle-state": GLib.Variant("i", 1 if cfg.model == model_key else 0),
                },
                lambda m=model_key: self._on_select_model(m),
            )

        lang_label_now = dict(LANGUAGE_OPTIONS).get(cfg.language, cfg.language)
        lang_menu = add_item(
            0,
            {
                "label": GLib.Variant("s", f"Language ({lang_label_now})"),
                "children-display": GLib.Variant("s", "submenu"),
            },
        )
        for lang_code, lang_name in LANGUAGE_OPTIONS:
            add_item(
                lang_menu,
                {
                    "label": GLib.Variant("s", lang_name),
                    "toggle-type": GLib.Variant("s", "radio"),
                    "toggle-state": GLib.Variant("i", 1 if cfg.language == lang_code else 0),
                },
                lambda l=lang_code: self._on_select_language(l),
            )

        add_item(
            0,
            {"label": GLib.Variant("s", f"Hotkeys ({format_hotkey_label(cfg.hotkey)})...")},
            self._on_open_hotkey_dialog,
        )
        add_item(
            0,
            {
                "label": GLib.Variant("s", "Type Live Into Active App"),
                "toggle-type": GLib.Variant("s", "checkmark"),
                "toggle-state": GLib.Variant("i", 1 if cfg.live_type else 0),
            },
            self._on_toggle_live_type,
        )
        add_item(
            0,
            {
                "label": GLib.Variant("s", "Auto-Copy to Clipboard"),
                "toggle-type": GLib.Variant("s", "checkmark"),
                "toggle-state": GLib.Variant("i", 1 if cfg.auto_copy else 0),
            },
            self._on_toggle_auto_copy,
        )
        sep(0)
        add_item(
            0,
            {
                "label": GLib.Variant("s", "Copy Last Transcript"),
                "enabled": GLib.Variant("b", bool(cfg.last_transcript)),
            },
            self._on_copy_last,
        )
        add_item(0, {"label": GLib.Variant("s", "Quit Subh Whisper")}, self._on_quit)
        items[0] = {"children-display": GLib.Variant("s", "submenu")}
        return items, children

    def _variant_node(
        self,
        node_id: int,
        depth: int,
        items: dict[int, dict[str, GLib.Variant]],
        children: dict[int, list[int]],
    ) -> GLib.Variant:
        props = items.get(node_id, {})
        child_variants: list[GLib.Variant] = []
        if depth != 0:
            next_depth = depth - 1 if depth > 0 else -1
            for cid in children.get(node_id, []):
                child_variants.append(self._variant_node(cid, next_depth, items, children))
        return GLib.Variant("(ia{sv}av)", (node_id, props, child_variants))

    def _handle_menu_call(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _path: str,
        _iface: str,
        method: str,
        params: GLib.Variant,
        invocation: Gio.DBusMethodInvocation,
    ) -> None:
        if method == "GetLayout":
            parent_id, depth, _prop_names = params.unpack()
            items, children = self._build_menu_tree()
            node = self._variant_node(parent_id, depth, items, children)
            invocation.return_value(
                GLib.Variant.new_tuple(GLib.Variant.new_uint32(self._revision), node)
            )
            return

        if method == "GetGroupProperties":
            ids, _prop_names = params.unpack()
            items, _children = self._build_menu_tree()
            result = [(i, items[i]) for i in ids if i in items]
            invocation.return_value(GLib.Variant("(a(ia{sv}))", (result,)))
            return

        if method == "GetProperty":
            item_id, prop_name = params.unpack()
            items, _children = self._build_menu_tree()
            val = items.get(item_id, {}).get(prop_name, GLib.Variant("s", ""))
            invocation.return_value(GLib.Variant("(v)", (val,)))
            return

        if method == "Event":
            item_id, event_id, _data, _ts = params.unpack()
            if event_id == "clicked":
                cb = self._callbacks.get(item_id)
                if cb:
                    GLib.idle_add(cb)
            invocation.return_value(None)
            return

        if method == "EventGroup":
            events = params.unpack()[0]
            for item_id, event_id, _data, _ts in events:
                if event_id == "clicked":
                    cb = self._callbacks.get(item_id)
                    if cb:
                        GLib.idle_add(cb)
            invocation.return_value(GLib.Variant("(ai)", ([],)))
            return

        if method == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (True,)))
            return

        if method == "AboutToShowGroup":
            ids = params.unpack()[0]
            invocation.return_value(GLib.Variant("(aiai)", (ids, [])))
            return

        invocation.return_value(None)

    def _handle_menu_prop(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _path: str,
        _iface: str,
        prop: str,
    ) -> GLib.Variant:
        props = {
            "Version": GLib.Variant("u", 3),
            "TextDirection": GLib.Variant("s", "ltr"),
            "Status": GLib.Variant("s", "normal"),
            "IconThemePath": GLib.Variant("as", []),
        }
        return props[prop]

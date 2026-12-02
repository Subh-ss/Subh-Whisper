"""PySide6 rounded matte-black Antigravity-style chat box UI and hotkey dialog for Windows."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from config import (
    LANGUAGE_OPTIONS,
    MODEL_OPTIONS,
    AppConfig,
    format_hotkey_label,
    resource_path,
)

STYLESHEET = """
QFrame#agCard {
    background-color: #0e1016;
    border: 1px solid #2a2f3d;
    border-radius: 18px;
}
QLabel#agTitle {
    color: #e5e7eb;
    font-size: 13px;
    font-weight: 700;
}
QLabel#agStatusIdle {
    color: #34d399;
    font-size: 12px;
    font-weight: 600;
}
QLabel#agStatusRec {
    color: #ef4444;
    font-size: 12px;
    font-weight: 700;
}
QLabel#agStatusProc {
    color: #60a5fa;
    font-size: 12px;
    font-weight: 700;
}
QLabel#agBadge {
    background-color: #1c202c;
    border: 1px solid #2e3446;
    border-radius: 10px;
    padding: 2px 9px;
    color: #cbd5e1;
    font-size: 11px;
    font-weight: 600;
}
QFrame#agInputShell {
    background-color: #161922;
    border: 1px solid #262b38;
    border-radius: 14px;
}
QTextEdit#agTextView {
    background-color: transparent;
    border: none;
    color: #f8fafc;
    font-size: 14px;
    selection-background-color: #2563eb;
}
QLabel#agPlaceholder {
    color: #6b7280;
    font-size: 12px;
}
QComboBox#agChip, QPushButton#agChip {
    background-color: #181b25;
    color: #d1d5db;
    border: 1px solid #2a3040;
    border-radius: 12px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}
QComboBox#agChip:hover, QPushButton#agChip:hover {
    background-color: #212634;
    border-color: #3b4256;
    color: #ffffff;
}
QComboBox#agChip QAbstractItemView {
    background-color: #161922;
    color: #f3f4f6;
    border: 1px solid #2a3040;
    selection-background-color: #2563eb;
}
QPushButton#agChipActive {
    background-color: #172554;
    color: #93c5fd;
    border: 1px solid #2563eb;
    border-radius: 12px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#agBtnIcon {
    background-color: #181b25;
    color: #9ca3af;
    border: 1px solid #2a3040;
    border-radius: 12px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#agBtnIcon:hover {
    background-color: #232836;
    color: #f9fafb;
}
QPushButton#agBtnMic {
    background-color: #2563eb;
    color: #ffffff;
    border: none;
    border-radius: 14px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 700;
}
QPushButton#agBtnMic:hover {
    background-color: #3b82f6;
}
QPushButton#agBtnMic[recording="true"] {
    background-color: #991b1b;
}
QPushButton#agBtnMic[recording="true"]:hover {
    background-color: #b91c1c;
}
"""


class UiBridge(QObject):
    """Marshals background worker calls cleanly onto the Qt main thread."""

    call_fn = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.call_fn.connect(lambda fn: fn())

    def invoke(self, fn: Callable[[], None]) -> None:
        self.call_fn.emit(fn)


class HotkeyDialog(QDialog):
    """Modal dialog to bind Direct-Type and Floating-UI global shortcuts on Windows."""

    def __init__(self, parent: QWidget | None, direct_hotkey: str, ui_hotkey: str) -> None:
        super().__init__(parent)
        self.setWindowTitle("Global Hotkeys — Subh Whisper")
        self.setMinimumWidth(420)
        self.direct_accel = direct_hotkey
        self.ui_accel = ui_hotkey
        self._active_target = "direct"

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(18, 16, 18, 14)

        info = QLabel("Select a mode below, then press your desired key combination:")
        info.setWordWrap(True)
        layout.addWidget(info)

        self._direct_btn = QPushButton()
        self._direct_btn.setCheckable(True)
        self._direct_btn.setChecked(True)
        self._direct_btn.clicked.connect(lambda: self._select_target("direct"))
        layout.addWidget(self._direct_btn)

        self._ui_btn = QPushButton()
        self._ui_btn.setCheckable(True)
        self._ui_btn.clicked.connect(lambda: self._select_target("ui"))
        layout.addWidget(self._ui_btn)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._refresh_labels()

    def _select_target(self, target: str) -> None:
        self._active_target = target
        self._direct_btn.setChecked(target == "direct")
        self._ui_btn.setChecked(target == "ui")

    def _refresh_labels(self) -> None:
        self._direct_btn.setText(
            f"Direct Type at Cursor (no UI):  {format_hotkey_label(self.direct_accel)}"
        )
        self._ui_btn.setText(
            f"Open Floating UI & Dictate:    {format_hotkey_label(self.ui_accel)}"
        )

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (
            Qt.Key.Key_Control,
            Qt.Key.Key_Shift,
            Qt.Key.Key_Alt,
            Qt.Key.Key_Meta,
        ):
            return

        mods = event.modifiers()
        parts: list[str] = []
        if mods & Qt.KeyboardModifier.ControlModifier:
            parts.append("<Control>")
        if mods & Qt.KeyboardModifier.AltModifier:
            parts.append("<Alt>")
        if mods & Qt.KeyboardModifier.ShiftModifier:
            parts.append("<Shift>")
        if mods & Qt.KeyboardModifier.MetaModifier:
            parts.append("<Win>")

        key_name = self._qt_key_name(key)
        if not key_name:
            return
        accel = "".join(parts) + key_name
        if self._active_target == "direct":
            self.direct_accel = accel
        else:
            self.ui_accel = accel
        self._refresh_labels()

    @staticmethod
    def _qt_key_name(key: int) -> str:
        if Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
            return chr(key).lower()
        if Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
            return chr(key)
        if Qt.Key.Key_F1 <= key <= Qt.Key.Key_F12:
            return f"F{key - int(Qt.Key.Key_F1) + 1}"
        if key == Qt.Key.Key_Space:
            return "space"
        return ""


class WhisperFlowWindow(QWidget):
    """Frameless rounded matte-black Antigravity-style floating UI for Subh Whisper."""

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
        super().__init__()
        self._get_config = get_config
        self._on_toggle = on_toggle
        self._on_cancel_recording = on_cancel_recording
        self._on_change_model = on_change_model
        self._on_change_language = on_change_language
        self._on_toggle_live_type = on_toggle_live_type
        self._on_open_hotkey = on_open_hotkey

        self._state = "idle"
        self._elapsed = 0
        self._syncing = False
        self._drag_pos: QPoint | None = None

        self.setWindowTitle("Subh Whisper")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedWidth(540)

        ico = resource_path("icons", "subh-whisper.ico")
        if ico.exists():
            self.setWindowIcon(QIcon(str(ico)))

        self.setStyleSheet(STYLESHEET)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)

        card = QFrame()
        card.setObjectName("agCard")
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setSpacing(10)
        layout.setContentsMargins(16, 14, 16, 14)

        # Header row
        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel("Subh Whisper")
        title.setObjectName("agTitle")
        header.addWidget(title)

        self._status_label = QLabel("● Ready")
        self._status_label.setObjectName("agStatusIdle")
        header.addWidget(self._status_label)
        header.addStretch(1)

        self._lang_badge = QLabel("")
        self._lang_badge.setObjectName("agBadge")
        self._lang_badge.hide()
        header.addWidget(self._lang_badge)

        close_btn = QPushButton("✕")
        close_btn.setObjectName("agBtnIcon")
        close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close_btn.clicked.connect(self.hide_panel)
        header.addWidget(close_btn)
        layout.addLayout(header)

        # Antigravity chat composer shell
        shell = QFrame()
        shell.setObjectName("agInputShell")
        shell_layout = QVBoxLayout(shell)
        shell_layout.setContentsMargins(10, 8, 10, 8)
        shell_layout.setSpacing(4)

        self._text_view = QTextEdit()
        self._text_view.setObjectName("agTextView")
        self._text_view.setMinimumHeight(82)
        self._text_view.setMaximumHeight(165)
        shell_layout.addWidget(self._text_view)

        self._hint_label = QLabel("")
        self._hint_label.setObjectName("agPlaceholder")
        shell_layout.addWidget(self._hint_label)
        layout.addWidget(shell)

        # Bottom chip toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)

        self._model_combo = QComboBox()
        self._model_combo.setObjectName("agChip")
        for key, label in MODEL_OPTIONS:
            self._model_combo.addItem(label, key)
        self._model_combo.currentIndexChanged.connect(self._on_model_changed)
        toolbar.addWidget(self._model_combo)

        self._lang_combo = QComboBox()
        self._lang_combo.setObjectName("agChip")
        for code, label in LANGUAGE_OPTIONS:
            self._lang_combo.addItem(label, code)
        self._lang_combo.currentIndexChanged.connect(self._on_lang_changed)
        toolbar.addWidget(self._lang_combo)

        self._live_type_btn = QPushButton()
        self._live_type_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._live_type_btn.clicked.connect(self._on_toggle_live_type)
        toolbar.addWidget(self._live_type_btn)

        self._hotkey_btn = QPushButton()
        self._hotkey_btn.setObjectName("agChip")
        self._hotkey_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._hotkey_btn.clicked.connect(self._on_open_hotkey)
        toolbar.addWidget(self._hotkey_btn)

        toolbar.addStretch(1)

        self._copy_btn = QPushButton("Copy")
        self._copy_btn.setObjectName("agBtnIcon")
        self._copy_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._copy_btn.clicked.connect(self.copy_current_text)
        toolbar.addWidget(self._copy_btn)

        self._action_btn = QPushButton("🎙 Speak")
        self._action_btn.setObjectName("agBtnMic")
        self._action_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._action_btn.clicked.connect(self._on_toggle)
        toolbar.addWidget(self._action_btn)

        layout.addLayout(toolbar)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick_timer)

        self.sync_from_config()

    def sync_from_config(self) -> None:
        cfg = self._get_config()
        self._syncing = True
        idx_m = self._model_combo.findData(cfg.model)
        if idx_m >= 0:
            self._model_combo.setCurrentIndex(idx_m)
        idx_l = self._lang_combo.findData(cfg.language)
        if idx_l >= 0:
            self._lang_combo.setCurrentIndex(idx_l)
        self._syncing = False

        self._hotkey_btn.setText(format_hotkey_label(cfg.hotkey))
        if cfg.live_type:
            self._live_type_btn.setObjectName("agChipActive")
            self._live_type_btn.setText("Type Live: ON")
        else:
            self._live_type_btn.setObjectName("agChip")
            self._live_type_btn.setText("Type Live: OFF")
        self._live_type_btn.style().unpolish(self._live_type_btn)
        self._live_type_btn.style().polish(self._live_type_btn)

        if self._state == "idle":
            self._hint_label.setText(
                f"Press {format_hotkey_label(cfg.hotkey)} for direct typing or {format_hotkey_label(cfg.ui_hotkey)} for UI"
            )

    def show_panel(self, steal_focus: bool = False) -> None:
        self.sync_from_config()
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, not steal_focus)
        self.show()
        self._reposition_top_center()
        if steal_focus:
            self.activateWindow()
            self.raise_()

    def hide_panel(self) -> None:
        if self._state == "recording":
            self._on_cancel_recording()
        self.hide()

    def set_state(self, state: str, status_text: str | None = None) -> None:
        self._state = state
        self._timer.stop()

        if state == "recording":
            self._elapsed = 0
            self._status_label.setObjectName("agStatusRec")
            self._status_label.setText("● Live 00:00")
            self._action_btn.setProperty("recording", True)
            self._action_btn.setText("■ Stop")
            self._action_btn.setEnabled(True)
            self._hint_label.setText(
                f"Listening... press {format_hotkey_label(self._get_config().ui_hotkey)} to finish or Backspace to cancel"
            )
            self._timer.start()
        elif state == "transcribing":
            self._status_label.setObjectName("agStatusProc")
            self._status_label.setText(status_text or "Finalizing...")
            self._action_btn.setProperty("recording", False)
            self._action_btn.setText("...")
            self._action_btn.setEnabled(False)
        else:
            self._status_label.setObjectName("agStatusIdle")
            self._status_label.setText(status_text or "● Ready")
            self._action_btn.setProperty("recording", False)
            self._action_btn.setText("🎙 Speak")
            self._action_btn.setEnabled(True)
            cfg = self._get_config()
            self._hint_label.setText(
                f"Press {format_hotkey_label(cfg.hotkey)} for direct typing or {format_hotkey_label(cfg.ui_hotkey)} for UI"
            )

        for w in (self._status_label, self._action_btn):
            w.style().unpolish(w)
            w.style().polish(w)

    def set_live_text(self, text: str, detected_lang: str = "", prob: float = 0.0) -> None:
        self._text_view.setPlainText(text)
        cursor = self._text_view.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self._text_view.setTextCursor(cursor)
        if detected_lang:
            pct = f" {int(prob * 100)}%" if prob > 0 else ""
            self._lang_badge.setText(f"{detected_lang.upper()}{pct}")
            self._lang_badge.show()

    def set_result(self, text: str, detected_lang: str, prob: float, copied: bool) -> None:
        self.set_live_text(text, detected_lang, prob)
        self.set_state("idle", "✓ Copied" if copied else "✓ Done")

    def set_error(self, message: str) -> None:
        self.set_state("idle", "Error")
        self._hint_label.setText(message[:80])

    def copy_current_text(self) -> None:
        text = self._text_view.toPlainText().strip()
        if text:
            self.copy_text(text)
            self._status_label.setText("✓ Copied")

    def copy_text(self, text: str) -> None:
        QApplication.clipboard().setText(text)

    def _tick_timer(self) -> None:
        if self._state != "recording":
            self._timer.stop()
            return
        self._elapsed += 1
        mins, secs = divmod(self._elapsed, 60)
        self._status_label.setText(f"● Live {mins:02d}:{secs:02d}")

    def _reposition_top_center(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geom = screen.availableGeometry()
        x = geom.x() + max(0, (geom.width() - self.width()) // 2)
        y = geom.y() + 36
        self.move(x, y)

    def _on_model_changed(self, idx: int) -> None:
        if not self._syncing and idx >= 0:
            self._on_change_model(self._model_combo.itemData(idx))

    def _on_lang_changed(self, idx: int) -> None:
        if not self._syncing and idx >= 0:
            self._on_change_language(self._lang_combo.itemData(idx))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide_panel()
        elif event.key() == Qt.Key.Key_Backspace and self._state == "recording":
            self._on_cancel_recording()
            self.set_live_text("", "", 0.0)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._state == "recording":
            self._on_toggle()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._drag_pos = None

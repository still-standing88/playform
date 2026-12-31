"""Multi Device Capture tool with session setup and transport in one view."""
from __future__ import annotations

from PySide6.QtCore import QThread, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QMessageBox, QVBoxLayout, QWidget

from app_config import key_config
from media_core.av_capture.capabilities import CaptureCapabilities

from .dialogs import SettingsDialog
from .engine import CaptureEngine
from .registries import SessionRegistry, SourceRegistry
from .settings import multi_device_capture_settings
from .views import ConfigureView

HOTKEY_SECTION = "Multi Device Capture"


class _EngineActivityThread(QThread):
    """Never actually started - purely a vessel ToolDialog.is_tool_active()
    can query via isRunning(), matching the `tool_widget.thread` convention
    every other tool follows (its own background work genuinely is a
    QThread, e.g. tools.ffmpeg.batch_converter.job.ConvertJob). This
    engine's real work runs on CaptureEngine's own ThreadPoolExecutor
    instead (see engine.py's docstring for why it isn't a QThread) - this
    shim exists only so the Tools-menu's generic close-gate can see it."""

    def __init__(self, engine: CaptureEngine, parent=None):
        super().__init__(parent)
        self._engine = engine

    def isRunning(self) -> bool:
        return self._engine.is_active()


class MultiDeviceCaptureUI(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.sources = SourceRegistry()
        self.sessions = SessionRegistry()
        self.settings = multi_device_capture_settings
        self.capabilities = CaptureCapabilities()
        self.engine = CaptureEngine(capabilities=self.capabilities, settings=self.settings, parent=self)
        self.thread = _EngineActivityThread(self.engine, self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.configure_view = ConfigureView(self.sessions, self.sources, self.capabilities, self.settings)
        layout.addWidget(self.configure_view)

        self.configure_view.start_capture_requested.connect(self.engine.start)
        self.configure_view.settings_requested.connect(self._open_settings)
        self.configure_view.pause_btn.clicked.connect(self.toggle_pause_resume)
        self.configure_view.stop_btn.clicked.connect(self.stop_capture)

        self.engine.state_changed.connect(self.configure_view.on_state_changed)
        self.engine.source_started.connect(self.configure_view.on_source_started)
        self.engine.source_error.connect(self._on_source_error)
        self.engine.source_stopped.connect(self.configure_view.on_source_stopped)
        self.engine.duration_changed.connect(self.configure_view.on_duration_changed)

        self._shortcuts: list[QShortcut] = []
        self._setup_shortcuts()

    def _on_source_error(self, source_id: str, message: str) -> None:
        if source_id:
            self.configure_view.on_source_error(source_id, message)
        else:
            QMessageBox.warning(self, _("Capture error"), message)

    def _open_settings(self) -> None:
        if SettingsDialog(self.settings, parent=self).exec():
            self.configure_view.refresh_format_defaults()

    # -- hotkeys: Start / Pause-Resume / Stop capture --------------------
    #
    # Local (widget-scoped) shortcuts, same pattern as EXPLORER/explorer_widget's
    # set_shortcuts(): read from app_config.key_config so they're user-remappable
    # through the existing Hotkeys dialog (which enumerates key_config sections
    # generically), but only fire while this dialog has focus - capture transport
    # is deliberately not wired into the global `keyboard`-hook hotkeys, since a
    # background Start/Stop hotkey for an armed recorder is an easy way to start
    # capturing devices without realizing it. These are the only
    # multi-device-capture-specific hotkeys left; there is no global toggle/
    # focus hotkey for the tool itself (it opens from the Tools menu like any
    # other tool, not a dock).

    def start_capture(self) -> None:
        if self.engine.is_active():
            return
        self.configure_view._on_start_clicked()

    def toggle_pause_resume(self) -> None:
        if not self.configure_view.pause_btn.isEnabled():
            return
        self.configure_view.pause_btn.setEnabled(False)
        if self.engine.is_paused():
            self.engine.resume()
        else:
            self.engine.pause()

    def stop_capture(self) -> None:
        if not self.configure_view.stop_btn.isEnabled():
            return
        self.configure_view.on_state_changed("stopping")
        self.engine.stop()

    def _setup_shortcuts(self) -> None:
        for shortcut in self._shortcuts:
            shortcut.setParent(None)
        self._shortcuts = []

        mapping = {
            "Start capture": self.start_capture,
            "Pause/Resume capture": self.toggle_pause_resume,
            "Stop capture": self.stop_capture,
        }
        for action, callback in mapping.items():
            key_sequence = key_config.get_active_hotkey_sequence(HOTKEY_SECTION, action)
            if not key_sequence:
                continue
            shortcut = QShortcut(QKeySequence(key_sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(callback)
            self._shortcuts.append(shortcut)

    def reset_shortcuts(self) -> None:
        self._setup_shortcuts()

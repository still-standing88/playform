from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QTabWidget,
                               QPushButton, QMessageBox, QScrollArea, QFrame,
                               QLayout, QFormLayout)
from PySide6.QtCore import Qt, Signal, QTimer
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app_config import prefs
from app_constance import prefs_dict
from utilities import signal_manager
from utilities.announcement_categories import AnnouncementCategory
from .general_panel import GeneralPanel
from .media_panel import MediaPanel
from .subtitles_panel import SubtitlesPanel
from .accessibility_panel import AccessibilityPanel
from .advanced_panel import AdvancedPanel
from .database_panel import DatabasePanel
from .downloads_panel import DownloadsPanel

class PreferencesDialog(QDialog):
    preferences_saved = Signal(dict)

    def __init__(self, parent=None, audio_devices=None, audio_device_callback=None):
        super().__init__(parent)
        # Stored explicitly - self.parent() isn't reliable once this dialog
        # (or its tabs) get reparented by a layout.
        self._main_window = parent
        self.audio_devices = audio_devices or []
        self.audio_device_callback = audio_device_callback
        self.setWindowTitle(_("Preferences"))
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumSize(500, 400)
        self.setup_ui()
        self.load_preferences()
        self.resize(700, 560)

    def _add_page(self, panel, title):
        # Keep dense forms at their natural minimum and scroll the excess.
        panel.layout().setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        for form in panel.findChildren(QFormLayout):
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        scroll = QScrollArea(self.tab_widget)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(panel)
        self.tab_widget.addTab(scroll, title)

    def showEvent(self, event):
        super().showEvent(event)
        screen = self.screen()
        if screen is not None:
            area = screen.availableGeometry()
            frame = self.frameGeometry().size() - self.size()
            self.resize(min(self.width(), area.width() - frame.width() - 16),
                        min(self.height(), area.height() - frame.height() - 16))

    def setup_ui(self):
        layout = QVBoxLayout(self)

        self.tab_widget = QTabWidget()
        layout.addWidget(self.tab_widget)

        self.general_panel = GeneralPanel(self)
        self._add_page(self.general_panel, _("General"))

        self.media_panel = MediaPanel(self, self.audio_devices)
        self._add_page(self.media_panel, _("Media"))

        self.subtitles_panel = SubtitlesPanel(self)
        self._add_page(self.subtitles_panel, _("Subtitles"))

        self.accessibility_panel = AccessibilityPanel(self)
        self._add_page(self.accessibility_panel, _("Accessibility"))

        self.advanced_panel = AdvancedPanel(self)
        self._add_page(self.advanced_panel, _("Advanced"))

        self.database_panel = DatabasePanel(self, main_window=self._main_window)
        self._add_page(self.database_panel, _("Database"))

        self.downloads_panel = DownloadsPanel(self)
        self._add_page(self.downloads_panel, _("Downloads"))

        button_layout = QHBoxLayout()
        self.reset_button = QPushButton(_("Reset to Default"))
        self.reset_button.clicked.connect(self.reset_to_default)
        self.apply_button = QPushButton(_("Apply"))
        self.apply_button.clicked.connect(self.apply_changes)
        self.ok_button = QPushButton(_("OK"))
        self.ok_button.clicked.connect(self.accept)
        self.cancel_button = QPushButton(_("Cancel"))
        self.cancel_button.clicked.connect(self.reject)
        for button in (self.reset_button, self.apply_button, self.ok_button, self.cancel_button):
            # The panels' own fields use Return for their edits; without this
            # Qt makes whichever button is default close the dialog on Return.
            button.setAutoDefault(False)
        button_layout.addWidget(self.reset_button)
        button_layout.addStretch()
        button_layout.addWidget(self.apply_button)
        button_layout.addWidget(self.ok_button)
        button_layout.addWidget(self.cancel_button)
        layout.addLayout(button_layout)

    def load_preferences(self, values: dict = None):
        current_prefs = prefs.prefs if values is None else values

        self.general_panel.load_settings(current_prefs)
        self.media_panel.load_settings(current_prefs)
        self.subtitles_panel.load_settings(current_prefs)
        self.accessibility_panel.load_settings(current_prefs)
        self.advanced_panel.load_settings(current_prefs)
        self.database_panel.load_settings(current_prefs)
        self.downloads_panel.load_settings(current_prefs)
            
    def save_preferences(self) -> bool:
        from utilities.theme_manager import apply_theme
        from utilities.functions import set_restart_flag
        restart_requested = False
        old_theme = prefs.prefs.get("color_theme", "system")
        old_mpv_logging = prefs.prefs.get("mpv_logging", False)
        old_mpv_extra_options = prefs.prefs.get("mpv_extra_options", "")
        old_debug_level = prefs.prefs.get("debug_level", 2)
        old_language = prefs.prefs.get("language", "en")
        old_ffmpeg_path = prefs.prefs.get("ffmpeg_path", "")
        
        language_changed = self.general_panel.save_settings(prefs.prefs)
        self.media_panel.save_settings(prefs.prefs)
        self.subtitles_panel.save_settings(prefs.prefs)
        self.accessibility_panel.save_settings(prefs.prefs)
        self.advanced_panel.save_settings(prefs.prefs)
        self.database_panel.save_settings(prefs.prefs)
        self.downloads_panel.save_settings(prefs.prefs)

        prefs.save()
        
        new_theme = prefs.prefs.get("color_theme", "system")
        new_mpv_logging = prefs.prefs.get("mpv_logging", False)
        new_mpv_extra_options = prefs.prefs.get("mpv_extra_options", "")
        new_debug_level = prefs.prefs.get("debug_level", 2)
        new_language = prefs.prefs.get("language", "en")

        # Apply theme change immediately without restart
        if old_theme != new_theme:
            apply_theme(new_theme)

        needs_restart = (
            prefs.prefs.get("should_restart", False) or
            old_language != new_language or
            old_mpv_logging != new_mpv_logging or
            old_mpv_extra_options != new_mpv_extra_options or
            old_debug_level != new_debug_level
        )
        prefs.prefs["should_restart"] = prefs.prefs.get("should_restart", False) or language_changed or (old_language != new_language)
        if prefs.prefs["should_restart"]:
            prefs.save()
        
        if needs_restart:
            reply = QMessageBox.question(
                self,
                _("Restart Required"),
                _(
                    "Some options you modified require an application restart to take effect.\n\n"
                    "Would you like to restart now?"
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes
            )
            if reply == QMessageBox.StandardButton.Yes:
                set_restart_flag(True)
                restart_requested = True
        
        from player import reinit_ytdlp_settings
        from player.util.utilities import update_prefs_with_found_binaries
        update_prefs_with_found_binaries(prefs.prefs)
        reinit_ytdlp_settings()

        if old_ffmpeg_path != prefs.prefs.get("ffmpeg_path", ""):
            from tools.ffmpeg_handler import FFmpegHandler
            FFmpegHandler.reset()

        if self._main_window is not None:
            self._main_window.singleton_dialogs.apply_download_prefs()
        
        if self.audio_device_callback:
            self.audio_device_callback(prefs.prefs.get("device_name", ""))
        
        self.preferences_saved.emit(prefs.prefs.copy())
        return restart_requested

    def _request_application_restart(self):
        if self._main_window is not None:
            self._main_window.close_application()
        else:
            from PySide6.QtWidgets import QApplication
            QApplication.closeAllWindows()

    def reset_to_default(self):
        reply = QMessageBox.question(
            self,
            _("Reset to Default"),
            _("Reset every preference on these tabs to its default value?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        # Only the panels are reloaded, so a reset is still a pending edit the
        # user can review, Cancel out of, or commit with Apply/OK like any
        # other change.
        self.load_preferences(prefs_dict.prefs)

    def apply_changes(self) -> bool:
        if not self.advanced_panel.validate_mpv_options():
            return False
        restart_requested = self.save_preferences()
        # Apply and OK both end up here, so this is the one place that reports
        # a save: main_window used to announce it after exec() returned, which
        # an Apply never does.
        signal_manager.announce(_("Preferences saved"), AnnouncementCategory.DIALOGS)
        if restart_requested:
            QTimer.singleShot(0, self._request_application_restart)
        return True

    def accept(self):
        if not self.apply_changes():
            return
        super().accept()

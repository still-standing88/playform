import os
import platform
import sys
import threading
import time
import app_guard

from typing import Optional
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QSplitter, 
    QMenuBar, QMenu, QStatusBar, QToolBar, QDockWidget, QLabel,
    QFileDialog, QInputDialog, QApplication, QMessageBox, QDialog,
    QPushButton
)
from PySide6.QtCore import Qt, Signal, Slot, QTimer, QUrl
from PySide6.QtGui import QAction, QIcon, QKeySequence

from app_db import UserFiles
from app_config import prefs
import app_db
import media_core.av_play as av_play
from .recents_favorites import RecentsAndFavoritesWidget
from .dialogs.hotkeys_dialog import HotkeysDialog
from .dialogs.touch_gestures_dialog import TouchGesturesDialog
from .dialogs.url_dialog import URLDialog
from .dialogs.prefs_dialog import PreferencesDialog
from utilities.util_gui import menuItem
from utilities.media_utils import is_external_media_url
from utilities.speech import speech_manager
from utilities import signal_manager
from utilities.announcement_categories import AnnouncementCategory
import utilities.mpv_bootstrap
from media_core.av_play import Playlist, PlaylistEntry
from gui_controls.key_event_filter import ShortcutManager
from gui_controls.elided_label import ElidedLabel
from app_constance.file_filter import file_filter
from tools.logs_viewer_dialog import LogsViewerDialog
from tools.debug_console_dock import DebugConsoleDock
from app_config.toolbar_config import toolbar_config
from .dialogs.toolbar_customize_dialog import ToolbarCustomizeDialog


from .managers.menu_manager import MenuManager
from .managers.toolbar_manager import ToolbarManager
from .managers.dock_manager import DockManager
from .managers.tool_window_manager import ToolWindowManager
from .managers.playlist_handler import PlaylistHandler
from .managers.focus_navigation_manager import FocusNavigationManager
from .managers.global_playback_actions import GlobalPlaybackActions
from .managers.singleton_dialogs_manager import SingletonDialogsManager
from .managers.shortcuts_manager import MainWindowShortcuts
from system_tray import SystemTrayIcon
from .dialogs.downloader_dialog import DownloaderDialog
from .dialogs.about_dialog import AboutDialog
from .dialogs.catalog_progress_dialog import CatalogProgressDialog
from .dialogs.manage_database_dialog import ManageDatabaseDialog
from downloader.downloader import Downloader
from app_db.catalog_worker import CatalogWorker
from utilities.functions import get_restart_flag




def _announce_playback(text):
    signal_manager.announce(text, AnnouncementCategory.PLAYBACK)


def _announce_dialogs(text):
    signal_manager.announce(text, AnnouncementCategory.DIALOGS)


def _announce_downloads(text):
    signal_manager.announce(text, AnnouncementCategory.DOWNLOADS)


class MainWindow(QMainWindow):
    fileOpened = Signal(str)
    external_launch_requested = Signal(str)
    urlOpened = Signal(str)
    playerReady = Signal()
    _mpvWarmupDone = Signal()

    def __init__(self):
        super().__init__()
        
        self.setObjectName("mainWindow")
        
        self.user_db = app_db.user_db
        self.current_player_instance = None
        self.is_player_ready = False
        self._player_warmup_started = False
        self._quitting = False
        self._restore_media_on_warmup = prefs.prefs["load_last_media_on_startup"]
        self._pending_external_paths = []
        self._pending_player_actions = []
        self._podcast_progress_saved = {}
        self.tool_dialogs = {}
        self.active_tool_name = None
        self.show_tool_button: QPushButton

        # Downloader singleton
        self._shared_downloader: Optional[Downloader] = None
        self._downloader_dialog: Optional[DownloaderDialog] = None
        self.show_downloader_button: QPushButton

        # yt-dlp downloader singleton
        self._ytdlp_engine = None
        self._ytdlp_dialog = None
        self._ytdlp_finish_bridge = None
        self.show_ytdlp_button: QPushButton

        # Catalog worker singleton
        self._catalog_worker: Optional[CatalogWorker] = None
        self._catalog_dialog: Optional[CatalogProgressDialog] = None
        self.show_catalog_button: QPushButton

        # Manage Database singleton - the catalog dialog above is always
        # shown on top of this one, see gui.managers.singleton_dialogs_manager
        self._manage_db_dialog: Optional[ManageDatabaseDialog] = None
        self.show_manage_db_button: QPushButton

        self.radio_widget = None
        self.radio_dock = None
        self.podcast_widget = None
        self.podcast_dock = None

        self.explorer_dock: Optional[QDockWidget] = None
        self.player_dock: Optional[QDockWidget] = None
        self.playlists_dock: Optional[QDockWidget] = None
        self.recents_favorites_dock: Optional[QDockWidget] = None
        self.debug_console_dock: Optional[QDockWidget] = None
        
        self.repeat_action: Optional[QAction] = None
        self.show_recents_favorites_action: Optional[QAction] = None
        self.show_explorer_action: Optional[QAction] = None
        self.minimize_player_action: Optional[QAction] = None
        self.show_playlists_action: Optional[QAction] = None
        self.show_radio_action: Optional[QAction] = None
        self.show_podcast_action: Optional[QAction] = None
        self.show_console_dock_action: Optional[QAction] = None
        self.toolbar: Optional[QToolBar] = None

        self.focusable_widgets = []
        self.current_focus_index = -1
        self.tool_actions_map = {}
        self.customize_toolbar_action: Optional[QAction] = None
        
        self.global_hotkeys = {
            "Play/Pause": self.toggle_play_pause,
            "Mute/Unmute": self.toggle_mute,
            "Volume Down": self.volume_down,
            "Volume Up": self.volume_up,
            "Previous": self.previous_track,
            "Next": self.next_track,
        }


        self.setWindowTitle("PlayForm")
        # The dock manager caps this minimum against the usable screen area
        # after the window frame and layout have been created.
        self.setMinimumSize(DockManager.IDEAL_MIN_WIDTH, DockManager.IDEAL_MIN_HEIGHT)
        self.resize(1400, 900)
        
        self._shortcut_manager = ShortcutManager(self)
        

        self.menu_manager = MenuManager(self)
        self.toolbar_manager = ToolbarManager(self)
        self.dock_manager = DockManager(self)
        self.tool_manager = ToolWindowManager(self)
        self.playlist_handler = PlaylistHandler(self)
        self.focus_nav = FocusNavigationManager(self)
        self.global_actions = GlobalPlaybackActions(self)
        self.singleton_dialogs = SingletonDialogsManager(self)
        self.shortcuts = MainWindowShortcuts(self)
        self.tray = None
        
        self.setup_ui()
        self.setup_statusbar()
        self.menu_manager.setup_menus()
        self.setup_menubar_indicators()
        self.toolbar_manager.setup_toolbar()
        self.dock_manager.setup_dock_widgets()
        self.toolbar_manager.setup_panels_toolbar()
        self.tray = SystemTrayIcon(self)
        QApplication.instance()._tray_icon = self.tray.tray_icon
        self.connect_signals()
        self.set_shortcuts()

        self.dock_manager.restore_dock_session()
        self._restore_bar_visibility()
        self.toolbar_manager.ensure_panels_toolbar_break()

        self._mpvWarmupDone.connect(self._on_player_warmup_done)
        self.playerReady.connect(self._replay_pending_external_path)
        self.playerReady.connect(self._run_pending_player_actions)

    def set_shortcuts(self):
        self.shortcuts.setup()

    def reset_shortcuts(self):
        self.shortcuts.reset_shortcuts()

    def reset_shortcuts_callback(self):
        self.shortcuts.reset_shortcuts_callback()

    def setup_ui(self):
        # QMainWindow's internal layout math for reserving the status bar's
        # row gets unreliable with no central widget at all - docks (e.g. the
        # bottom Player dock together with a side dock) can then visually
        # overlap/cover the status bar. A zero-size placeholder anchors the
        # layout without taking any space away from the dock areas.
        placeholder = QWidget()
        placeholder.setFixedSize(0, 0)
        self.setCentralWidget(placeholder)

        self.recents_and_favorites_widget = RecentsAndFavoritesWidget(self.user_db)
        self.recents_and_favorites_widget.setObjectName("recentsAndFavoritesWidget")

        self.explorer_widget = None

        self.player_widget = None

        self.playlists_widget = None

    def _ensure_explorer_widget(self):
        if self.explorer_widget is not None:
            return
        from EXPLORER.explorer_widget import ExplorerWidget
        self.explorer_widget = ExplorerWidget(
            self.user_db,
            parent=self,
            favorites_callback=self.add_to_favorites,
            open_callback=self.play_file,
            recent_callback=self.add_to_recents,
            playlist_callback=self.add_to_playlist,
            create_playlist_callback=self.create_playlist_from_folder,
            catalog_folder_callback=self.queue_folder_for_catalog,
            transcribe_callback=self.tool_manager.open_transcription,
            enqueue_files_callback=self.enqueue_files
        )
        self.explorer_widget.setObjectName("explorerWidget")
        self.explorer_dock.set_scrollable_widget(self.explorer_widget)

    def _ensure_playlists_widget(self):
        if self.playlists_widget is not None:
            return
        from playlist_manager.playlists_widget import PlaylistsWidget
        self.playlists_widget = PlaylistsWidget(
            parent=self,
            play_callback=self.play_playlist_track
        )
        self.playlists_widget.setObjectName("playlistsWidget")
        self.playlists_dock.set_scrollable_widget(self.playlists_widget)
        self.playlists_widget.playlist_selected.connect(lambda _p: self._apply_now_playing_highlight())
        self._apply_now_playing_highlight()

    def _build_player_widget(self):
        if self.player_widget is not None:
            return
        from player.player_widget import PlayerWidget
        self.player_widget = PlayerWidget(self)
        self.cast_action.setEnabled(True)
        self.player_widget.casting.activeChanged.connect(self.cast_action.setDisabled)
        self.player_widget.casting.activeChanged.connect(self.return_action.setEnabled)
        self.player_widget.setObjectName("playerWidget")
        self.player_dock.set_scrollable_widget(self.player_widget)
        self._wire_player_signals()
        self.dock_manager.apply_player_controls_state()
        self.dock_manager.update_focusable_widgets()
        self.is_player_ready = True
        restore_media = (
            self._restore_media_on_warmup
            and not self._pending_external_paths
            and not self._pending_player_actions
        )
        self._restore_media_on_warmup = False
        self.playerReady.emit()
        if restore_media:
            self.player_widget.restore_playback_session()

    def _wire_player_signals(self):
        self.urlOpened.connect(self.player_widget.change_path)
        self.fileOpened.connect(self.player_widget.change_path)
        self.player_widget.playbackStateChanged.connect(self.menu_manager.update_media_playback_state)
        self.player_widget.muteStateChanged.connect(self.menu_manager.update_media_mute_state)
        self.player_widget.mediaAvailable.connect(self.menu_manager.update_media_available)
        self.player_widget.repeatModeChanged.connect(self.menu_manager.update_media_repeat_mode)
        self.player_widget.currentTrackIndexChanged.connect(self._on_current_track_index_changed)
        self.player_widget.podcastProgressChanged.connect(self._on_podcast_progress)

    def start_player_warmup(self):
        if self.is_player_ready or self._player_warmup_started:
            return
        self._player_warmup_started = True
        threading.Thread(target=self._warmup_player_backend, daemon=True).start()

    def _warmup_player_backend(self):
        try:
            _ = av_play.VideoPlayer
        except Exception:
            pass
        self._mpvWarmupDone.emit()

    def _on_player_warmup_done(self):
        self._build_player_widget()
        if (self.explorer_dock is not None and self.explorer_dock.isVisible()
                and self.explorer_widget is None):
            self._ensure_explorer_widget()
        self.dock_manager._schedule_clamp_to_screen()

    def setup_statusbar(self):
        self.status_bar = QStatusBar()
        self.status_bar.setObjectName("statusBar")
        self.status_bar.setSizeGripEnabled(True)
        self.status_bar.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        # Without an explicit floor, this has no protected minimum the way
        # the accordion/video placeholder now do - when the window's true
        # combined minimum height exceeds the screen (clamp_to_screen()
        # still has to fit the window on-screen regardless), something has
        # to be squeezed below its stated minimum, and this had the least
        # protection of anything competing for that space.
        self.status_bar.setMinimumHeight(24)
        self.setStatusBar(self.status_bar)
        
        self.status_label = ElidedLabel(_("Ready"))
        self.status_label.setObjectName("statusLabel")
        self.status_label.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.status_bar.addWidget(self.status_label, 1)

        self.media_info_label = ElidedLabel("")
        self.media_info_label.setObjectName("mediaInfoLabel")
        self.media_info_label.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.status_bar.addPermanentWidget(self.media_info_label, 1)

        self.status_bar.show()
        self.refresh_ui_layout()

        signal_manager.statusbar_message.connect(self._update_status_message)
        signal_manager.statusbar_message_categorized.connect(self._on_categorized_message)
        signal_manager.media_info_message.connect(self.media_info_label.setText)

    def refresh_ui_layout(self):
        status_bar = getattr(self, "status_bar", None)
        if status_bar is not None:
            text_height = max(self.status_label.fontMetrics().height(),
                              self.media_info_label.fontMetrics().height())
            status_bar.setMinimumHeight(max(24, text_height + 8))
            status_bar.updateGeometry()
        self.dock_manager._schedule_clamp_to_screen()

    def setup_menubar_indicators(self):
        """"Restore minimized" indicators, in the menu bar's own corner
        instead of the status bar. The status bar is the first thing
        squeezed off-screen once two docks together exceed the screen's
        available height (see setup_statusbar()'s status_bar minimum-height
        comment) - the menu bar row doesn't compete for that same space, so
        these stay reachable exactly when the status bar wouldn't be."""
        self.menubar_indicators = QWidget()
        self.menubar_indicators.setObjectName("menubarIndicators")
        indicators_layout = QHBoxLayout(self.menubar_indicators)
        indicators_layout.setContentsMargins(0, 0, 4, 0)
        indicators_layout.setSpacing(4)

        self.show_tool_button = QPushButton(_("Show Tool"))
        self.show_tool_button.setObjectName("showToolButton")
        self.show_tool_button.clicked.connect(self.show_hidden_tool)
        self.show_tool_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.show_tool_button.setVisible(False)
        indicators_layout.addWidget(self.show_tool_button)

        self.show_downloader_button = QPushButton(_("Show Downloader"))
        self.show_downloader_button.setObjectName("showDownloaderButton")
        self.show_downloader_button.clicked.connect(self._show_minimized_downloader)
        self.show_downloader_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.show_downloader_button.setVisible(False)
        indicators_layout.addWidget(self.show_downloader_button)

        self.show_ytdlp_button = QPushButton(_("Show yt-dlp Downloader"))
        self.show_ytdlp_button.setObjectName("showYtdlpButton")
        self.show_ytdlp_button.clicked.connect(self._show_minimized_ytdlp)
        self.show_ytdlp_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.show_ytdlp_button.setVisible(False)
        indicators_layout.addWidget(self.show_ytdlp_button)

        self.show_catalog_button = QPushButton(_("Show Cataloging"))
        self.show_catalog_button.setObjectName("showCatalogButton")
        self.show_catalog_button.clicked.connect(self._show_minimized_catalog)
        self.show_catalog_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.show_catalog_button.setVisible(False)
        indicators_layout.addWidget(self.show_catalog_button)

        self.show_manage_db_button = QPushButton(_("Show Manage Database"))
        self.show_manage_db_button.setObjectName("showManageDbButton")
        self.show_manage_db_button.clicked.connect(self._show_minimized_manage_database)
        self.show_manage_db_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.show_manage_db_button.setVisible(False)
        indicators_layout.addWidget(self.show_manage_db_button)

        self.menuBar().setCornerWidget(self.menubar_indicators, Qt.Corner.TopRightCorner)
        
    def connect_signals(self):
        self.recents_and_favorites_widget.itemRequested.connect(self.play_file)
        self.recents_and_favorites_widget.recentRequested.connect(self.play_recent)
        self.recents_and_favorites_widget.queueRequested.connect(
            lambda path: self.enqueue_files([path])
        )

        if self.explorer_dock and hasattr(self.explorer_dock, 'visibilityChanged'):
            self.explorer_dock.visibilityChanged.connect(self.menu_manager.update_explorer_menu)
        if self.playlists_dock and hasattr(self.playlists_dock, 'visibilityChanged'):
            self.playlists_dock.visibilityChanged.connect(self.menu_manager.update_playlists_menu)
            
    def open_file_dialog(self):
        file_path, selected_filter = QFileDialog.getOpenFileName(
            self, _("Open Media File"), "", file_filter
        )
        if file_path:
            self.play_file(os.path.normpath(file_path))
    
    def open_folder_dialog(self):
        folder_path = QFileDialog.getExistingDirectory(
            self, _("Open Folder"), ""
        )
        if folder_path:
            self.load_folder_as_playlist(folder_path)

    def open_playlist_dialog(self):
        from playlist_manager.playlists_widget import PlaylistsWidget
        file_path, selected_filter = QFileDialog.getOpenFileName(
            self,
            _("Open Playlist"),
            "",
            PlaylistsWidget.PLAYLIST_FILE_FILTER,
        )
        if file_path:
            self.play_file(file_path)
            
    def open_url_dialog(self):
        dialog = URLDialog(self)
        dialog.url_opened.connect(self.play_url)
        dialog.download_requested.connect(self.download_url)
        dialog.exec()

    def download_url(self, url: str):
        from player.util.url import is_url_supported

        if is_url_supported(url):
            self.open_ytdlp_downloader_with_url(url)
            return

        downloader = self._get_shared_downloader()
        downloader.add_download(url)
        self.open_downloader()

    def load_folder_as_playlist(self, folder_path: str):
        self.playlist_handler.load_folder_as_playlist(folder_path)


    def play_recent(self, file_path: str):
        self.play_file(file_path, from_recents=True)

    def _show_missing_file(self, path: str, from_recents: bool = False):
        box = QMessageBox(self)
        box.setWindowTitle(_("File Not Found"))
        box.setIcon(QMessageBox.Icon.Critical)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(_("File not found: {path}").format(path=path))
        box.setStandardButtons(QMessageBox.StandardButton.Close)
        if from_recents:
            remove = box.addButton(_("Remove from Recents"), QMessageBox.ButtonRole.DestructiveRole)
        box.exec()
        if from_recents and box.clickedButton() is remove:
            self.recents_and_favorites_widget.remove_recent(path)
            self.menu_manager.update_recent_files_menu()

    def play_file(self, file_path: str, *, from_recents: bool = False):
        if not os.path.isfile(file_path) and not is_external_media_url(file_path):
            self._show_missing_file(file_path, from_recents)
            return
        if not self.is_player_ready:
            self._run_when_player_ready(lambda: self.play_file(file_path, from_recents=from_recents))
            return
        _announce_playback(f"{_("Loading:")} {os.path.basename(file_path)}")
        signal_manager.media_info_message.emit(file_path)
        self.add_to_recents(file_path)
        self.menu_manager.update_recent_files_menu()
        self.fileOpened.emit(os.path.abspath(file_path) if os.path.isfile(file_path) else file_path)
        self.close_media_action.setEnabled(True)

    def enqueue_files(self, paths):
        if not paths:
            return
        if not self.is_player_ready:
            self._run_when_player_ready(lambda: self.enqueue_files(paths))
            return
        player_widget = getattr(self, "player_widget", None)
        if player_widget is None:
            return
        player_widget.enqueue_files(paths)

    def play_playlist_track(self, playlist: Playlist, start_index: int = 0):
        if playlist is None or len(playlist) == 0:
            return

        if start_index < 0 or start_index >= len(playlist):
            start_index = 0

        if not self.is_player_ready:
            self._run_when_player_ready(lambda: self.play_playlist_track(playlist, start_index))
            return

        entry = playlist[start_index]
        if not os.path.isfile(entry.location) and not is_external_media_url(entry.location):
            self._show_missing_file(entry.location)
            return
        _announce_playback(
            _("Loading playlist: {title}").format(
                title=playlist.title or _("Untitled")
            )
        )
        signal_manager.media_info_message.emit(entry.location)
        self.add_to_recents(entry.location)
        self.menu_manager.update_recent_files_menu()
        self.player_widget.load_playlist(playlist, start_index=start_index, auto_play=True)
        self.close_media_action.setEnabled(True)
        
    def play_url(self, url: str):
        if not self.is_player_ready:
            self._run_when_player_ready(lambda: self.play_url(url))
            return
        _announce_playback(f"{_('Loading URL:')} {url}")
        signal_manager.media_info_message.emit(url)
        self.urlOpened.emit(url)
        self.close_media_action.setEnabled(True)
    
    def close_current_media(self):
        if self.player_widget and hasattr(self.player_widget, 'close_current_media'):
            self.player_widget.close_current_media()
            self.close_media_action.setEnabled(False)
        
    def add_to_favorites(self, file_path: str):
        self.recents_and_favorites_widget.add_favorite(file_path)
        
    def add_to_recents(self, file_path: str):
        self.recents_and_favorites_widget.add_recent(file_path)
        
    def add_to_playlist(self, file_path: str):
        self.playlist_handler.add_to_playlist(file_path)

    def create_playlist_from_folder(self, folder_path: str):
        self.playlist_handler.create_playlist_from_folder(folder_path)

    def add_file_to_playlist(self, file_path: str, playlist_name: str):
        self.playlist_handler.add_file_to_playlist(file_path, playlist_name)

    def create_new_playlist_with_file(self, file_path: str):
        self.playlist_handler.create_new_playlist_with_file(file_path)

    def handle_new_playlist_created(self, name: str, playlist: Playlist):
        self.playlist_handler.handle_new_playlist_created(name, playlist)




    def _update_status_message(self, message: str):
        self.status_label.setText(message)

    def _on_categorized_message(self, message: str, category_value: str):
        # Status bar text already got set via the plain statusbar_message
        # signal (announce() always emits both) -- this is speech-only,
        # gated by both the existing accessibility toggle and the
        # per-category enabled/disabled setting from Preferences ->
        # Accessibility (see announcement_settings.is_category_enabled).
        if not prefs.prefs["accessibility_feedback"]:
            return

        from utilities.announcement_settings import is_category_enabled
        if not is_category_enabled(category_value):
            return

        # The following is a conditional check to disable Sapi onWindows until a solution is found for GUI freezing when Sapi speaks.
        if sys.platform == "win32" and speech_manager.current_driver() == "Sapi5":
            return

        speech_manager.output(message, prefs.prefs["tts_speech_interrupt"])

    def toggle_play_pause(self):
        self.global_actions.toggle_play_pause()

    def stop_playback(self):
        self.global_actions.stop_playback()

    def toggle_mute(self):
        self.global_actions.toggle_mute()

    def seek_forward(self):
        self.global_actions.seek_forward()

    def seek_backward(self):
        self.global_actions.seek_backward()

    def previous_track(self):
        self.global_actions.previous_track()

    def next_track(self):
        self.global_actions.next_track()

    def _on_current_track_index_changed(self, index: int):
        self._apply_now_playing_highlight(index)

    def _apply_now_playing_highlight(self, index: Optional[int] = None):
        if self.playlists_widget is None:
            return
        if index is None and hasattr(self.player_widget, 'player') and self.player_widget.player:
            index = self.player_widget.player.get_current_track_index()

        displayed_playlist = self.playlists_widget.playlist_view.current_playlist
        playing_playlist = getattr(self.player_widget.player, 'current_playlist', None) if hasattr(self.player_widget, 'player') else None

        if displayed_playlist is not None and playing_playlist is not None and displayed_playlist is playing_playlist:
            self.playlists_widget.playlist_view.update_now_playing(index)
        else:
            self.playlists_widget.playlist_view.update_now_playing(None)

    def open_bookmarks_dialog(self):
        self.global_actions.open_bookmarks_dialog()

    def open_goto_dialog(self):
        self.global_actions.open_goto_dialog()

    def volume_down(self):
        self.global_actions.volume_down()

    def volume_up(self):
        self.global_actions.volume_up()

    def show_hidden_tool(self):
        if self.active_tool_name and self.active_tool_name in self.tool_dialogs:
            dialog = self.tool_dialogs[self.active_tool_name]
            dialog.show_dialog()
            self.show_tool_button.setVisible(False)
            _announce_dialogs(
                _("Showing {title}").format(title=dialog.title)
            )
        
    def toggle_repeat(self):
        self.global_actions.toggle_repeat()

    def focus_next_widget(self):
        self.focus_nav.focus_next_widget()

    def focus_previous_widget(self):
        self.focus_nav.focus_previous_widget()

    def open_logs_viewer(self):
        dlg = LogsViewerDialog(self)
        dlg.exec()

    def restart_application(self, debug_mode: bool = False):
        from utilities.functions import set_restart_flag, set_restart_debug

        if debug_mode:
            reply = QMessageBox.warning(
                self,
                _("Enable Debug Mode?"),
                _(
                    "Debug mode is unstable and is known to crash. It should only "
                    "be used to diagnose a problem, not for normal playback.\n\n"
                    "Restart with debug mode enabled?"
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        set_restart_debug(debug_mode)
        set_restart_flag(True)
        QTimer.singleShot(0, self.close_application)

    def _find_device_index(self, player, device_name: str) -> int:
        if not device_name:
            return -1
        try:
            device_count = player.get_devices()
            for i in range(device_count):
                device_info = player.get_device(i)
                if device_info and device_info.name == device_name:
                    return i
        except Exception:
            pass
        return -1

    def apply_audio_device(self, device_name: str):

        try:

            if hasattr(self.player_widget, 'player') and self.player_widget.player:

                idx = self._find_device_index(self.player_widget.player, device_name)
                if idx >= 0:
                    self.player_widget.player.set_device(idx)
        except Exception as e:
            pass

        try:

            if hasattr(self.explorer_widget, '_player') and self.explorer_widget._player:

                idx = self._find_device_index(self.explorer_widget._player, device_name)
                if idx >= 0:
                    self.explorer_widget._player.set_device(idx)
        except Exception as e:
            pass

    def zoom_in(self):
        self._adjust_ui_zoom(1)

    def zoom_out(self):
        self._adjust_ui_zoom(-1)

    def toggle_toolbar_visibility(self):
        visible = not self.toolbar.isVisible()
        self.toolbar.setVisible(visible)
        prefs.prefs["show_toolbar"] = visible
        prefs.save()

    def toggle_statusbar_visibility(self):
        visible = not self.status_bar.isVisible()
        self.status_bar.setVisible(visible)
        prefs.prefs["show_statusbar"] = visible
        prefs.save()

    def toggle_panels_bar_visibility(self):
        visible = not self.panels_toolbar.isVisible()
        self.panels_toolbar.setVisible(visible)
        prefs.prefs["show_panels_bar"] = visible
        prefs.save()

    def open_add_download_dialog(self):
        from downloader.add_download_dialog import AddDownloadDialog
        dialog = AddDownloadDialog(self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        url, destination, filename = dialog.get_values()
        from utilities.formats import formats
        extension = os.path.splitext(filename)[1].lower().lstrip(".")
        supported = set(formats["audio"]) | set(formats["video"])
        if extension not in supported:
            # Not a direct-downloadable media file -- route through the
            # yt-dlp downloader, which handles streaming-site URLs.
            self.open_ytdlp_downloader_with_url(url)
            return
        downloader = self._get_shared_downloader()
        if destination:
            downloader.add_download(url, destination=destination, filename=filename)
        else:
            downloader.add_download(url, filename=filename)
        self.open_downloader()

    def _adjust_ui_zoom(self, delta):
        import app_init
        current = prefs.prefs.get("ui_zoom_level", 0)
        new_level = app_init.apply_ui_zoom(QApplication.instance(), current + delta)
        prefs.prefs["ui_zoom_level"] = new_level
        prefs.save()

    def open_preferences(self):

        audio_devices = []
        try:
            if hasattr(self.player_widget, 'player') and self.player_widget.player:

                device_count = self.player_widget.player.get_devices()
                for i in range(device_count):
                    device_info = self.player_widget.player.get_device(i)
                    if device_info and device_info.name:
                        audio_devices.append(device_info.name)
        except Exception:
            pass

        dialog = PreferencesDialog(self, audio_devices, self.apply_audio_device)
        dialog.preferences_saved.connect(self._apply_subtitle_style_prefs)
        dialog.exec()

    def _apply_subtitle_style_prefs(self, _saved_prefs):
        from player.core.subtitle_style import apply_saved_subtitle_style
        player = getattr(self.player_widget, "player", None)
        apply_saved_subtitle_style(player)
        try:
            self.player_widget.subtitles_widget.sync_mpv_state(
                player.get_subtitle_delay(), player.get_subtitle_visibility()
            )
        except Exception:
            pass
            
    def open_hotkeys(self):
        dialog = HotkeysDialog(self, reset_callback=self.reset_shortcuts_callback)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            _announce_dialogs(_("Hotkeys updated"))

    def open_touch_gestures(self):
        dialog = TouchGesturesDialog(self)
        dialog.applied.connect(lambda: _announce_dialogs(_("Touch gestures updated")))
        dialog.exec()

    # ------------------------------------------------------------------
    # About & Options menu actions
    # ------------------------------------------------------------------
    def open_about_dialog(self):
        dlg = AboutDialog(self)
        dlg.exec()

    def open_documentation(self):
        """Open the local documentation in the default web browser."""
        import webbrowser
        from pathlib import Path
        from utilities.functions import get_parent_dir, is_dev_mode
        from PySide6.QtWidgets import QMessageBox

        base = Path(get_parent_dir())
        lang = prefs.prefs.get("language", "en")
        if is_dev_mode():
            doc_path = base / "docs" / "build" / lang / "documentation.html"
        else:
            doc_path = base / "docs" / lang / "documentation.html"

        if not doc_path.exists():
            doc_path = base / "docs" / ("build" if is_dev_mode() else "") / "en" / "documentation.html"

        if doc_path.exists():
            webbrowser.open(doc_path.as_uri())
        else:
            QMessageBox.information(
                self,
                _("Documentation Not Found"),
                _("The documentation could not be found.\n\nPlease visit the project website for help."),
            )

    def check_for_updates(self):
        from update_checker import UpdateChecker
        checker = UpdateChecker.instance(self)
        checker.check_now(silent=False)

    def open_utility_download_dialog(self):
        from util_download_center import UtilityDownloadDialog
        dlg = UtilityDownloadDialog(
            downloader=self._get_shared_downloader(), parent=self
        )
        dlg.exec()

    def _get_shared_downloader(self) -> Downloader:
        return self.singleton_dialogs.get_shared_downloader()

    def _get_podcast_download_manager(self):
        from media_providers.podcasts.download_manager import PodcastDownloadManager
        from utilities.download_paths import podcast_download_dir
        if self.podcast_widget is None:
            return None
        return PodcastDownloadManager(
            self.podcast_widget.feed_mgr, self._get_shared_downloader(), podcast_download_dir())

    def play_podcast_episode(self, media_url: str, episode: dict):
        if not self.is_player_ready:
            self._run_when_player_ready(lambda: self.play_podcast_episode(media_url, episode))
            return
        self._save_active_podcast_progress()
        title = episode.get("title") or _("Untitled")
        show = episode.get("show_title") or ""
        metadata = {
            "podcast_episode_id": episode.get("episode_id", ""),
            "podcast_episode_title": title,
            "podcast_feed_url": episode.get("feed_url", ""),
            "podcast_resume_position": max(0.0, float(episode.get("resume_position") or 0)),
        }
        playlist = Playlist(title=show or title)
        playlist.add_entry(PlaylistEntry(
            location=media_url, title=title, artist=show, album=show, metadata=metadata
        ))
        _announce_playback(_("Loading podcast episode: {title}").format(title=title))
        signal_manager.media_info_message.emit(media_url)
        self.player_widget.load_playlist(playlist)
        if episode.get("from_beginning") and self.podcast_widget:
            self.podcast_widget.state_store.mark_played(
                episode["episode_id"], episode.get("feed_url", ""), title, played=False
            )
            self._podcast_progress_saved.pop(episode["episode_id"], None)
            self.podcast_widget.refresh_episode_status(episode["episode_id"])
        self.close_media_action.setEnabled(True)

    def queue_podcast_episode(self, media_url: str, episode: dict):
        title = episode.get("title") or _("Untitled")
        show = episode.get("show_title") or ""
        metadata = {
            "podcast_episode_id": episode.get("episode_id", ""),
            "podcast_episode_title": title,
            "podcast_feed_url": episode.get("feed_url", ""),
            "podcast_resume_position": max(0.0, float(episode.get("resume_position") or 0)),
        }
        entry = PlaylistEntry(
            location=media_url, title=title, artist=show, album=show, metadata=metadata
        )
        if not self.player_widget or not self.player_widget.append_to_current_playlist(entry):
            self.play_podcast_episode(media_url, episode)
            return
        if episode.get("from_beginning") and self.podcast_widget:
            episode_id = episode.get("episode_id", "")
            self.podcast_widget.state_store.mark_played(
                episode_id, episode.get("feed_url", ""), title, played=False
            )
            self._podcast_progress_saved.pop(episode_id, None)
            self.podcast_widget.refresh_episode_status(episode_id)
        _announce_playback(_("Added podcast episode to Up Next: {title}").format(title=title))

    def _on_podcast_progress(self, progress: dict, force=False):
        if not self.podcast_widget:
            return
        key = progress.get("episode_id")
        if not key:
            return
        try:
            position = max(0.0, float(progress.get("position") or 0))
            duration = max(0.0, float(progress.get("duration") or 0))
        except (TypeError, ValueError, OverflowError):
            return
        now = time.monotonic()
        force = force or bool(progress.get("force"))
        previous_time, previous_position = self._podcast_progress_saved.get(key, (0.0, 0.0))
        complete = duration > 0 and position >= duration * 0.9
        if complete and previous_time and previous_position >= duration * 0.9 and now - previous_time < 30:
            return
        if not force and not complete and now - previous_time < 10 and abs(position - previous_position) < 20:
            return
        self.podcast_widget.state_store.record_progress(
            key, progress.get("feed_url", ""), progress.get("title", ""), position, duration
        )
        self._podcast_progress_saved[key] = (now, position)
        self.podcast_widget.refresh_episode_status(key)

    def _save_active_podcast_progress(self):
        if self.player_widget is not None:
            self.player_widget.save_podcast_progress()

    def queue_podcast_episode_download(self, feed_url: str, entry):
        manager = self._get_podcast_download_manager()
        if manager is None:
            return
        item = manager.queue_episode(feed_url, entry)
        if item:
            _announce_downloads(_("Queued episode for download: {title}").format(title=item.filename))
        else:
            _announce_downloads(_("Could not find a downloadable media link for this episode"))

    def queue_podcast_all_download(self, feed_url: str):
        manager = self._get_podcast_download_manager()
        if manager is None:
            return
        items = manager.queue_all_unqueued(feed_url)
        _announce_downloads(
            _("Queued {count} episode(s) for download").format(count=len(items))
        )

    def open_downloader(self):
        self.singleton_dialogs.open_downloader()

    def _show_minimized_downloader(self):
        self.singleton_dialogs.show_minimized_downloader()

    def open_ytdlp_downloader(self):
        self.singleton_dialogs.open_ytdlp_downloader()

    def open_ytdlp_downloader_with_url(self, url: str):
        self.singleton_dialogs.open_ytdlp_downloader(url=url)

    def open_ytdlp_link_file(self):
        self.singleton_dialogs.open_ytdlp_link_file()

    def _show_minimized_ytdlp(self):
        self.singleton_dialogs.show_minimized_ytdlp()

    def catalog_folder(self, path: str):
        self.singleton_dialogs.catalog_folder(path)

    def queue_folder_for_catalog(self, path: str):
        self.singleton_dialogs.queue_folder_for_catalog(path)

    def rebuild_catalog(self):
        self.singleton_dialogs.rebuild_catalog()

    def clear_explorer_search_history(self):
        """Clear both the persisted search history and the live Explorer
        search box's dropdown, if it's currently constructed."""
        if self.explorer_widget is not None:
            self.explorer_widget.clear_search_history()

    def _show_minimized_catalog(self):
        self.singleton_dialogs.show_minimized_catalog()

    def open_manage_database(self):
        self.singleton_dialogs.open_manage_database()

    def _show_minimized_manage_database(self):
        self.singleton_dialogs.show_minimized_manage_database()

    def hide_to_tray(self, *, notify=True):
        if self.tray and self.tray.is_available():
            self.dock_manager.save_dock_session()
            self.tray.hide_window_to_tray(notify=notify)
        else:
            self.showMinimized()

    def toggle_window_visibility(self):
        if self.tray:
            self.tray.toggle_window_visibility()
        else:
            if self.isVisible() and not self.isMinimized():
                self.hide()
            else:
                self.show()
                self.raise_()
                self.activateWindow()

    @Slot(str)
    def handle_external_launch(self, path: str):
        self.bring_to_front()
        if path:
            self.load_external_path(path)

    def bring_to_front(self):
        if self.tray and self.tray.is_available():
            self.tray.show_window()
            return
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()
    
    def get_active_tool_names(self):
        active_tools = []
        for tool_name, dialog in self.tool_dialogs.items():
            if dialog.is_tool_active():
                active_tools.append(dialog.title)
        return active_tools

    def confirm_close_with_active_tools(self):
        active_tools = self.get_active_tool_names()
        if not active_tools:
            return True

        tools_text = "\n".join(f"• {tool}" for tool in active_tools)
        reply = QMessageBox.question(
            self,
            _("Active Tools"),
            _("The following tools are currently active:\n{tools}\n\nClosing the application will stop these processes. Do you want to continue?").format(
                tools=tools_text
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        return reply == QMessageBox.StandardButton.Yes

    def close_application(self, *, confirm=True):
        if self._quitting:
            return True
        if confirm and not get_restart_flag() and not self.confirm_close_with_active_tools():
            return False

        self._quitting = True
        self.dock_manager.save_dock_session()
        prefs.save_runtime_prefs()
        if self.player_widget is not None:
            self._save_active_podcast_progress()
            self.player_widget.save_playback_session()
            self.player_widget.casting.disconnect_tv(False, shutdown=True)
        if self.tray:
            self.tray.cleanup()
        if self.radio_widget:
            self.radio_widget.close()
        if self.podcast_widget:
            self.podcast_widget.close()
        self._shutdown_multi_device_capture()
        for dialog in list(self.tool_dialogs.values()):
            dialog.close()

        QApplication.quit()
        return True

    def _shutdown_multi_device_capture(self):
        # Explicit rather than relying on ToolDialog.close() above: this
        # ffmpeg-process-per-source engine needs each capture gracefully
        # terminated (and any paused segments concatenated) before the app
        # process exits, not just asked to stop and left running in the
        # background - and QApplication.quit() a few lines down tears down
        # the process regardless of whether a ToolDialog.closeEvent() (which
        # warns and ignores the close while a tool is "active") let its own
        # dialog.close() above actually succeed.
        dialog = self.tool_dialogs.get("multi_device_capture")
        if dialog is not None and hasattr(dialog.tool_widget, "engine"):
            dialog.tool_widget.engine.shutdown()
        
    def showEvent(self, event):
        super().showEvent(event)
        self.dock_manager._schedule_clamp_to_screen()

    def _restore_bar_visibility(self):
        # Runs after restoreState() so Qt's own toolbar/dock restoration
        # doesn't override the saved bar visibility prefs. The status bar
        # isn't part of QMainWindow saveState() at all, so it needs this
        # regardless of ordering.
        if not prefs.prefs.get("show_toolbar", True):
            self.toolbar.setVisible(False)
        if not prefs.prefs.get("show_statusbar", True):
            self.status_bar.setVisible(False)
        if not prefs.prefs.get("show_panels_bar", True):
            self.panels_toolbar.setVisible(False)

    def show_or_maximize(self):
        # A totally fresh install has no saved window_geometry to restore,
        # so it falls back to the hardcoded resize(1400, 900) from __init__ -
        # which has no screen-fit clamping at all, unlike restoreGeometry()
        # (see restore_window_state()/clamp_to_screen()), and could already
        # exceed a smaller screen before any dock has even been toggled.
        if getattr(self.dock_manager, 'had_saved_geometry', False):
            self.show()
            return

        # Not self.showMaximized() - that's a documented Qt bug (QTBUG-38756):
        # called from code rather than by the user clicking the maximize
        # button, it can miscalculate available space relative to the
        # taskbar, pushing bottom content like the status bar behind it even
        # though the window otherwise looks maximized. Simulating the same
        # full-screen appearance manually, the same frame-aware way
        # clamp_to_screen() already does, sidesteps the bug entirely.
        self.show()
        QApplication.processEvents()
        screen = self.screen()
        if screen is None:
            self.showMaximized()
            return
        available = screen.availableGeometry()
        frame = self.frameGeometry()
        geo = self.geometry()
        frame_extra_w = frame.width() - geo.width()
        frame_extra_h = frame.height() - geo.height()
        self.resize(available.width() - frame_extra_w, available.height() - frame_extra_h)
        self.move(available.left(), available.top())

    def closeEvent(self, event):
        if self._quitting:
            event.accept()
        elif (not get_restart_flag() and prefs.prefs["minimize_to_tray_on_close"]
              and self.tray and self.tray.is_available()):
            event.ignore()
            self.hide_to_tray()
        elif self.close_application():
            event.accept()
        else:
            event.ignore()

    def cli_load_file(self, ipc_msg_data:dict[str, str]):
        path = ipc_msg_data.get("msg_data", "")
        if path:
            self.load_external_path(path)

    def load_external_path(self, path: str):
        if not self.is_player_ready:
            self._pending_external_paths.append(path)
            return
        if is_external_media_url(path):
            self.play_url(path)
        elif os.path.isdir(path):
            self.load_folder_as_playlist(path)
        else:
            self.play_file(path)

    def _replay_pending_external_path(self):
        paths = self._pending_external_paths
        self._pending_external_paths = []
        for path in paths:
            self.load_external_path(path)

    def _run_when_player_ready(self, callback):
        if self.is_player_ready:
            callback()
        else:
            self._pending_player_actions.append(callback)

    def _run_pending_player_actions(self):
        actions = self._pending_player_actions
        self._pending_player_actions = []
        for callback in actions:
            callback()

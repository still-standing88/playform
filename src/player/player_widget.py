import os
import datetime as dt
import time
import logging
from typing import Optional, Dict
import utilities.mpv_bootstrap
import media_core.av_play as av_play

from PySide6.QtWidgets import (QWidget, QLayout, QVBoxLayout, QHBoxLayout, QSplitter,
                               QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSlider, QSpinBox,
                               QScrollArea, QFrame, QApplication, QSizePolicy)
from PySide6.QtGui import QCloseEvent, QFont, QPalette, QColor, QShortcut
from PySide6.QtCore import Qt, Signal, QTimer, QSize, Slot

from app_config import prefs
from app_db import app_settings
from .player_controls import PlayerControls
from .widgets.subtitles_widget import SubtitlesWidget
from .widgets.video_display_widget import VideoDisplayWidget
from .core.cast_controller import CastController
from .core.touch_actions import PlayerTouchActions
from .timeline import SegmentTimelineWidget
from gui_controls.player_key_event_filter import KeyEventFilter
from gui_controls.toggle_button import ToggleButton
from gui_controls.accordion import Accordion
from .core.subtitles import SubtitleManager
from .widgets.filters_widget import FiltersWidget
from .widgets.video_effects_widget import VideoEffectsWidget
from .widgets.chapters_widget import ChaptersWidget
from .widgets.equalizer_widget import EqualizerWidget
from .widgets.audio_filters_widget import AudioFiltersWidget
from .widgets.audio_sync_widget import AudioSyncWidget
from .core.lazy_playlist_player import LazyPlaylistPlayer
from .core.player_init import init_mpv_player
from .core.player_shortcuts import PlayerShortcuts
from .core.timeline_sync import TimelineSyncController
from .core.track_metadata_loader import TrackMetadataLoader
from .core.track_info_dialogs import TrackInfoDialogs
from .dialogs.playback_views_dialog import PlaybackQueueDialog, PlaylistViewDialog
from app_constance.styles import player_widget_style

from utilities.functions import get_app_path, get_parent_dir
from utilities.media_utils import (
    format_time, seconds_to_microseconds, get_media_files_from_directory, is_external_media_url,
)
from utilities.formats import formats as media_formats
from utilities import signal_manager
from utilities.announcement_categories import AnnouncementCategory


def _announce(text):
    signal_manager.announce(text, AnnouncementCategory.PLAYBACK)


def _display_name(location: str) -> str:
    """basename() on a resolved streaming URL yields the query-string garbage
    of a videoplayback path, so fall back to the host for URLs."""
    if not location:
        return ""
    if av_play.is_url(location):
        from urllib.parse import urlparse
        try:
            return urlparse(location).hostname or location
        except Exception:
            return location
    return os.path.basename(location)


LayoutType = QVBoxLayout | QHBoxLayout

logger = logging.getLogger(__name__)


class PlayerWidget(QWidget):

    PLAYBACK_SESSION_KEY = "last_playback_session"

    playbackStateChanged = Signal(bool)
    muteStateChanged = Signal(bool)
    mediaAvailable = Signal(bool)
    repeatModeChanged = Signal(int)
    currentTrackIndexChanged = Signal(int)
    podcastProgressChanged = Signal(object)
    queueChanged = Signal()
    _trackEndedFromMonitor = Signal(int)
    _queueChangedFromMonitor = Signal()
    _reverseStoppedFromMonitor = Signal()
    _fileLoadedFromMpv = Signal()
    _fileEndedFromMpv = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        # Stored explicitly because a dock's content widget gets reparented
        # internally by Qt (and again if the dock is later floated), so
        # self.window() no longer reliably resolves back to MainWindow.
        self._main_window = parent
        self.is_seeking = False
        self._last_known_state = av_play.AVPlaybackState.AV_STATE_NOTHING
        self._last_muted: Optional[bool] = None
        self._had_media = False
        self._ui_reset_done = False
        self._shortcuts:Dict[str, QShortcut] = {}
        self._key_event_filter = KeyEventFilter(self)
        self._last_subtitle_text: Optional[str] = None
        # Resume-from-last-position should only apply to a file the user
        # explicitly opened (menu/toolbar "Open File", the built-in Explorer,
        # or Recents/Favorites) -- not to playlist entries mpv advances into
        # on its own, and not to a repeat-loop reloading the same file.
        # load_file() (the single-file-open entry point shared by all of
        # those) stamps the path it's about to open here; seek_to_last()
        # (fired off every mpv file-loaded event, including track-advance
        # and repeat) only resumes when the just-loaded file matches, then
        # clears it so later file-loaded events for that same session don't
        # resume again.
        self._resume_pending_path: Optional[str] = None
        self._pending_session_seek = None
        self._last_playback_session = None
        self._last_loaded_playback_path = None

        self._shortcuts_ctrl = PlayerShortcuts(self)
        self._timeline_sync = TimelineSyncController(self)
        self._track_loader = TrackMetadataLoader(self)
        self._info_dialogs = TrackInfoDialogs(self)

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.setup_ui()
        self.layout_widgets()

        self.player:LazyPlaylistPlayer = LazyPlaylistPlayer()
        self.subtitle_manager = SubtitleManager()
        self._loading = False


        self._init_player()
        self.casting = CastController(self, _announce)
        self.connect_signals()
        self.apply_styles()
        self.set_shortcuts()
        self._install_event_filters()

        self._touch_actions = PlayerTouchActions(self)

    def setup_ui(self):
        self.player_controls = PlayerControls(self)
        self.video_display = VideoDisplayWidget(parent = self, on_close_callback=self._update_fullscreen_state)
        self.timeline = SegmentTimelineWidget(self)
        self.timeline.setAccessibleDescription(_("Segment Timeline Widget"))

        self.subtitles_widget = SubtitlesWidget(self)
        self.filters_widget = FiltersWidget(self)
        self.video_effects_widget = VideoEffectsWidget(self)
        self.chapters_widget = ChaptersWidget(self)
        self.equalizer_widget = EqualizerWidget(self)
        self.audio_filters_widget = AudioFiltersWidget(self)
        self.audio_sync_widget = AudioSyncWidget(self)
        self.side_accordion = Accordion(self)
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal, self)

        # Placed directly above the accordion it hides, rather than in the
        # far-away playback controls row - the button and the panel it
        # affects should be visually next to each other.
        self.toggle_accordion_btn = ToggleButton(_("Hide Side Panel"), self)
        self.toggle_accordion_btn.setToolTip(_("Hide/Show Side Panel"))


        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.show_path_context_menu)

        # No media loaded yet at construction time -- start these disabled
        # rather than waiting for the first mediaAvailable(False) emission,
        # which only ever fires on a True->False edge.
        self.filters_widget.set_media_available(False)
        self.video_effects_widget.set_media_available(False)
        self.audio_filters_widget.set_media_available(False)

    def layout_widgets(self):
        self.main_layout = QHBoxLayout(self)
        self.main_layout.setContentsMargins(5, 5, 5, 5)

        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(5)

        media_content = QWidget()
        media_layout = QVBoxLayout(media_content)
        media_layout.setContentsMargins(0, 0, 0, 0)
        media_layout.setSpacing(5)
        media_layout.addWidget(self.video_display, 2)
        media_layout.addWidget(self.timeline)
        # Reserve space for playback controls before the display/timeline.
        self.media_scroll = QScrollArea(self)
        self.media_scroll.setWidgetResizable(True)
        self.media_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.media_scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.media_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.media_scroll.setWidget(media_content)
        left_layout.addWidget(self.media_scroll, 1)
        # On very short screens even the controls' wrapped rows can exceed
        # the dock. Keep them intact and scroll instead of clipping them.
        self.player_controls.layout().setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.controls_scroll = QScrollArea(self)
        self.controls_scroll.setWidgetResizable(True)
        self.controls_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.controls_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.controls_scroll.setWidget(self.player_controls)
        left_layout.addWidget(self.controls_scroll)
        self.video_display.set_position_info(media_layout, 0)

        self.side_accordion.add_section(_("Chapters"), self.chapters_widget)
        self.side_accordion.add_section(_("Subtitles"), self.subtitles_widget)
        self.side_accordion.add_section(_("Equalizer"), self.equalizer_widget)
        self.side_accordion.add_section(_("Color Adjustments"), self.filters_widget)
        self.side_accordion.add_section(_("Video Effects"), self.video_effects_widget)
        self.side_accordion.add_section(_("Audio Filters"), self.audio_filters_widget)
        self.side_accordion.add_section(_("Audio Sync"), self.audio_sync_widget)

        # The accordion has no bounded height of its own - with several
        # sections' content stacked open, its total height can exceed the
        # dock's available space, silently pushing whatever's open (e.g.
        # Audio Filters, the last section) below the visible area with no
        # way to reach it. A scroll area bounds it instead of letting it
        # overflow the player container.
        self.accordion_scroll = QScrollArea(self)
        self.accordion_scroll.setWidget(self.side_accordion)
        self.accordion_scroll.setWidgetResizable(True)
        self.side_accordion.layout().setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.accordion_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.accordion_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        # A floor on its own height still matters even as a side pane -
        # main_splitter gives every pane the full row height, but that row
        # height is itself bounded below by the tallest pane's minimum, so
        # this still competes for vertical space if it's ever the biggest
        # minimum in the row (same reasoning as before, just no longer
        # needing to *also* stack on top of the video/timeline/controls
        # column, which was the actual source of the combined-minimum
        # overflow this floor was originally added to guard against).
        self.accordion_scroll.setMinimumHeight(self.IDEAL_ACCORDION_FLOOR)

        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(4)

        accordion_header_layout = QHBoxLayout()
        accordion_header_layout.setContentsMargins(0, 0, 0, 0)
        accordion_header_layout.addStretch()
        accordion_header_layout.addWidget(self.toggle_accordion_btn)

        right_layout.addLayout(accordion_header_layout, 0)
        right_layout.setAlignment(accordion_header_layout, Qt.AlignmentFlag.AlignTop)
        right_layout.addWidget(self.accordion_scroll, 1)

        self.main_splitter.addWidget(left_widget)
        self.main_splitter.addWidget(right_widget)

        # side_accordion used to be stacked below video/timeline/controls
        # in left_layout instead of here - main_splitter (already set up
        # for exactly this, right down to sizes/stretch factors for two
        # panes) just never got a second widget added to it. Putting the
        # accordion here instead means it competes with video for *width*,
        # which this app generally has more of to spare than height, rather
        # than adding its own height on top of everything else in the
        # column below it - the actual reason the combined minimum height
        # could exceed a small screen in the first place.
        self.main_splitter.setSizes([800, 300])
        self.main_splitter.setStretchFactor(0, 1)
        self.main_splitter.setStretchFactor(1, 0)
        self.main_splitter.setCollapsible(0, False)
        self.main_splitter.setCollapsible(1, True)

        self.main_layout.addWidget(self.main_splitter)

    def _init_player(self):
        init_mpv_player(self)

    def connect_signals(self):
        # The AVPlayer playlist monitor invokes the track-end callback from its
        # own background thread; routing it through a Qt signal instead of
        # calling _update_current_track directly marshals the widget updates
        # onto the GUI thread via Qt's queued cross-thread delivery.
        self._trackEndedFromMonitor.connect(self._update_current_track)
        self._queueChangedFromMonitor.connect(self.queueChanged)
        self._reverseStoppedFromMonitor.connect(self._on_reverse_stopped_from_monitor)
        self._fileLoadedFromMpv.connect(self._on_file_loaded)
        self._fileEndedFromMpv.connect(self._on_mpv_file_ended)
        # mpv provides chapters and embedded subtitles after opening the file.
        self._fileLoadedFromMpv.connect(self._track_loader.load_subtitles_for_current_track)
        self._fileLoadedFromMpv.connect(self._cast_loaded_track)

        self.player.set_queue_changed_callback(self._queueChangedFromMonitor.emit)

        self.toggle_accordion_btn.actuated.connect(self._on_accordion_panel_toggled)
        self.player_controls.playPauseClicked.connect(self._on_play_pause_clicked)
        self.player_controls.muteUnmuteClicked.connect(self._on_mute_unmute_clicked)
        self.player_controls.forwardClicked.connect(self._on_forward_clicked)
        self.player_controls.backwardClicked.connect(self._on_backward_clicked)
        self.player_controls.previousClicked.connect(self._on_previous_clicked)
        self.player_controls.nextClicked.connect(self._on_next_clicked)
        self.player_controls.repeatClicked.connect(self._on_repeat_clicked)
        self.player_controls.shuffleClicked.connect(self._on_shuffle_clicked)

        self.player_controls.seekChanged.connect(self._on_seek_changed)
        self.player_controls.seekPressed.connect(self._on_seek_pressed)
        self.player_controls.seekReleased.connect(self._on_seek_released)
        self.player_controls.volumeChanged.connect(self._on_volume_changed)

        self.player_controls.volumeUpRequested.connect(self._on_volume_up)
        self.player_controls.volumeDownRequested.connect(self._on_volume_down)
        self.player_controls.jumpToBeginningRequested.connect(self._on_jump_to_beginning)
        self.player_controls.jumpToEndRequested.connect(self._on_jump_to_end)
        self.player_controls.stopRequested.connect(self._on_stop)
        self.player_controls.speedChanged.connect(self._on_speed_changed)
        self.player_controls.fullscreenToggled.connect(self._on_fullscreen_toggled)
        self.player_controls.timeUpdateRequested.connect(self._update_player_state)
        self.timeline.segmentAdded.connect(self._timeline_sync.on_segment_added)
        self.timeline.segmentUpdated.connect(self._timeline_sync.on_segment_updated)
        self.timeline.segmentRemoved.connect(self._timeline_sync.on_segment_removed)
        self.timeline.segmentSelected.connect(self._timeline_sync.on_segment_selected)
        self.timeline.markerAdded.connect(self._timeline_sync.on_marker_added)
        self.timeline.markerMoved.connect(self._timeline_sync.on_marker_moved)
        self.timeline.markerRemoved.connect(self._timeline_sync.on_marker_removed)
        self.timeline.markerSelected.connect(self._timeline_sync.on_marker_selected)
        self.player_controls.aspectRatioChanged.connect(self._on_aspect_ratio_changed)
        self.player_controls.scaleChanged.connect(self._on_scale_changed)
        self.player_controls.rotateChanged.connect(self._on_rotate_changed)
        self.player_controls.flipHorizontalToggled.connect(self._on_flip_horizontal_toggled)
        self.player_controls.flipVerticalToggled.connect(self._on_flip_vertical_toggled)
        self.player_controls.panChanged.connect(self._on_pan_changed)
        self.mediaAvailable.connect(self.filters_widget.set_media_available)
        self.mediaAvailable.connect(self.video_effects_widget.set_media_available)
        self.mediaAvailable.connect(self.audio_filters_widget.set_media_available)
        self.player_controls.screenshotRequested.connect(self._on_screenshot)
        self.player_controls.reverseToggled.connect(self._on_reverse_toggled)
        self.player_controls.playlistViewClicked.connect(self.show_playlist_dialog)
        self.player_controls.queueViewClicked.connect(self.show_queue_dialog)
        self.queueChanged.connect(self._on_queue_changed)
        self.player.signals.extraction_started.connect(self._on_url_extraction_started)
        self.player.signals.extraction_complete.connect(self._on_url_extraction_complete)
        self.player.signals.extraction_failed.connect(self._on_url_extraction_failed)
        self.chapters_widget.chapterActivated.connect(self._track_loader.on_chapter_activated)
        self.subtitles_widget.languageSelected.connect(self._track_loader.on_subtitle_language_selected)
        self.subtitles_widget.trackSelected.connect(self._track_loader.on_subtitle_track_selected)
        self.subtitles_widget.delayChanged.connect(self._track_loader.on_subtitle_delay_changed)
        self.subtitles_widget.visibilityToggled.connect(self._track_loader.on_subtitle_visibility_toggled)
        self.subtitles_widget.seekRequested.connect(self._track_loader.on_subtitle_seek)

    def apply_theme_styles(self):
        self.setStyleSheet(player_widget_style())

    apply_styles = apply_theme_styles

    def refresh_ui_layout(self):
        self.player_controls.refresh_ui_layout()
        self._sync_controls_scroll_height()

    def _sync_controls_scroll_height(self):
        self.controls_scroll.setMaximumHeight(self.player_controls.sizeHint().height())
        self.controls_scroll.updateGeometry()

    @Slot(bool)
    def _on_accordion_panel_toggled(self, hidden):
        was_hidden = not self.accordion_scroll.isVisible()
        self.accordion_scroll.setVisible(not hidden)
        if hidden:
            # Hiding the scroll area alone leaves the splitter pane at the
            # width it was last given, so the video never reclaims it.
            if not was_hidden:
                self._accordion_pane_width = max(self.main_splitter.sizes()[1],
                                                 self.IDEAL_ACCORDION_WIDTH)
            # Collapsed to an arrow so the pane shrinks to a thin strip; the
            # full label would hold ~230px of width open on its own.
            self.toggle_accordion_btn.setText("\u00ab")
            self.toggle_accordion_btn.setToolTip(_("Show Side Panel"))
            self.toggle_accordion_btn.setAccessibleName(_("Show Side Panel"))
        else:
            self.toggle_accordion_btn.setText(_("Hide Side Panel"))
            self.toggle_accordion_btn.setToolTip(_("Hide Side Panel"))
            self.toggle_accordion_btn.setAccessibleName(_("Hide Side Panel"))

        total = sum(self.main_splitter.sizes())
        if hidden:
            keep = self.toggle_accordion_btn.sizeHint().width() + 12
        else:
            keep = getattr(self, "_accordion_pane_width", self.IDEAL_ACCORDION_WIDTH)
        self.main_splitter.setSizes([max(0, total - keep), keep])

    @Slot()
    def _on_play_pause_clicked(self):
        instance = self.player.primary_instance
        if not instance:
            return
        try:
            state = instance.get_playback_state()
            if state == av_play.AVPlaybackState.AV_STATE_PLAYING:
                instance.pause()
                self.player_controls.save_last_position()
            else:
                # Any non-playing state (STOPPED, PAUSED, or NOTHING -- e.g.
                # right after a track hit EOF and mpv went idle) should
                # resume/restart playback; instance.play() already handles
                # reloading the file when the backend is idle.
                instance.play()
        except av_play.AVError as e:
            msg = _("Playback error: {details}").format(details=getattr(e, 'message', str(e)))
            QMessageBox.critical(self, _("Playback Error"), msg)

    @Slot()
    def _on_mute_unmute_clicked(self):
        instance = self.player.primary_instance
        if not instance:
            return
        try:
            state = instance.get_mute_state()
            if state == av_play.AVMuteState.AV_AUDIO_MUTED:
                instance.unmute()
            else:
                instance.mute()
        except av_play.AVError as e:
            msg = _("Mute error: {details}").format(details=getattr(e, 'message', str(e)))
            QMessageBox.critical(self, _("Mute Error"), msg)

    @Slot()
    def _on_forward_clicked(self):
        if self.player:
            self.player_controls._is_user_seeking = True
            self.player.forward(prefs.prefs["offset"]["seek"])
            self.player_controls._is_user_seeking = False

    @Slot()
    def _on_backward_clicked(self):
        if self.player:
            self.player_controls._is_user_seeking = True
            self.player.backward(prefs.prefs["offset"]["seek"])
            self.player_controls._is_user_seeking = False

    @Slot()
    def _on_previous_clicked(self):
        if self.player:
            self.player.previous()
            self._update_current_track(self.player.get_current_track_index())

    @Slot()
    def _on_next_clicked(self):
        if self.player:
            self.player.next()
            self._update_current_track(self.player.get_current_track_index())

    @Slot()
    def _on_repeat_clicked(self):
        current_mode = self.player.get_playlist_repeat_mode()

        if current_mode == av_play.AVPlaylistRepeatMode.REPEAT_ONE:
            new_mode = av_play.AVPlaylistRepeatMode.REPEAT_ALL
            self.player_controls.set_repeat_mode("all")
            prefs.prefs["repeat_mode"] = 1
        elif current_mode == av_play.AVPlaylistRepeatMode.REPEAT_ALL:
            new_mode = av_play.AVPlaylistRepeatMode.REPEAT_OFF
            self.player_controls.set_repeat_mode("off")
            prefs.prefs["repeat_mode"] = 0
        else:
            new_mode = av_play.AVPlaylistRepeatMode.REPEAT_ONE
            self.player_controls.set_repeat_mode("one")
            prefs.prefs["repeat_mode"] = 2
        self.player.set_playlist_repeat_mode(new_mode)
        self.repeatModeChanged.emit(prefs.prefs["repeat_mode"])
        try:
            prefs.save()
        except Exception:
            pass

    @Slot()
    def _on_shuffle_clicked(self):
        current_mode = self.player.get_playlist_shuffle_mode()

        if current_mode == av_play.AVPlaylistShuffleMode.SHUFFLE:
            new_mode = av_play.AVPlaylistShuffleMode.SEQUENTIAL
            self.player_controls.set_shuffle_state(False)
            prefs.prefs["shuffle"] = False
        else:
            new_mode = av_play.AVPlaylistShuffleMode.SHUFFLE
            self.player_controls.set_shuffle_state(True)
            prefs.prefs["shuffle"] = True
        self.player.set_playlist_shuffle_mode(new_mode)
        try:
            prefs.save()
        except Exception:
            pass

    @Slot(int)
    def _on_seek_changed(self, position):
        if self.player.primary_instance is not None:
            # Slider maximum already tracks the duration (set_seek_range
            # each tick); a blocking get_length() round-trip per drag tick
            # queued extra mpv commands behind the seeks themselves.
            length = self.player_controls.seek_slider.maximum()
            self.player_controls.set_time_text(f"{format_time(position)} / {format_time(length)}")
            self.is_seeking = True
            self.set_position()
            self.is_seeking = False

    def _on_seek_pressed(self):
        self.is_seeking = True
        self.player_controls._is_user_seeking = True

    def _on_seek_released(self):
        self.is_seeking = False
        self.player_controls._is_user_seeking = False
        self.set_position()

    def set_position(self):
        instance = self.player.primary_instance
        if instance:
            try:
                position = self.player_controls.get_seek_position()
                instance.set_position(position)
            except av_play.AVError as e:
                msg = _("Seek error: {details}").format(details=getattr(e, 'message', str(e)))
                QMessageBox.critical(self, _("Seek Error"), msg)

    @Slot(int)
    def _on_volume_changed(self, volume):
        instance = self.player.primary_instance
        if instance:
            try:
                instance.set_volume(float(volume))
                if not self.player.remote:
                    prefs.prefs["player_volume"] = volume
                    prefs.save()
            except av_play.AVError as e:
                msg = _("Volume error: {details}").format(details=getattr(e, 'message', str(e)))
                QMessageBox.critical(self, _("Volume Error"), msg)

    @Slot()
    def _on_volume_up(self):
        instance = self.player.primary_instance
        if instance:
            try:
                current_volume = instance.get_volume()
                new_volume = min(300, current_volume + prefs.prefs["offset"]["volume"])
                instance.set_volume(new_volume)
                if not self.player.remote:
                    prefs.prefs["player_volume"] = new_volume
                    prefs.save()
            except av_play.AVError as e:
                msg = _("Volume error: {details}").format(details=getattr(e, 'message', str(e)))
                QMessageBox.critical(self, _("Volume Error"), msg)

    def _on_volume_down(self):
        instance = self.player.primary_instance
        if instance:
            try:
                current_volume = instance.get_volume()
                new_volume = max(0, current_volume - prefs.prefs["offset"]["volume"])
                instance.set_volume(new_volume)
                if not self.player.remote:
                    prefs.prefs["player_volume"] = new_volume
                    prefs.save()
            except av_play.AVError as e:
                msg = _("Volume error: {details}").format(details=getattr(e, 'message', str(e)))
                QMessageBox.critical(self, _("Volume Error"), msg)

    @Slot()
    def _on_jump_to_beginning(self):
        instance = self.player.primary_instance
        if instance:
            try:
                instance.set_position(0)
            except av_play.AVError as e:
                msg = _("Seek error: {details}").format(details=getattr(e, 'message', str(e)))
                QMessageBox.critical(self, _("Seek Error"), msg)

    @Slot()
    def _on_jump_to_end(self):
        instance = self.player.primary_instance
        if instance:
            try:
                length = instance.get_length()
                instance.set_position(length )
            except av_play.AVError as e:
                msg = _("Seek error: {details}").format(details=getattr(e, 'message', str(e)))
                QMessageBox.critical(self, _("Seek Error"), msg)

    def _seek_to_percent(self, percent: int):
        instance = self.player.primary_instance
        if instance:
            try:
                length = instance.get_length()
                if length <= 0:
                    return
                instance.set_position(int(length * percent / 100))
            except av_play.AVError as e:
                msg = _("Seek error: {details}").format(details=getattr(e, 'message', str(e)))
                QMessageBox.critical(self, _("Seek Error"), msg)

    @Slot()
    def _on_stop(self):
        instance = self.player.primary_instance
        if instance:
            try:
                self.save_podcast_progress()
                self._capture_session_position()
                self.player_controls.save_last_position()
                instance.stop()
            except av_play.AVError as e:
                msg = _("Stop error: {details}").format(details=getattr(e, 'message', str(e)))
                QMessageBox.critical(self, _("Stop Error"), msg)

    @Slot(float)
    def _on_speed_changed(self, speed):
        self.player.set_playback_speed(speed)

    @Slot(str)
    def _on_aspect_ratio_changed(self, ratio: str):
        self.player.set_aspect_ratio(ratio)

    @Slot(float)
    def _on_scale_changed(self, scale: float):
        self.player.set_scale(scale)

    @Slot(int)
    def _on_rotate_changed(self, degrees: int):
        self.player.set_video_rotate(degrees)

    @Slot(bool)
    def _on_flip_horizontal_toggled(self, enabled: bool):
        self.player.set_flip_horizontal(enabled)

    @Slot(bool)
    def _on_flip_vertical_toggled(self, enabled: bool):
        self.player.set_flip_vertical(enabled)

    @Slot(float, float)
    def _on_pan_changed(self, pan_x: float, pan_y: float):
        self.player.set_video_pan(pan_x, pan_y)

    @Slot(bool)
    def _on_fullscreen_toggled(self, enabled):
        self.player_controls.set_fullscreen_state(enabled)
        old_window = int(self.video_display.winId())
        self.video_display.set_fullscreen(enabled, self.casting.screen)
        if not enabled and self.casting.screen is not None:
            self.casting.screen = None
            self.casting.activeChanged.emit(False)
        try:
            window = int(self.video_display.winId())
            if window != old_window:
                self.player.set_window(window)
            self.player.set_fullscreen(enabled)
        except Exception:
            pass

    def _on_reverse_toggled(self, enabled):
        if self.player.remote:
            self.player_controls.sync_reverse_state(False)
            return
        if self.player:
            try:
                self.player.set_reverse_playback(enabled)
            except Exception:
                pass

    def _on_reverse_stopped_from_monitor(self):
        # The monitor thread (AVPlayer._monitor_playback, background
        # thread) noticed reverse playback ran off the start of the track
        # and cleared its own bookkeeping flag, but it doesn't touch mpv
        # directly (that's backend-specific and stays out of the
        # backend-agnostic base class) -- set_reverse_playback(False) here
        # actually flips play-direction back to forward and does the
        # recovery re-seek. sync_reverse_state just updates the checkbox
        # without re-emitting reverseToggled (which would loop back here).
        if self.player:
            try:
                self.player.set_reverse_playback(False)
            except Exception:
                pass
        self.player_controls.sync_reverse_state(False)

    def _on_screenshot(self):
        if self.player.remote:
            _announce(_("Return to this computer to take a screenshot."))
            return
        try:
            image_format = prefs.prefs.get("image_format", "png")
            file_date = str(dt.datetime.now().strftime("%y-%d-%m-%I-%M-%S%p"))
            image_path = os.path.join(get_app_path(), "Screenshots", f"screenshot-{file_date}.{image_format}")
            saved = self.player.take_screenshot(image_path)
            if saved:
                _announce(
                    _("Screenshot saved: {filename}").format(
                        filename=os.path.basename(image_path)
                    )
                )
            else:
                _announce(_("Failed to take screenshot"))
        except Exception:
            _announce(_("Failed to take screenshot"))

    def close_current_media(self):
        if hasattr(self, "_touch_actions"):
            self._touch_actions.cancel()
        try:
            if self.player.primary_instance is not None:
                self.save_podcast_progress()
                self._capture_session_position()
                self.player_controls.save_last_position()
                self.casting.disconnect_tv(False)
                self.player.stop_playlist()
                self.player.release()
                self._init_player()
                self._reset_ui_to_default()
                self._had_media = False
                self._last_loaded_playback_path = None
                self.player_controls.clear_current_file()
                self.mediaAvailable.emit(False)
        except Exception as e:
            pass


    def show_path_context_menu(self, position):
        if not self.player_controls.has_loaded_media():
            return
        menu = self.player_controls.build_path_context_menu(self)
        menu.exec(self.mapToGlobal(position))

    def _update_media_player_data(self):
        self.player_controls.load_bookmarks()
        self.player_controls.load_last_positions()
        self.player_controls.load_repeat_loops()
        try:
            self._timeline_sync.update_timeline_from_data()
        except Exception:
            pass

    def _update_fullscreen_state(self, state:bool):
        self.player_controls.set_fullscreen_state(state)
        self.player_controls.fullscreenToggled.emit(state)

    def _update_current_track(self, index):
        if self.player is not None and self.player.primary_instance is not None and self.player.current_playlist is not None:
            try:
                entry = self.player.current_playlist.get_entry(index)
                if entry:
                    track_name = entry.title or _display_name(entry.location)
                    self.player_controls.set_current_track(track_name)
                    self.video_effects_widget.reset_effects()
                    self.currentTrackIndexChanged.emit(index)
            except av_play.AVError:
                pass

    def _current_podcast_metadata(self):
        playlist = self.player.current_playlist
        if not playlist or self.player.is_queue_track_active():
            return None
        entry = playlist.get_entry(self.player.get_current_track_index())
        instance = self.player.primary_instance
        if not entry or not instance or instance.file_path not in (entry.location, entry.stream_url):
            return None
        metadata = getattr(entry, "metadata", None) if entry else None
        return metadata if isinstance(metadata, dict) and metadata.get("podcast_episode_id") else None

    def _apply_podcast_resume(self, instance, duration):
        metadata = self._current_podcast_metadata()
        if not metadata:
            return
        try:
            resume = max(0.0, float(metadata.get("podcast_resume_position") or 0))
            length = float(duration or 0)
            if resume > 0 and length > 0:
                if resume < length and self.player.can_seek():
                    if not self.player.remote:
                        instance.set_position(resume)
                    metadata["podcast_resume_position"] = 0.0
                    return resume
                if resume >= length:
                    metadata["podcast_resume_position"] = 0.0
        except (TypeError, ValueError, OverflowError, av_play.AVError):
            pass

    def save_podcast_progress(self):
        metadata = self._current_podcast_metadata()
        if not metadata or metadata.get("podcast_resume_position"):
            return
        snapshot = self.player.get_state_snapshot()
        if snapshot.get("ok") and snapshot.get("time_pos") is not None:
            self.podcastProgressChanged.emit({
                "episode_id": metadata["podcast_episode_id"],
                "feed_url": metadata.get("podcast_feed_url", ""),
                "title": metadata.get("podcast_episode_title", ""),
                "position": snapshot["time_pos"],
                "duration": snapshot.get("duration") or 0,
                "force": True,
            })

    @Slot()
    def _update_player_state(self):
        instance = self.player.primary_instance
        if not instance:
            if self._had_media:
                self._had_media = False
                self.mediaAvailable.emit(False)
            # Entering the no-media state is a transition, not a per-tick
            # condition: this slot runs every 700ms off the position timer,
            # and _reset_ui_to_default() re-clears the subtitle/chapter
            # lists and re-pushes every video adjustment each time.
            if not self._ui_reset_done:
                self._ui_reset_done = True
                self._reset_ui_to_default()
            return

        self._ui_reset_done = False
        try:
            state = instance.get_playback_state()

            if state == av_play.AVPlaybackState.AV_STATE_UNKNOWN:
                # Transient mpv read stall -- skip this tick rather than
                # acting on missing data (or tearing down media UI).
                return

            snapshot = self.player.get_state_snapshot()
            if not snapshot.get('ok'):
                return

            pos = int(snapshot.get('time_pos') or 0)
            length = int(snapshot.get('duration') or 0)
            resumed = self._apply_podcast_resume(instance, length)
            podcast = self._current_podcast_metadata()
            if podcast and resumed is None and not podcast.get("podcast_resume_position") and snapshot.get("time_pos") is not None:
                self.podcastProgressChanged.emit({
                    "episode_id": podcast["podcast_episode_id"],
                    "feed_url": podcast.get("podcast_feed_url", ""),
                    "title": podcast.get("podcast_episode_title", ""),
                    "position": pos,
                    "duration": length,
                })

            if not self._had_media:
                self._had_media = True
                self.mediaAvailable.emit(True)

            if state == av_play.AVPlaybackState.AV_STATE_NOTHING and self._last_known_state == av_play.AVPlaybackState.AV_STATE_PLAYING:
                self._last_known_state = state
                self.video_effects_widget.reset_effects()
                return

            self._last_known_state = state

            is_playing = state == av_play.AVPlaybackState.AV_STATE_PLAYING
            is_muted = bool(snapshot.get('mute'))

            self.playbackStateChanged.emit(is_playing)
            if is_muted != self._last_muted:
                self._last_muted = is_muted
                self.muteStateChanged.emit(is_muted)

            self.player_controls.set_play_pause_state(is_playing)
            self.player_controls.set_mute_state(is_muted)
            self.player_controls.set_volume(int(float(snapshot.get('volume') or 0)))
            try:
                audio_only = self.player.vid_is_audio_only(snapshot.get('vid'))
                self.player_controls.set_reverse_available(audio_only and not self.player.remote)
                self.player_controls.set_video_available(not audio_only)
            except Exception:
                pass
            track_name = _display_name(self.media_source_uri or instance.file_path)
            if self.player.current_playlist is not None and not self.player.is_queue_track_active():
                try:
                    entry = self.player.current_playlist.get_entry(self.player._current_playlist_index)
                    if entry and entry.title:
                        track_name = entry.title
                    elif entry:
                        webpage = self.player.get_webpage_url(self.player._current_playlist_index)
                        if webpage:
                            track_name = _display_name(webpage)
                except Exception:
                    pass
            self.player_controls.set_current_track(track_name)

            if length > 0:
                self.player_controls.set_controls_enabled(True)
                self.player_controls.set_seek_range(0, length)

                # Qt can drop the slider's release event when a drag is
                # interrupted (window switch, grab loss); without this
                # recovery the stale flag suppressed position follow for
                # the rest of the session.
                touch_seeking = hasattr(self, "_touch_actions") and self._touch_actions.is_seeking()
                if self.is_seeking and not touch_seeking and not (QApplication.mouseButtons() & Qt.MouseButton.LeftButton):
                    self.is_seeking = False
                    self.player_controls._is_user_seeking = False

                if not self.is_seeking:
                    self.player_controls.set_seek_position(pos)
                    self.player_controls.check_loop_position(pos)

                self.player_controls.set_time_text(f"{format_time(pos)} / {format_time(length)}")
                if snapshot.get("time_pos") is not None:
                    self._record_session_position(instance.file_path, pos, length)

            if self.player.remote:
                self.player_controls.set_controls_enabled(True)
                self.player_controls.screenshot_btn.setEnabled(False)
                seekable = bool(length and self.player.remote.status.seekable)
                for control in (self.player_controls.seek_slider, self.player_controls.goto_btn,
                                self.player_controls.forward_btn, self.player_controls.backward_btn):
                    control.setEnabled(seekable)
                if not length:
                    self.player_controls.set_time_text(_("Live"))
            current_subtitle = self.subtitle_manager.get_subtitle_at(seconds_to_microseconds(pos))

            self.subtitles_widget.highlight_subtitle_at_time(seconds_to_microseconds(pos))

            if current_subtitle:

                from app_config import prefs
                if prefs.prefs.get("enable_speech", False) and current_subtitle != self._last_subtitle_text:
                    from utilities.speech import speech_manager
                    speech_manager.output(current_subtitle, interrupt=False)
                    self._last_subtitle_text = current_subtitle
            elif self._last_subtitle_text is not None:

                self._last_subtitle_text = None

        except (av_play.AVError, Exception):
            # One failed property read must not silently kill the whole
            # tick (slider, time label, play state all froze with zero
            # logging until restart) -- log it and let the next tick retry.
            logging.getLogger(__name__).debug("Player state tick failed", exc_info=True)

    def _update_current_file(self):
        instance = self.player.primary_instance
        if instance:
            self.player_controls.set_current_file(instance.file_path)
            self._update_media_player_data()

    @property
    def media_path(self) -> Optional[str]:
        instance = self.player.primary_instance
        path = instance.file_path if instance else ""
        return os.path.abspath(path) if os.path.isfile(path) else None

    @property
    def media_source_uri(self) -> Optional[str]:
        instance = self.player.primary_instance
        if not instance or self.media_path:
            return None
        playlist = self.player.current_playlist
        if playlist and not self.player.is_queue_track_active():
            entry = playlist.get_entry(self.player.get_current_track_index())
            if entry and instance.file_path in (entry.stream_url, entry.location):
                return entry.location if av_play.is_url(entry.location) else None
        return instance.file_path if av_play.is_url(instance.file_path) else None

    @property
    def media_stream_url(self) -> Optional[str]:
        instance = self.player.primary_instance
        return instance.file_path if instance and av_play.is_url(instance.file_path) else None

    @Slot()
    def _cast_loaded_track(self):
        if self.player.remote and self.casting.waiting_for_file:
            saved = self._last_playback_session or {}
            self.casting.file_loaded(saved.get("position", 0))

    @Slot()
    def _on_file_loaded(self):
        instance = self.player.primary_instance
        location = self.media_path or self.media_source_uri
        if not instance or not location:
            return

        self._update_current_file()
        podcast = self._current_podcast_metadata()
        resume = self._apply_podcast_resume(instance, instance.get_length() or 0)
        pending = self._pending_session_seek
        if pending and pending[0] == location:
            self._pending_session_seek = None
            self._remember_loaded_media(instance.file_path, location, pending[1])
            try:
                if 0 < pending[1] < instance.get_length() and self.player.can_seek():
                    instance.set_position(pending[1])
            except av_play.AVError:
                pass
        else:
            position = (resume or 0) if podcast else (self.seek_to_last() or 0)
            self._remember_loaded_media(instance.file_path, location, position)

    @Slot(object)
    def _on_mpv_file_ended(self, event):
        reason = event.get("reason") if isinstance(event, dict) else None
        if isinstance(reason, bytes):
            reason = reason.decode("utf-8", errors="replace")
        metadata = self._current_podcast_metadata() if reason == "error" else None
        if not metadata:
            return
        raw_error = event.get("file_error") or event.get("error") or ""
        if isinstance(raw_error, bytes):
            raw_error = raw_error.decode("utf-8", errors="replace")
        title = metadata.get("podcast_episode_title") or _("Podcast episode")
        details = str(raw_error).strip() or _("The media player could not open this enclosure.")
        QMessageBox.warning(
            self, _("Podcast Playback Error"),
            _("Could not play {title}. The enclosure may have expired or use an unsupported format.\n\n{details}")
            .format(title=title, details=details),
        )

    def _remember_loaded_media(self, playback_path, location, position):
        self._last_loaded_playback_path = playback_path
        playlist = self.player.current_playlist
        entries = (
            [
                {
                    "location": os.path.abspath(entry.location) if os.path.isfile(entry.location) else entry.location,
                    "title": entry.title,
                    "metadata": dict(entry.metadata) if isinstance(getattr(entry, "metadata", None), dict)
                    and entry.metadata.get("podcast_episode_id") else {},
                }
                for entry in playlist.entries
            ]
            if playlist else []
        )
        index = self.player.get_current_track_index()
        if self.player.is_queue_track_active() or not 0 <= index < len(entries):
            index = max(0, min(index + 1, len(entries)))
            entries.insert(index, {"location": location, "title": _display_name(location)})
        self._last_playback_session = {
            "title": playlist.title if playlist else "", "entries": entries, "index": index,
            "position": position,
        }

    def _record_session_position(self, playback_path, position, duration):
        if self._last_playback_session and playback_path == self._last_loaded_playback_path and duration > 0:
            self._last_playback_session["position"] = position if 0 <= position < duration else 0

    def _capture_session_position(self):
        instance = self.player.primary_instance
        if instance and instance.file_path == self._last_loaded_playback_path:
            snapshot = self.player.get_state_snapshot()
            if snapshot.get("ok") and snapshot.get("time_pos") is not None:
                self._record_session_position(
                    instance.file_path, int(snapshot["time_pos"]), int(snapshot.get("duration") or 0)
                )

    def save_playback_session(self):
        if not prefs.prefs["load_last_media_on_startup"] or self._last_playback_session is None:
            return
        self._capture_session_position()
        session = self._last_playback_session | {"queue": self.get_queue()}
        app_settings.set(self.PLAYBACK_SESSION_KEY, session)

    def restore_playback_session(self):
        session = app_settings.get(self.PLAYBACK_SESSION_KEY)
        if not isinstance(session, dict):
            return
        try:
            entries = session["entries"]
            index = session["index"]
            location = entries[index]["location"]
            if not 0 <= index < len(entries) or not (os.path.isfile(location) or is_external_media_url(location)):
                return
            playlist = av_play.Playlist(title=session.get("title") or "")
            restored_index = 0
            for i, entry in enumerate(entries):
                path = entry["location"]
                if os.path.isfile(path) or is_external_media_url(path):
                    if i == index:
                        restored_index = len(playlist)
                    metadata = entry.get("metadata", {})
                    playlist.add_entry(av_play.PlaylistEntry(
                        location=path, title=entry.get("title"),
                        metadata=metadata if isinstance(metadata, dict) else {},
                    ))
            queue = [path for path in session.get("queue", []) if os.path.isfile(path) or is_external_media_url(path)]
            position = max(0, int(session.get("position", 0)))
        except (KeyError, IndexError, TypeError, ValueError, OverflowError):
            logger.warning("Could not read the last playback session", exc_info=True)
            return

        self._pending_session_seek = (location, position)
        self.player.queue_tracks(queue)
        self.load_playlist(playlist, start_index=restored_index, start_paused=True)

    def seek_to_last(self):
        # Connected to _fileLoadedFromMpv, emitted from mpv's own
        # 'file-loaded' event (see player_init.py) -- not called right after
        # issuing load_playlist()/load_file() anymore. loadfile is
        # fire-and-forget, so seeking immediately after requesting it races
        # mpv actually opening the file; file-loaded is mpv's own signal
        # that the file is ready to seek in.
        instance = self.player.primary_instance
        if not instance:
            return

        pending = self._resume_pending_path
        self._resume_pending_path = None
        if not pending or os.path.normpath(instance.file_path) != os.path.normpath(pending):
            return 0

        try:
            self.player_controls.load_last_position()
            if self.player_controls.last_position and self.player_controls.last_position > 0:
                if not self.player.remote:
                    instance.set_position(self.player_controls.last_position)
                return self.player_controls.last_position
        except av_play.AVError:
            pass
        return 0

    def _reset_ui_to_default(self):
        if self.player.remote:
            self.casting.disconnect_tv(False)
        self.player_controls.set_current_track(_("No media loaded"))
        self.player_controls.set_time_text("00:00 / 00:00")
        self.player_controls.set_seek_range(0, 100)
        self.player_controls.set_seek_position(0)
        self.player_controls.set_play_pause_state(False)
        self.player_controls.set_controls_enabled(False)
        self.subtitles_widget.clear_subtitles()
        self.filters_widget.reset_filters()
        self.video_effects_widget.reset_effects()
        self.chapters_widget.clear_chapters()

    def load_file(self, file_path: str):
        _announce(
            _("Loading: {filename}").format(filename=os.path.basename(file_path))
        )
        self._resume_pending_path = file_path
        #if self.loading: return
        #self.loading = True
        try:
            if self.player:
                self.player.stop_playlist()
            self.player_controls.set_current_file(file_path)
            dir_path = os.path.dirname(file_path)
            media_files = get_media_files_from_directory(dir_path, media_formats["audio"], media_formats["video"])

            playlist = av_play.Playlist(title=os.path.basename(dir_path))
            start_index = 0
            norm_file_path = os.path.normpath(file_path)
            if not any(os.path.normpath(path) == norm_file_path for path in media_files):
                media_files.append(file_path)
            for i, media_file in enumerate(media_files):
                playlist.add_entry(av_play.PlaylistEntry(location=media_file, title=os.path.basename(media_file)))
                if os.path.normpath(media_file) == norm_file_path:
                    start_index = i

            self.load_playlist(playlist, start_index=start_index)
            self.player_controls.set_current_track(os.path.basename(file_path))
            self._update_media_player_data()
        except Exception:
            self._reset_ui_to_default()

    def load_url(self, url: str):
        self.save_podcast_progress()
        _announce(_("Loading URL: {url}").format(url=url))
        self._pending_session_seek = None
        self._resume_pending_path = None
        try:
            self.player.load_url(url)
        except Exception as e:
            logger.error(f"Failed to start URL extraction: {e}")
            self._reset_ui_to_default()

    def load_playlist(self, playlist: av_play.Playlist, start_index: int = 0, auto_play: bool = True,
                      *, start_paused: bool = False):
        self.save_podcast_progress()
        if not start_paused:
            self._pending_session_seek = None
        if self._resume_pending_path and (
            not playlist or not 0 <= start_index < len(playlist)
            or playlist[start_index].location != self._resume_pending_path
        ):
            self._resume_pending_path = None
        if playlist is None or len(playlist) == 0:
            self._reset_ui_to_default()
            return
        _announce(
            _("Loading playlist: {title}").format(
                title=playlist.title or _("Untitled")
            )
        )
        try:
            # stop_playlist() must run first -- it stops the AVPlayer monitor
            # thread. Releasing primary_instance before that let the monitor
            # keep polling/loading against an instance mid-teardown.
            self.player.stop_playlist()
            if self.player.local_instance is not None:
                try:
                    self.player.local_instance.release()
                    self.player._primary_instance = None
                except Exception as e:
                    pass
            self._loading = True
            self.player.load_playlist(
                playlist, auto_play=auto_play, start_index=start_index, start_paused=start_paused
            )
            self._update_current_file()
            self._update_player_state()
        except Exception as e:
            self._pending_session_seek = None
            self._reset_ui_to_default()
        finally:
            self._loading = False

    def append_to_current_playlist(self, entry: av_play.PlaylistEntry) -> bool:
        playlist = self.player.current_playlist if self.player else None
        if playlist is None:
            return False
        with self.player._advance_lock:
            playlist.add_entry(entry)
        self.currentTrackIndexChanged.emit(self.player.get_current_track_index())
        dialog = getattr(self, "_playlist_dialog", None)
        if dialog is not None and dialog.isVisible():
            dialog.refresh_playlist()
        return True

    def move_playlist_entry(self, from_index: int, to_index: int) -> bool:
        playlist = self.player.current_playlist if self.player else None
        if playlist is None:
            return False
        with self.player._advance_lock:
            if not playlist.move_entry(from_index, to_index):
                return False
            current = self.player.get_current_track_index()
            if current == from_index:
                current = to_index
            elif from_index < current <= to_index:
                current -= 1
            elif to_index <= current < from_index:
                current += 1
            self.player._current_playlist_index = current
        self.currentTrackIndexChanged.emit(current)
        dialog = getattr(self, "_playlist_dialog", None)
        if dialog is not None and dialog.isVisible():
            dialog.refresh_playlist()
        return True

    def remove_playlist_entry(self, index: int) -> bool:
        playlist = self.player.current_playlist if self.player else None
        current = self.player.get_current_track_index() if self.player else -1
        if playlist is None:
            return False
        with self.player._advance_lock:
            current = self.player.get_current_track_index()
            if index <= current or index >= len(playlist):
                return False
            playlist.remove_entry(index)
        dialog = getattr(self, "_playlist_dialog", None)
        if dialog is not None and dialog.isVisible():
            dialog.refresh_playlist()
        return True

    def clear_upcoming_playlist_entries(self) -> int:
        playlist = self.player.current_playlist if self.player else None
        current = self.player.get_current_track_index() if self.player else -1
        if playlist is None:
            return 0
        with self.player._advance_lock:
            current = self.player.get_current_track_index()
            if current < 0 or current >= len(playlist):
                return 0
            removed = len(playlist) - current - 1
            del playlist.entries[current + 1:]
        dialog = getattr(self, "_playlist_dialog", None)
        if dialog is not None and dialog.isVisible():
            dialog.refresh_playlist()
        return removed

    def enqueue_files(self, paths, autoplay_if_idle: bool = True):
        paths = [os.path.normpath(p) for p in paths if p]
        if not paths:
            return
        instance = self.player.primary_instance if self.player else None
        idle = True
        if instance is not None:
            try:
                state = instance.get_playback_state()
                idle = state in (av_play.AVPlaybackState.AV_STATE_STOPPED,
                                 av_play.AVPlaybackState.AV_STATE_NOTHING)
            except av_play.AVError:
                idle = False
        if idle and autoplay_if_idle and os.path.isfile(paths[0]):
            rest = paths[1:]
            if rest:
                self.player.queue_tracks(rest)
            self.load_file(paths[0])
        else:
            self.player.queue_tracks(paths)
        self.queueChanged.emit()

    def get_queue(self):
        return self.player.get_queue() if self.player else []

    def remove_from_queue(self, index: int) -> bool:
        return self.player.remove_from_queue(index) if self.player else False

    def clear_queue(self):
        if self.player:
            self.player.clear_queue()
        self.queueChanged.emit()

    def show_queue_dialog(self):
        dialog = getattr(self, "_queue_dialog", None)
        if dialog is None:
            dialog = PlaybackQueueDialog(self, self)
            dialog.queueRemoveRequested.connect(self._on_queue_remove_requested)
            dialog.queueClearRequested.connect(self.clear_queue)
            dialog.queueJumpRequested.connect(self._on_queue_jump_requested)
            self._queue_dialog = dialog
        dialog.refresh_queue()
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def show_playlist_dialog(self):
        dialog = getattr(self, "_playlist_dialog", None)
        if dialog is None:
            dialog = PlaylistViewDialog(self, self)
            self._playlist_dialog = dialog
        dialog.refresh_playlist()
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    @Slot(int)
    def _on_queue_remove_requested(self, index):
        self.remove_from_queue(index)

    @Slot(int)
    def _on_queue_jump_requested(self, index):
        queue = self.get_queue()
        if 0 <= index < len(queue):
            location = queue[index]
            self.remove_from_queue(index)
            if os.path.isfile(location):
                self.load_file(location)

    @Slot()
    def _on_queue_changed(self):
        dialog = getattr(self, "_queue_dialog", None)
        if dialog is not None and dialog.isVisible():
            dialog.refresh_queue()

    def _resolve_playlist_choice(self, url: str) -> Optional[str]:
        """If url carries both a video id and a playlist/Mix id, asks the
        user whether to load just the video or the full playlist. Returns
        the (possibly modified) URL to load, or None if the user cancelled."""
        from player.util.url import has_video_and_playlist_params, is_mix_or_radio_playlist, strip_playlist_params

        if not has_video_and_playlist_params(url):
            return url

        box = QMessageBox(self)
        box.setWindowTitle(_("Video or Playlist?"))
        box.setText(_("This link includes both a video and a playlist."))
        informative = _("Would you like to load just this video, or the full playlist?")
        if is_mix_or_radio_playlist(url):
            informative = _("This looks like an auto-generated Mix/Radio playlist. ") + informative
        box.setInformativeText(informative)
        video_btn = box.addButton(_("Just This Video"), QMessageBox.ButtonRole.AcceptRole)
        playlist_btn = box.addButton(_("Full Playlist"), QMessageBox.ButtonRole.ActionRole)
        box.addButton(_("Cancel"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(video_btn)
        box.exec()

        clicked = box.clickedButton()
        if clicked == video_btn:
            return strip_playlist_params(url)
        if clicked == playlist_btn:
            return url
        return None

    def change_path(self, path: str):
        if not path: return

        try:
            if av_play.is_url(path):
                resolved = self._resolve_playlist_choice(path)
                if resolved is None:
                    return
                path = resolved
                self.load_url(path)
            elif os.path.isfile(path):
                ext = path.split('.')[-1].lower()
                if ext in ['m3u', 'm3u8', 'pls', 'xspf', 'json']:
                    playlist = av_play.Playlist().load(path)
                    self.load_playlist(playlist)
                else:
                    self.load_file(path)
        except Exception:
            self._reset_ui_to_default()

    def sizeHint(self):
        return QSize(1200, 800)

    # Recomputed fresh on every clamp_to_screen() pass (see DockManager) -
    # never mutated cumulatively, so plugging into a bigger screen restores
    # the full, comfortable floor rather than leaving it permanently shrunk
    # from whatever the smallest screen ever seen last demanded.
    IDEAL_ACCORDION_FLOOR = 170
    MIN_ACCORDION_FLOOR = 0

    # Matches main_splitter's initial right-pane size in layout_widgets().
    IDEAL_ACCORDION_WIDTH = 300

    def set_accordion_floor(self, px: int):
        self.accordion_scroll.setMinimumHeight(max(self.MIN_ACCORDION_FLOOR, px))

    @Slot()
    def _on_url_extraction_started(self):
        self.video_display.show_loading(_("Extracting URL..."))
        self.player_controls.set_controls_enabled(False)
        _announce(_("Extracting URL..."))

    @Slot(object)
    def _on_url_extraction_complete(self, _result):
        self.video_display.hide_loading()
        self.player_controls.set_controls_enabled(True)
        self._update_current_file()
        self._update_player_state()

    @Slot(str)
    def _on_url_extraction_failed(self, error_msg):
        logger.error(f"URL extraction failed: {error_msg}")
        self.video_display.hide_loading()
        self.player_controls.set_controls_enabled(True)
        self._reset_ui_to_default()
        _announce(_("URL extraction failed"))

        msg = QMessageBox(self)
        msg.setWindowTitle(_("URL Extraction Failed"))
        msg.setText(_("Failed to extract URL:\n{error}").format(error=error_msg))
        msg.setIcon(QMessageBox.Icon.Warning)
        msg.exec()

    def set_shortcuts(self):
        self._shortcuts_ctrl.setup()

    def reset_shortcuts(self):
        self.set_shortcuts()

    def _install_event_filters(self):
        self._shortcuts_ctrl.install_event_filters()

    def show_youtube_info_dialog(self):
        self._info_dialogs.show_youtube_info_dialog()

    def download_subtitle_file(self):
        self._info_dialogs.download_subtitle_file()

    def view_youtube_comments(self):
        self._info_dialogs.view_youtube_comments()

    def view_media_metadata(self):
        self._info_dialogs.view_media_metadata()

    def view_mpv_metadata(self):
        self._info_dialogs.view_mpv_metadata()

    def closeEvent(self, event):
        if hasattr(self, "_touch_actions"):
            self._touch_actions.cancel()
        try:
            self.casting.disconnect_tv(False, shutdown=True)
            self._track_loader.cleanup()
            self._info_dialogs.cleanup()

            self.player_controls.save_last_position()
            # player.release() stops the AVPlayer monitor thread before
            # releasing primary_instance and tearing down MPV -- releasing
            # primary_instance separately first raced the still-running
            # monitor against a half-torn-down instance.
            self.player.release()
        except Exception:
            pass
        super().closeEvent(event)

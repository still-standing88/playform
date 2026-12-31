import sys

from PySide6.QtWidgets import QApplication, QMenu

from utilities.functions import is_local_file, is_youtube_url, open_file_location
from ..util.url import is_url_supported


def build_path_context_menu(controls, parent_widget) -> QMenu:
    """Build the context menu shared by the track label and video area."""
    menu = QMenu(parent_widget)
    player = controls._player_widget
    path = player.media_path if player else None
    source = player.media_source_uri if player else None
    if not (path or source):
        return menu

    copy_menu = QMenu(_("Copy"), menu)
    menu.addMenu(copy_menu)
    if path:
        action = copy_menu.addAction(_("Copy Path"))
        action.triggered.connect(lambda: _copy_current(player.media_path))
    if source:
        copy_menu.addAction(_("Copy Source URL"), lambda: _copy_current(player.media_source_uri))
        copy_menu.addAction(_("Copy Streaming URL"), lambda: _copy_current(player.media_stream_url))

    if is_local_file(path):
        transcribe = menu.addAction(_("Transcribe..."))
        transcribe.triggered.connect(lambda: player._main_window.tool_manager.open_transcription([path]))

    if path and sys.platform == "win32":
        explorer_action = menu.addAction(_("Open in Explorer"))
        explorer_action.triggered.connect(lambda: open_file_location(path))

    if source and is_youtube_url(source):
        menu.addSeparator()
        yt_info_action = menu.addAction(_("Show YouTube Info"))
        yt_info_action.triggered.connect(lambda: _show_youtube_info_dialog(controls))

        download_subs_action = menu.addAction(_("Download Subtitle..."))
        download_subs_action.triggered.connect(lambda: _download_subtitle_file(controls))

        comments_action = menu.addAction(_("View Comments..."))
        comments_action.triggered.connect(lambda: _view_youtube_comments(controls))

    if path or (source and is_url_supported(source)):
        menu.addSeparator()
        metadata_menu = menu.addMenu(_("View Media Metadata"))
        # Two different sources rather than one merged view: ffprobe/yt-dlp
        # describe the file or the remote format, mpv describes the running
        # decoder (active hwdec, current vo/ao, A/V drift, dropped frames).
        probe_action = metadata_menu.addAction(_("From File (ffprobe)...") if path else _("From Source (yt-dlp)..."))
        probe_action.triggered.connect(lambda: _view_media_metadata(controls))

        mpv_action = metadata_menu.addAction(_("From Playback (MPV)..."))
        mpv_action.triggered.connect(lambda: _view_mpv_metadata(controls))

    return menu


def _view_mpv_metadata(controls):
    if controls._player_widget and hasattr(controls._player_widget, 'view_mpv_metadata'):
        controls._player_widget.view_mpv_metadata()  # type: ignore


def _view_media_metadata(controls):
    if controls._player_widget and hasattr(controls._player_widget, 'view_media_metadata'):
        controls._player_widget.view_media_metadata()  # type: ignore


def _download_subtitle_file(controls):
    if controls._player_widget and hasattr(controls._player_widget, 'download_subtitle_file'):
        controls._player_widget.download_subtitle_file()  # type: ignore


def _copy_current(value):
    if value:
        QApplication.clipboard().setText(value)


def _view_youtube_comments(controls):
    if controls._player_widget and hasattr(controls._player_widget, 'view_youtube_comments'):
        controls._player_widget.view_youtube_comments()  # type: ignore


def _show_youtube_info_dialog(controls):
    if controls._player_widget and hasattr(controls._player_widget, 'show_youtube_info_dialog'):
        controls._player_widget.show_youtube_info_dialog()  # type: ignore

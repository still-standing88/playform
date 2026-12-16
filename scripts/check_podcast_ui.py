"""Offscreen checks for podcast progress labels and episode actions."""
import builtins
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
builtins._ = builtins.N_ = str

from utilities import functions

root = tempfile.TemporaryDirectory()
functions.get_app_path = lambda: root.name
functions.get_data_dir = lambda: root.name
functions.get_cache_dir = lambda: root.name

from PySide6.QtWidgets import QApplication
from feedparser import FeedParserDict
from media_providers.podcasts.feed_widget import FeedWidget
from media_core.podcasts.episode_state import episode_key
from unittest.mock import patch
from types import SimpleNamespace
from PySide6.QtCore import Qt, QBuffer, QIODevice, QUrl
from PySide6.QtGui import QImage, QTextDocument
from media_core.av_play import Playlist, PlaylistEntry
from player.player_widget import PlayerWidget
from media_providers.podcasts.download_manager import PodcastDownloadManager


class MemoryState:
    def __init__(self):
        self.values = {}

    def get(self, key):
        return dict(self.values.get(key, {}))

    def record_progress(self, key, feed_url, title, position, duration):
        self.values[key] = {"feed_url": feed_url, "title": title, "position": position,
                            "duration": duration, "played": position >= duration * 0.9}

    def mark_played(self, key, feed_url, title, played=True):
        self.values[key] = {"feed_url": feed_url, "title": title,
                            "position": 0, "duration": 1000, "played": played}
        return self.values[key]


class MemorySettings:
    def __init__(self):
        self.values = {}

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value):
        self.values[key] = value


class PodcastUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_resume_status_and_play_payload(self):
        store = MemoryState()
        widget = FeedWidget(state_store=store)
        self.addCleanup(widget.close)
        feed_url = "https://example.org/show.xml"
        widget.current_feed_url = feed_url
        entry = FeedParserDict({
            "id": "episode-1", "title": "Episode One", "published": "Mon, 01 Jan 2024 00:00:00 GMT",
            "links": [{"rel": "enclosure", "href": "https://example.org/episode.mp4", "type": "video/mp4"}],
        })
        widget.feed_mgr.get_feed_data = lambda _url: FeedParserDict({
            "feed": FeedParserDict({"title": "Example Show"})
        })
        key = episode_key(feed_url, entry, "https://example.org/episode.mp4")
        store.record_progress(key, feed_url, "Episode One", 240, 1000)
        widget.filtered_entries = [entry]
        widget.update_entry_tree()

        self.assertEqual(widget.entry_tree.topLevelItem(0).text(3), "In Progress (24%)")
        emitted = []
        widget.play_requested.connect(lambda url, episode: emitted.append((url, episode)))
        widget.play_entry(widget.entry_tree.topLevelItem(0))
        self.assertEqual(emitted[0][0], "https://example.org/episode.mp4")
        self.assertEqual(emitted[0][1]["resume_position"], 240)
        self.assertEqual(emitted[0][1]["show_title"], "Example Show")

        queued = []
        widget.queue_requested.connect(lambda url, episode: queued.append((url, episode)))
        widget.queue_entry(widget.entry_tree.topLevelItem(0))
        self.assertEqual(queued[0][0], emitted[0][0])
        self.assertEqual(queued[0][1]["resume_position"], 240)

        widget._toggle_played(widget.entry_tree.topLevelItem(0))
        self.assertEqual(widget.entry_tree.topLevelItem(0).text(3), "Played")

    def test_restored_playback_session_keeps_podcast_identity(self):
        metadata = {
            "podcast_episode_id": "episode-key", "podcast_episode_title": "Episode",
            "podcast_feed_url": "https://example.org/show.xml", "podcast_resume_position": 75,
        }
        session = {"entries": [{"location": "https://example.org/episode.mp4",
                                "title": "Episode", "metadata": metadata}],
                   "index": 0, "position": 75, "queue": []}
        loaded = []
        fake = SimpleNamespace(
            PLAYBACK_SESSION_KEY=PlayerWidget.PLAYBACK_SESSION_KEY,
            _pending_session_seek=None,
            player=SimpleNamespace(queue_tracks=lambda queue: None),
            load_playlist=lambda playlist, **kwargs: loaded.append((playlist, kwargs)),
        )
        with patch("player.player_widget.app_settings.get", return_value=session):
            PlayerWidget.restore_playback_session(fake)
        playlist, kwargs = loaded[0]
        self.assertTrue(kwargs["start_paused"])
        self.assertEqual(playlist.entries[0].metadata, metadata)
        self.assertEqual(fake._pending_session_seek, ("https://example.org/episode.mp4", 75))

    def test_podcast_playback_error_explains_expired_or_unsupported_enclosure(self):
        fake = SimpleNamespace(_current_podcast_metadata=lambda: {
            "podcast_episode_title": "Episode 9"
        })
        with patch("player.player_widget.QMessageBox.warning") as warning:
            PlayerWidget._on_mpv_file_ended(fake, {
                "reason": b"error", "file_error": b"loading failed"
            })
        self.assertIn("Episode 9", warning.call_args.args[2])
        self.assertIn("loading failed", warning.call_args.args[2])
        self.assertIn("expired", warning.call_args.args[2])

    def test_episode_artwork_loads_asynchronously_from_remote_url(self):
        image = QImage(2, 2, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.red)
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        self.assertTrue(image.save(buffer, "PNG"))
        png = bytes(buffer.data())
        requests = []

        class ImageHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png)))
                self.end_headers()
                self.wfile.write(png)

            def log_message(self, *_args):
                pass

        server = HTTPServer(("127.0.0.1", 0), ImageHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            from media_providers.podcasts.detail_browser import PodcastDetailsBrowser
            browser = PodcastDetailsBrowser()
            self.addCleanup(browser.close)
            url = QUrl(f"http://127.0.0.1:{server.server_port}/cover.png")
            browser.setHtml(f'<img src="{url.toString()}">')
            deadline = time.time() + 5
            resource = None
            while time.time() < deadline:
                self.app.processEvents()
                resource = browser.document().resource(QTextDocument.ResourceType.ImageResource, url)
                if isinstance(resource, QImage) and not resource.isNull():
                    break
                time.sleep(0.02)
            self.assertTrue(requests)
            self.assertIsInstance(resource, QImage)
            self.assertFalse(resource.isNull())
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_cross_feed_views_filter_status_and_search_show_name(self):
        store = MemoryState()
        widget = FeedWidget(state_store=store)
        self.addCleanup(widget.close)
        first_url = "https://example.org/one.xml"
        second_url = "https://example.org/two.xml"
        first = FeedParserDict({
            "id": "first", "title": "First Episode", "published": "Mon, 01 Jan 2024 00:00:00 GMT",
            "_source_feed_url": first_url,
        })
        second = FeedParserDict({
            "id": "second", "title": "Second Episode", "published": "Mon, 02 Jan 2024 00:00:00 GMT",
            "_source_feed_url": second_url,
        })
        widget.feed_mgr.feeds_meta = {first_url: {}, second_url: {}}
        widget.feed_mgr.get_all_entries = lambda: [first, second]
        widget.feed_mgr.get_feed_data = lambda url: FeedParserDict({
            "feed": FeedParserDict({"title": "Example Show" if url == first_url else "Other Show"})
        })
        store.record_progress(episode_key(second_url, second), second_url, "Second Episode", 30, 120)

        widget.view_selector.setCurrentIndex(widget.view_selector.findData("all"))
        self.assertEqual(widget.entry_tree.topLevelItemCount(), 2)
        widget.view_selector.setCurrentIndex(widget.view_selector.findData("continue"))
        self.assertEqual(widget.entry_tree.topLevelItemCount(), 1)
        self.assertEqual(widget.entry_tree.topLevelItem(0).text(0), "Second Episode")

        widget.search_box.setText("other show")
        widget.perform_search()
        self.assertEqual(widget.entry_tree.topLevelItemCount(), 1)
        self.assertEqual(widget.entry_tree.topLevelItem(0).text(2), "Other Show")

        widget.status_filter.setCurrentIndex(widget.status_filter.findData("new"))
        self.assertEqual(widget.entry_tree.topLevelItemCount(), 0)

    def test_imported_show_title_is_used_without_cached_feed(self):
        widget = FeedWidget(state_store=MemoryState())
        self.addCleanup(widget.close)
        url = "https://example.org/imported.xml"
        widget.feed_mgr.feeds_meta[url] = {"title": "Imported 名称"}
        widget.feed_mgr.get_feed_data = lambda _url: None
        self.assertEqual(widget._feed_title(url), "Imported 名称")

    def test_daily_refresh_is_opt_in_and_persistent(self):
        widget = FeedWidget(state_store=MemoryState())
        self.addCleanup(widget.close)
        widget._settings = MemorySettings()
        self.assertFalse(widget._refresh_timer.isActive())
        widget.set_scheduled_refresh_enabled(True)
        self.assertTrue(widget._refresh_timer.isActive())
        self.assertTrue(widget._settings.get("podcast_daily_refresh_enabled"))
        widget.set_scheduled_refresh_enabled(False)
        self.assertFalse(widget._refresh_timer.isActive())

    def test_refresh_interval_is_clamped_and_persisted(self):
        widget = FeedWidget(state_store=MemoryState())
        self.addCleanup(widget.close)
        widget._settings = MemorySettings()
        widget._settings.set("podcast_refresh_interval_hours", 500)
        widget._refresh_interval_hours = max(
            1, min(168, int(widget._settings.get("podcast_refresh_interval_hours")))
        )
        self.assertEqual(widget._refresh_interval_hours, 168)
        with patch("media_providers.podcasts.feed_widget.QInputDialog.getInt", return_value=(12, True)):
            widget.configure_refresh_interval()
        self.assertEqual(widget._refresh_interval_hours, 12)
        self.assertEqual(widget._settings.get("podcast_refresh_interval_hours"), 12)
        self.assertEqual(widget._refresh_timer.interval(), 60 * 60 * 1000)

    def test_pause_blocks_manual_and_scheduled_refresh(self):
        widget = FeedWidget(state_store=MemoryState())
        self.addCleanup(widget.close)
        widget._settings = MemorySettings()
        widget._scheduled_refresh_enabled = True
        widget._refresh_timer.start()
        widget.feed_mgr.feeds_meta["https://example.org/show.xml"] = {"title": "Show"}
        widget.feed_mgr.get_feed_list = lambda: ["https://example.org/show.xml"]
        with patch.object(widget, "_run_feed_job") as refresh, \
             patch("media_providers.podcasts.feed_widget.QMessageBox.information"):
            widget.set_refresh_paused(True)
            self.assertFalse(widget._refresh_timer.isActive())
            widget._run_scheduled_refresh()
            refresh.assert_not_called()
            widget.refresh_all_feeds()
            refresh.assert_not_called()
        widget.set_refresh_paused(False)
        self.assertTrue(widget._refresh_timer.isActive())

    def test_feed_tooltip_explains_paused_and_next_refresh(self):
        widget = FeedWidget(state_store=MemoryState())
        self.addCleanup(widget.close)
        url = "https://example.org/show.xml"
        from PySide6.QtWidgets import QListWidgetItem
        item = QListWidgetItem("Show")
        item.setData(Qt.ItemDataRole.UserRole, url)
        widget.feed_list.addItem(item)
        widget.feed_mgr.feeds_meta[url] = {"last_refresh": "2025-01-01T00:00:00+00:00"}
        widget._scheduled_refresh_enabled = True
        widget._refresh_interval_hours = 24
        widget._update_feed_status_tooltip(url)
        self.assertIn("Next scheduled refresh", item.toolTip())
        widget.set_refresh_paused(True)
        self.assertIn("paused", item.toolTip())

    def test_feed_tooltip_flags_stale_cached_data(self):
        widget = FeedWidget(state_store=MemoryState())
        self.addCleanup(widget.close)
        url = "https://example.org/show.xml"
        from PySide6.QtWidgets import QListWidgetItem
        item = QListWidgetItem("Show")
        item.setData(Qt.ItemDataRole.UserRole, url)
        widget.feed_list.addItem(item)
        widget.feed_mgr.feeds_meta[url] = {"last_refresh": "2020-01-01T00:00:00+00:00"}
        widget._refresh_interval_hours = 24
        widget._update_feed_status_tooltip(url)
        self.assertIn("may be stale", item.toolTip())

    def test_multiple_enclosures_prefer_video_and_offer_choice(self):
        widget = FeedWidget(state_store=MemoryState())
        self.addCleanup(widget.close)
        entry = FeedParserDict({
            "title": "Movie episode",
            "links": [
                {"rel": "enclosure", "href": "https://example.org/audio.mp3", "type": "audio/mpeg"},
                {"rel": "enclosure", "href": "https://example.org/video.mp4", "type": "video/mp4"},
            ],
        })
        candidates = widget._media_candidates(entry)
        self.assertEqual(candidates[0][0], "https://example.org/video.mp4")
        with patch("media_providers.podcasts.feed_widget.QInputDialog.getItem",
                   return_value=(next(label for label in [
                       f"{str('Video')} · video/mp4 · https://example.org/video.mp4",
                       f"{str('Audio')} · audio/mpeg · https://example.org/audio.mp3",
                   ] if "video.mp4" in label), True)):
            self.assertEqual(widget._select_media_url(entry), "https://example.org/video.mp4")

    def test_hls_and_dash_mime_types_are_video_choices(self):
        widget = FeedWidget(state_store=MemoryState())
        self.addCleanup(widget.close)
        entry = FeedParserDict({
            "links": [
                {"rel": "enclosure", "href": "https://example.org/live", "type": "application/vnd.apple.mpegurl"},
                {"rel": "enclosure", "href": "https://example.org/adaptive", "type": "application/dash+xml"},
            ],
        })
        candidates = widget._media_candidates(entry)
        self.assertEqual(len(candidates), 2)
        self.assertTrue(all(candidate[2] for candidate in candidates))

    def test_per_show_media_preference_avoids_format_prompt(self):
        widget = FeedWidget(state_store=MemoryState())
        self.addCleanup(widget.close)
        feed_url = "https://example.org/show.xml"
        widget.feed_mgr.feeds_meta[feed_url] = {"preferred_media": "audio"}
        entry = FeedParserDict({
            "_source_feed_url": feed_url,
            "links": [
                {"rel": "enclosure", "href": "https://example.org/video.mp4", "type": "video/mp4"},
                {"rel": "enclosure", "href": "https://example.org/audio.mp3", "type": "audio/mpeg"},
            ],
        })
        with patch("media_providers.podcasts.feed_widget.QInputDialog.getItem") as chooser:
            self.assertEqual(widget._select_media_url(entry), "https://example.org/audio.mp3")
            chooser.assert_not_called()

    def test_group_filter_does_not_discard_other_cached_feeds(self):
        widget = FeedWidget(state_store=MemoryState())
        self.addCleanup(widget.close)
        first_url, second_url = "https://example.org/one.xml", "https://example.org/two.xml"
        first = FeedParserDict({"id": "one", "title": "One", "_source_feed_url": first_url})
        second = FeedParserDict({"id": "two", "title": "Two", "_source_feed_url": second_url})
        widget.feed_mgr.feeds_meta = {first_url: {"group": "Drama"}, second_url: {"group": "Comedy"}}
        widget.all_entries = [first, second]
        widget.group_filter.addItem("Drama", "Drama")
        widget.group_filter.addItem("Comedy", "Comedy")
        widget.group_filter.blockSignals(True)
        widget.group_filter.setCurrentIndex(widget.group_filter.findData("Comedy"))
        widget.perform_search()
        self.assertEqual([entry["id"] for entry in widget.filtered_entries], ["two"])
        widget.group_filter.setCurrentIndex(widget.group_filter.findData(""))
        widget.perform_search()
        self.assertEqual(len(widget.filtered_entries), 2)

    def test_uncached_feed_does_not_fetch_while_refresh_is_paused(self):
        widget = FeedWidget(state_store=MemoryState())
        self.addCleanup(widget.close)
        widget.current_feed_url = "https://example.org/uncached.xml"
        widget._refresh_paused = True
        with patch.object(widget, "_run_feed_job") as run_job:
            widget.load_feed_entries(widget.current_feed_url)
        run_job.assert_not_called()
        self.assertIn("paused", widget.detail_text.toPlainText())

    def test_per_show_download_folder_is_used(self):
        with tempfile.TemporaryDirectory() as directory:
            feed_url = "https://example.org/show.xml"
            manager = SimpleNamespace(
                feeds_meta={feed_url: {"download_dir": directory}},
                get_feed_data=lambda _url: None,
            )
            downloads = PodcastDownloadManager(manager, None, str(Path(directory) / "default"))
            self.assertEqual(downloads._feed_destination(feed_url), str(Path(directory).resolve()))

    def test_episode_details_show_artwork_date_and_media_type(self):
        widget = FeedWidget(state_store=MemoryState())
        self.addCleanup(widget.close)
        entry = FeedParserDict({
            "title": "Movie episode", "published": "Mon, 01 Jan 2024 00:00:00 GMT",
            "itunes_duration": "1:02:03",
            "image": {"href": "https://example.org/poster.jpg"},
            "links": [{"rel": "enclosure", "href": "https://example.org/video.mp4", "type": "video/mp4"}],
        })
        widget.display_entry_detail(entry)
        rendered = widget.detail_text.toHtml()
        self.assertIn("Movie episode", rendered)
        self.assertIn("poster.jpg", rendered)
        self.assertIn("Video", rendered)
        self.assertIn("1:02:03", rendered)
        self.assertEqual(widget._episode_duration_text({"duration": 3661}), "1:01:01")
        self.assertEqual(widget._episode_duration_text({"duration": "bad"}), "")

    def test_downloaded_copy_payload_retains_episode_identity_and_progress(self):
        store = MemoryState()
        widget = FeedWidget(state_store=store)
        self.addCleanup(widget.close)
        feed_url = "https://example.org/show.xml"
        entry = FeedParserDict({"id": "local-episode", "title": "Local Episode", "_source_feed_url": feed_url})
        key = episode_key(feed_url, entry)
        store.record_progress(key, feed_url, "Local Episode", 90, 300)
        payload = widget._episode_payload(entry)
        self.assertEqual(payload["episode_id"], key)
        self.assertEqual(payload["resume_position"], 90)

    def test_completed_download_is_listed_as_playable_copy(self):
        widget = FeedWidget(state_store=MemoryState())
        self.addCleanup(widget.close)
        feed_url = "https://example.org/show.xml"
        media_url = "https://example.org/episode.mp4"
        entry = FeedParserDict({
            "id": "episode", "title": "Downloaded Episode", "_source_feed_url": feed_url,
            "links": [{"rel": "enclosure", "href": media_url, "type": "video/mp4"}],
        })
        with tempfile.TemporaryDirectory() as directory:
            local_path = Path(directory) / "episode.mp4"
            local_path.write_bytes(b"media")
            downloaded = SimpleNamespace(
                metadata={"podcast_episode_id": episode_key(feed_url, entry, media_url)},
                filepath=str(local_path),
            )
            completed = []
            widget.downloader = SimpleNamespace(get_all_downloads=lambda: {"completed": completed})
            widget.all_entries = [entry]
            widget.current_view = "all"
            widget.perform_search()
            row = widget.entry_tree.topLevelItem(0)
            self.assertEqual(row.text(4), "")
            completed.append(downloaded)
            widget.on_download_finished(downloaded)
            row = widget.entry_tree.topLevelItem(0)
            self.assertEqual(row.text(4), "Downloaded")
            self.assertEqual(row.data(0, Qt.ItemDataRole.UserRole + 1), str(local_path))

    def test_reordering_up_next_keeps_active_episode_selected(self):
        playlist = Playlist(title="Show")
        for title in ("Current", "Next", "Later"):
            playlist.add_entry(PlaylistEntry(location=f"https://example.org/{title}.mp4", title=title))

        class Signal:
            def __init__(self):
                self.values = []

            def emit(self, value):
                self.values.append(value)

        player = SimpleNamespace(current_playlist=playlist, _current_playlist_index=0,
                                 _advance_lock=threading.RLock())
        player.get_current_track_index = lambda: player._current_playlist_index
        widget = SimpleNamespace(player=player, currentTrackIndexChanged=Signal(), _playlist_dialog=None)
        self.assertTrue(PlayerWidget.move_playlist_entry(widget, 2, 1))
        self.assertEqual([entry.title for entry in playlist.entries], ["Current", "Later", "Next"])
        self.assertEqual(player.get_current_track_index(), 0)
        self.assertEqual(widget.currentTrackIndexChanged.values, [0])

    def test_remove_and_clear_up_next_preserve_current_episode(self):
        playlist = Playlist(title="Show")
        for title in ("Current", "Next", "Later"):
            playlist.add_entry(PlaylistEntry(location=f"https://example.org/{title}.mp4", title=title))
        player = SimpleNamespace(current_playlist=playlist, _current_playlist_index=0,
                                 _advance_lock=threading.RLock())
        player.get_current_track_index = lambda: player._current_playlist_index
        widget = SimpleNamespace(player=player, _playlist_dialog=None)
        self.assertFalse(PlayerWidget.remove_playlist_entry(widget, 0))
        self.assertTrue(PlayerWidget.remove_playlist_entry(widget, 1))
        self.assertEqual([entry.title for entry in playlist.entries], ["Current", "Later"])
        self.assertEqual(PlayerWidget.clear_upcoming_playlist_entries(widget), 1)
        self.assertEqual([entry.title for entry in playlist.entries], ["Current"])


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        from app_db import user_db, media_db
        user_db.close_connection()
        media_db.close_connection()
        root.cleanup()

"""Offline round trip checks for OPML podcast subscription files."""
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from media_core.podcasts.opml import export_opml, import_opml
from media_core.podcasts.feed_manager import FeedManager, normalize_feed_url
from feedparser import FeedParserDict


class PodcastOPML(unittest.TestCase):
    def test_url_normalization_and_duplicate_detection(self):
        self.assertEqual(normalize_feed_url("HTTPS://Example.Org:443/show.xml#top"),
                         "https://example.org/show.xml")
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            manager.add_feed("https://example.org/show.xml")
            self.assertEqual(manager.find_duplicate_feed("HTTPS://EXAMPLE.ORG:443/show.xml#latest"),
                             "https://example.org/show.xml")
            self.assertFalse(manager.add_feed("HTTPS://EXAMPLE.ORG:443/show.xml#latest"))

    def test_round_trip_and_duplicate_removal(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "subscriptions.opml"
            subscriptions = [
                {"url": "https://example.org/a.xml", "title": "Café / 東京"},
                {"url": "https://example.org/b.xml", "title": "Second Show"},
            ]
            export_opml(str(path), subscriptions)
            path.write_text(path.read_text(encoding="utf-8").replace(
                "</body>", '<outline type="rss" text="duplicate" xmlUrl="https://example.org/a.xml"/></body>'
            ), encoding="utf-8")
            self.assertEqual(import_opml(str(path)), subscriptions)

    def test_nested_outline_and_missing_url(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nested.xml"
            path.write_text(
                '<opml><body><outline text="Group"><outline text="Show" xmlUrl="https://example.org/show.xml"/>'
                '<outline text="Folder only"/></outline></body></opml>', encoding="utf-8"
            )
            self.assertEqual(import_opml(str(path)), [
                {"url": "https://example.org/show.xml", "title": "Show"}
            ])

    def test_feed_manager_persists_imported_display_title(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            url = "https://example.org/show.xml"
            self.assertTrue(manager.add_feed(url, "Imported Show"))
            manager = FeedManager(cache_dir=directory)
            self.assertEqual(manager.feeds_meta[url]["title"], "Imported Show")

    def test_show_preferences_survive_reload_and_feed_url_change(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            old_url, new_url = "https://example.org/old.xml", "https://example.org/new.xml"
            manager.add_feed(old_url, "Show")
            manager.set_feed_preference(old_url, "group", "Documentary")
            manager.set_feed_preference(old_url, "preferred_media", "video")
            manager.set_feed_preference(old_url, "download_dir", directory)
            self.assertEqual(manager.get_feed_groups(), ["Documentary"])
            manager.update_feed_url(old_url, new_url)
            manager = FeedManager(cache_dir=directory)
            self.assertEqual(manager.feeds_meta[new_url]["group"], "Documentary")
            self.assertEqual(manager.feeds_meta[new_url]["preferred_media"], "video")
            self.assertEqual(manager.feeds_meta[new_url]["download_dir"], directory)

    def test_feed_url_change_accepts_validated_destination_and_keeps_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            old_url, new_url = "https://example.org/old.xml", "https://example.org/new.xml"
            manager.add_feed(old_url, "Show")
            manager.set_feed_preference(old_url, "group", "Documentary")
            manager.add_feed(new_url, "Validated Show")
            self.assertTrue(manager.update_feed_url(old_url, new_url))
            self.assertNotIn(old_url, manager.feeds_meta)
            self.assertEqual(manager.feeds_meta[new_url]["title"], "Show")
            self.assertEqual(manager.feeds_meta[new_url]["group"], "Documentary")

    def test_feed_fetch_does_not_retry_permanent_http_error(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            error = urllib.error.HTTPError(
                "https://example.org/show.xml", 404, "Not Found", {}, None
            )
            with patch("media_core.podcasts.feed_manager.urllib.request.urlopen", side_effect=error) as opener:
                with self.assertRaisesRegex(RuntimeError, "HTTP 404"):
                    manager._fetch_feed("https://example.org/show.xml")
            opener.assert_called_once()

    def test_per_show_refresh_interval_selects_only_due_feeds(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            old_url, fresh_url = "https://example.org/old.xml", "https://example.org/fresh.xml"
            manager.add_feed(old_url)
            manager.add_feed(fresh_url)
            now = datetime(2026, 1, 3, tzinfo=timezone.utc)
            manager.feeds_meta[old_url]["last_refresh"] = (now - timedelta(hours=30)).isoformat()
            manager.feeds_meta[fresh_url]["last_refresh"] = (now - timedelta(hours=3)).isoformat()
            manager.set_feed_preference(old_url, "refresh_interval_hours", 12)
            manager.set_feed_preference(fresh_url, "refresh_interval_hours", 24)
            self.assertEqual(manager.get_due_feeds(24, now), [old_url])

    def test_feed_retention_drops_old_dated_episodes_and_keeps_undated(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            url = "https://example.org/show.xml"
            manager.add_feed(url)
            old = FeedParserDict({"id": "old", "published_parsed": datetime(2020, 1, 1).timetuple()})
            undated = FeedParserDict({"id": "undated"})
            data = FeedParserDict({"feed": {}, "entries": [old, undated], "bozo": 0})
            manager.feed_data_cache[url] = data
            manager._save_feed_data(url, data)
            now = datetime(2026, 1, 1, tzinfo=timezone.utc)
            self.assertEqual(manager.prune_cached_entries(365, now=now), 1)
            self.assertEqual([entry["id"] for entry in manager.get_feed_data(url).entries], ["undated"])

    def test_successful_refresh_records_timestamp_and_clears_error(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            url = "https://example.org/show.xml"
            manager.add_feed(url, "Show")
            manager.set_feed_preference(url, "group", "Documentary")
            manager.set_feed_preference(url, "preferred_media", "video")
            manager.feeds_meta[url]["last_error"] = "previous failure"
            with patch.object(manager, "_fetch_feed", return_value=FeedParserDict({
                "feed": {"title": "Show"}, "entries": [], "bozo": 0
            })):
                manager.refresh_feed(url, force=True)
            self.assertTrue(manager.feeds_meta[url]["last_refresh"])
            self.assertEqual(manager.feeds_meta[url]["last_error"], "")
            self.assertEqual(manager.feeds_meta[url]["title"], "Show")
            self.assertEqual(manager.feeds_meta[url]["group"], "Documentary")
            self.assertEqual(manager.feeds_meta[url]["preferred_media"], "video")

    def test_refresh_redirect_migrates_show_preferences_and_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            old_url, new_url = "https://example.org/old.xml", "https://cdn.example.org/show.xml"
            manager.add_feed(old_url, "Show")
            manager.set_feed_preference(old_url, "group", "Documentary")
            parsed = FeedParserDict({"href": new_url, "feed": {"title": "Show"},
                                     "entries": [{"id": "latest"}], "bozo": 0})
            with patch.object(manager, "_fetch_feed", return_value=parsed):
                manager.refresh_feed(old_url)
            self.assertNotIn(old_url, manager.feeds_meta)
            self.assertEqual(manager.feeds_meta[new_url]["group"], "Documentary")
            self.assertEqual(manager.get_feed_data(new_url).entries[0]["id"], "latest")

    def test_refresh_redirect_does_not_overwrite_existing_subscription(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            old_url, destination = "https://example.org/alias.xml", "https://example.org/show.xml"
            manager.add_feed(old_url, "Alias")
            manager.add_feed(destination, "Canonical")
            parsed = FeedParserDict({"href": destination, "feed": {}, "entries": [], "bozo": 0})
            with patch.object(manager, "_fetch_feed", return_value=parsed):
                manager.refresh_feed(old_url)
            self.assertEqual(manager.feeds_meta[destination]["title"], "Canonical")
            self.assertIn("redirects to existing subscription", manager.feeds_meta[old_url]["last_error"])

    def test_parse_failure_does_not_advance_successful_refresh_time(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            url = "https://example.org/show.xml"
            manager.add_feed(url, "Show")
            manager.feeds_meta[url]["last_refresh"] = "2024-01-01T00:00:00+00:00"
            with patch.object(manager, "_fetch_feed", return_value=FeedParserDict({
                "feed": {"title": "Show"}, "entries": [], "bozo": 1,
                "bozo_exception": "invalid document",
            })):
                manager.refresh_feed(url, force=True)
            self.assertEqual(manager.feeds_meta[url]["last_refresh"], "2024-01-01T00:00:00+00:00")
    def test_parse_failure_preserves_last_good_cached_feed(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            url = "https://example.org/show.xml"
            manager.add_feed(url, "Show")
            old = FeedParserDict({"feed": {"title": "Good Show"}, "entries": [{"id": "good"}], "bozo": 0})
            manager._save_feed_data(url, old)
            manager.feed_data_cache[url] = old
            bad = FeedParserDict({
                "feed": {"title": "Broken"}, "entries": [], "bozo": 1,
                "bozo_exception": "invalid document",
            })
            with patch.object(manager, "_fetch_feed", return_value=bad):
                manager.refresh_feed(url, force=True)
            cached = manager.get_feed_data(url)
            self.assertEqual(cached["feed"]["title"], "Good Show")
            self.assertEqual(cached["entries"][0]["id"], "good")

    def test_feed_fetch_retries_transient_errors_with_timeout_and_conditionals(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            response = Mock()
            response.__enter__ = Mock(return_value=response)
            response.__exit__ = Mock(return_value=False)
            response.read.return_value = b"<rss version='2.0'><channel><title>Show</title></channel></rss>"
            response.status = 200
            response.geturl.return_value = "https://example.org/show.xml"
            response.headers = {"ETag": "tag-1", "Last-Modified": "Wed, 01 Jan 2025 00:00:00 GMT"}
            with patch("media_core.podcasts.feed_manager.urllib.request.urlopen",
                       side_effect=[urllib.error.URLError("temporary"),
                                    urllib.error.URLError("temporary"), response]) as open_url, \
                 patch("media_core.podcasts.feed_manager.time.sleep"):
                parsed = manager._fetch_feed("https://example.org/show.xml", "tag-0", "Tue, 31 Dec 2024 00:00:00 GMT")
            self.assertFalse(parsed.get("bozo", 0))
            self.assertEqual(parsed.etag, "tag-1")
            self.assertEqual(open_url.call_count, 3)
            request = open_url.call_args.args[0]
            self.assertEqual(request.get_header("If-none-match"), "tag-0")
            self.assertEqual(open_url.call_args.kwargs["timeout"], 15)

    def test_feed_fetch_rejects_oversized_response(self):
        from media_core.podcasts.feed_manager import FEED_MAX_RESPONSE_BYTES
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            response = Mock()
            response.__enter__ = Mock(return_value=response)
            response.__exit__ = Mock(return_value=False)
            response.read.return_value = b"x" * (FEED_MAX_RESPONSE_BYTES + 1)
            with patch("media_core.podcasts.feed_manager.urllib.request.urlopen", return_value=response):
                with self.assertRaisesRegex(ValueError, "size limit"):
                    manager._fetch_feed("https://example.org/huge.xml")


if __name__ == "__main__":
    unittest.main()

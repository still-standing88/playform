"""Offline round trip checks for OPML podcast subscription files."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from media_core.podcasts.opml import export_opml, import_opml
from media_core.podcasts.feed_manager import FeedManager
from feedparser import FeedParserDict


class PodcastOPML(unittest.TestCase):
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

    def test_successful_refresh_records_timestamp_and_clears_error(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            url = "https://example.org/show.xml"
            manager.add_feed(url, "Show")
            manager.feeds_meta[url]["last_error"] = "previous failure"
            with patch("media_core.podcasts.feed_manager.feedparser.parse", return_value=FeedParserDict({
                "feed": {"title": "Show"}, "entries": [], "bozo": 0
            })):
                manager.refresh_feed(url, force=True)
            self.assertTrue(manager.feeds_meta[url]["last_refresh"])
            self.assertEqual(manager.feeds_meta[url]["last_error"], "")
            self.assertEqual(manager.feeds_meta[url]["title"], "Show")

    def test_parse_failure_does_not_advance_successful_refresh_time(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = FeedManager(cache_dir=directory)
            url = "https://example.org/show.xml"
            manager.add_feed(url, "Show")
            manager.feeds_meta[url]["last_refresh"] = "2024-01-01T00:00:00+00:00"
            with patch("media_core.podcasts.feed_manager.feedparser.parse", return_value=FeedParserDict({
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
            with patch("media_core.podcasts.feed_manager.feedparser.parse", return_value=bad):
                manager.refresh_feed(url, force=True)
            cached = manager.get_feed_data(url)
            self.assertEqual(cached["feed"]["title"], "Good Show")
            self.assertEqual(cached["entries"][0]["id"], "good")


if __name__ == "__main__":
    unittest.main()

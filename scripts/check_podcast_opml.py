"""Offline round trip checks for OPML podcast subscription files."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from media_core.podcasts.opml import export_opml, import_opml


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


if __name__ == "__main__":
    unittest.main()

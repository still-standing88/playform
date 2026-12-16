"""Offline checks for bounded podcast directory search."""
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from media_core.podcasts.directory import (
    DIRECTORY_MAX_RESPONSE_BYTES,
    search_podcasts,
)
from media_providers.podcasts.directory_job import PodcastDirectoryJob


class PodcastDirectory(unittest.TestCase):
    def test_search_returns_unique_secure_feed_urls(self):
        body = json.dumps({"results": [
            {"collectionName": "Show A", "artistName": "Creator", "feedUrl": "https://example.org/a.xml"},
            {"collectionName": "Duplicate", "feedUrl": "https://example.org/a.xml"},
            {"collectionName": "Insecure", "feedUrl": "http://example.org/b.xml"},
            {"collectionName": "No Feed"},
        ]}).encode()
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = body
        opener = Mock(return_value=response)
        self.assertEqual(search_podcasts("Café", opener=opener), [{
            "url": "https://example.org/a.xml", "title": "Show A", "artist": "Creator"
        }])
        self.assertEqual(opener.call_args.kwargs["timeout"], 8)
        self.assertIn("term=Caf%C3%A9", opener.call_args.args[0].full_url)

    def test_search_rejects_oversized_response(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b"x" * (DIRECTORY_MAX_RESPONSE_BYTES + 1)
        with self.assertRaisesRegex(ValueError, "size limit"):
            search_podcasts("test", opener=Mock(return_value=response))

    def test_empty_search_does_not_make_a_request(self):
        opener = Mock()
        self.assertEqual(search_podcasts("  ", opener=opener), [])
        opener.assert_not_called()

    def test_rate_limit_and_outage_errors_reach_the_directory_job(self):
        failures = []
        job = PodcastDirectoryJob("show")
        job.failed.connect(failures.append)
        errors = (
            urllib.error.HTTPError("https://itunes.apple.com/search", 429, "Too Many Requests", {}, None),
            urllib.error.URLError("directory offline"),
        )
        for error in errors:
            with patch("media_providers.podcasts.directory_job.search_podcasts", side_effect=error):
                job.run()
        self.assertEqual(len(failures), 2)
        self.assertIn("429", failures[0])
        self.assertIn("directory offline", failures[1])


if __name__ == "__main__":
    unittest.main()

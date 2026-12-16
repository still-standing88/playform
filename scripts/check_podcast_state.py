"""Offline checks for stable podcast episode IDs and watch-state persistence."""
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from media_core.podcasts.episode_state import PodcastEpisodeStateStore, episode_key


class MemorySettings:
    def __init__(self):
        self.values = {}

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value):
        self.values[key] = value
        return True


class PodcastState(unittest.TestCase):
    def setUp(self):
        self.settings = MemorySettings()
        self.store = PodcastEpisodeStateStore(self.settings)

    def test_identity_is_stable_and_feed_scoped(self):
        entry = {"id": "episode-7", "title": "An episode"}
        self.assertEqual(episode_key("https://feed/a", entry), episode_key("https://feed/a", entry))
        self.assertNotEqual(episode_key("https://feed/a", entry), episode_key("https://feed/b", entry))
        fallback = {"title": "No GUID", "published": "Mon, 01 Jan 2024 00:00:00 GMT"}
        self.assertEqual(episode_key("https://feed/a", fallback), episode_key("https://feed/a", dict(fallback)))

    def test_progress_persists_and_marks_near_completion_played(self):
        key = episode_key("https://feed/a", {"id": "episode-7"})
        self.store.record_progress(key, "https://feed/a", "Episode 7", 240, 1000)
        self.assertEqual(self.store.get(key)["position"], 240)
        completed = self.store.record_progress(key, "https://feed/a", "Episode 7", 910, 1000)
        self.assertTrue(completed["played"])
        self.assertEqual(completed["position"], 0)

    def test_marking_unplayed_clears_saved_position(self):
        key = episode_key("https://feed/a", {"id": "episode-7"})
        self.store.record_progress(key, "https://feed/a", "Episode 7", 240, 1000)
        state = self.store.mark_played(key, "https://feed/a", "Episode 7", played=False)
        self.assertFalse(state["played"])
        self.assertEqual(state["position"], 0)

    def test_retention_prunes_only_expired_watch_history(self):
        key = episode_key("https://feed/a", {"id": "episode-7"})
        self.store.record_progress(key, "https://feed/a", "Episode 7", 240, 1000)
        self.settings.values["podcast_episode_state"][key]["updated_at"] = (
            (datetime.now() - timedelta(days=730)).isoformat()
        )
        self.assertEqual(self.store.prune(365), 1)
        self.assertNotIn(key, self.settings.values["podcast_episode_state"])


if __name__ == "__main__":
    unittest.main()

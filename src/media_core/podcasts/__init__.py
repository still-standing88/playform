"""Podcast library services; load network and conversion dependencies on demand."""

__all__ = ["FeedManager", "FeedRefreshRunner", "PodcastEpisodeStateStore", "episode_key"]


def __getattr__(name):
    if name == "FeedManager":
        from media_core.podcasts.feed_manager import FeedManager
        return FeedManager
    if name == "FeedRefreshRunner":
        from media_core.podcasts.feed_refresh_runner import FeedRefreshRunner
        return FeedRefreshRunner
    if name in ("PodcastEpisodeStateStore", "episode_key"):
        from media_core.podcasts.episode_state import PodcastEpisodeStateStore, episode_key
        return PodcastEpisodeStateStore if name == "PodcastEpisodeStateStore" else episode_key
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

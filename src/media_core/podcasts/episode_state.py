"""Persistent listening and viewing state for podcast episodes."""
from __future__ import annotations

import hashlib
import math
from datetime import datetime, timedelta


PODCAST_STATE_KEY = "podcast_episode_state"


def episode_key(feed_url: str, entry, media_url: str = "") -> str:
    """Return a repeatable per-feed key, including for feeds without GUIDs."""
    get = entry.get if hasattr(entry, "get") else lambda name, default=None: getattr(entry, name, default)
    identity = get("id") or get("guid") or media_url or get("link")
    if isinstance(identity, dict):
        identity = identity.get("value") or identity.get("href") or ""
    if not identity:
        identity = "\0".join((str(get("title") or ""), str(get("published") or get("updated") or "")))
    source = f"{feed_url.strip()}\0{str(identity).strip()}"
    return hashlib.sha256(source.encode("utf-8", errors="replace")).hexdigest()


class PodcastEpisodeStateStore:
    """Stores episode progress in the app settings database, apart from feed cache."""

    def __init__(self, settings=None):
        if settings is None:
            from app_db import app_settings
            settings = app_settings
        self.settings = settings

    def _all(self) -> dict:
        value = self.settings.get(PODCAST_STATE_KEY, {})
        return value if isinstance(value, dict) else {}

    def get(self, key: str) -> dict:
        value = self._all().get(key, {})
        state = dict(value) if isinstance(value, dict) else {}
        for field in ("position", "duration"):
            try:
                number = float(state.get(field) or 0)
                state[field] = max(0.0, number) if math.isfinite(number) else 0.0
            except (TypeError, ValueError, OverflowError):
                state[field] = 0.0
        state["played"] = bool(state.get("played"))
        return state

    def record_progress(self, key: str, feed_url: str, title: str,
                        position: float, duration: float) -> dict:
        try:
            position = max(0.0, float(position))
            duration = max(0.0, float(duration))
        except (TypeError, ValueError, OverflowError):
            return self.get(key)
        if not math.isfinite(position) or not math.isfinite(duration):
            return self.get(key)

        previous = self.get(key)
        played = bool(previous.get("played")) or bool(duration and position >= duration * 0.9)
        state = {
            "feed_url": feed_url,
            "title": title,
            "position": 0.0 if played else min(position, duration) if duration else position,
            "duration": duration,
            "played": played,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
        states = self._all()
        states[key] = state
        self.settings.set(PODCAST_STATE_KEY, states)
        return state

    def mark_played(self, key: str, feed_url: str, title: str, played: bool = True) -> dict:
        previous = self.get(key)
        try:
            duration = max(0.0, float(previous.get("duration") or 0))
        except (TypeError, ValueError, OverflowError):
            duration = 0.0
        state = {
            "feed_url": feed_url,
            "title": title,
            "position": 0.0,
            "duration": duration,
            "played": bool(played),
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
        states = self._all()
        states[key] = state
        self.settings.set(PODCAST_STATE_KEY, states)
        return state

    def prune(self, older_than_days: int, *, now=None) -> int:
        """Remove old playback records, returning the number removed."""
        try:
            days = int(older_than_days)
        except (TypeError, ValueError, OverflowError):
            return 0
        if days <= 0:
            return 0
        cutoff = (now or datetime.now()).astimezone().replace(tzinfo=None) - timedelta(days=days)
        states = self._all()
        expired = []
        for key, state in states.items():
            try:
                updated = datetime.fromisoformat(state.get("updated_at", ""))
                if updated < cutoff:
                    expired.append(key)
            except (TypeError, ValueError):
                continue
        for key in expired:
            del states[key]
        if expired:
            self.settings.set(PODCAST_STATE_KEY, states)
        return len(expired)

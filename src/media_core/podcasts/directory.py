"""Bounded search of Apple's public podcast directory."""
from __future__ import annotations

import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen


DIRECTORY_TIMEOUT_SECONDS = 8
DIRECTORY_MAX_RESPONSE_BYTES = 1_000_000
DIRECTORY_MAX_RESULTS = 25


def search_podcasts(term: str, *, opener=None) -> list[dict[str, str]]:
    """Search the public directory and return usable RSS subscriptions."""
    term = str(term or "").strip()
    if not term:
        return []
    params = urlencode({"term": term, "media": "podcast", "entity": "podcast", "limit": DIRECTORY_MAX_RESULTS})
    request = Request(
        f"https://itunes.apple.com/search?{params}",
        headers={"User-Agent": "PlayForm Podcast Discovery/1.0", "Accept": "application/json"},
    )
    with (opener or urlopen)(request, timeout=DIRECTORY_TIMEOUT_SECONDS) as response:
        body = response.read(DIRECTORY_MAX_RESPONSE_BYTES + 1)
    if len(body) > DIRECTORY_MAX_RESPONSE_BYTES:
        raise ValueError("Podcast directory response exceeded the size limit")
    payload = json.loads(body.decode("utf-8"))
    results = []
    seen = set()
    for item in payload.get("results", []):
        url = str(item.get("feedUrl") or "").strip()
        if not url.lower().startswith("https://") or url in seen:
            continue
        seen.add(url)
        results.append({
            "url": url,
            "title": str(item.get("collectionName") or item.get("trackName") or url),
            "artist": str(item.get("artistName") or ""),
        })
        if len(results) >= DIRECTORY_MAX_RESULTS:
            break
    return results

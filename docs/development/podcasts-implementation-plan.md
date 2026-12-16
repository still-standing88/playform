# Podcast library implementation plan

## Goal

Make PlayForm a dependable podcast library for audio and video, with cross-show viewing, playback continuity, downloads, and practical subscription management. Feed cache and user playback state are separate so a refresh cannot erase watch progress.

## Delivered

### Episode identity and viewing continuity

- [x] Derive stable feed-scoped episode keys from GUID/ID with deterministic media/link/title/date fallbacks.
- [x] Persist position, duration, played state, title, feed, and update time in app settings.
- [x] Carry podcast identity through playlist playback, Up Next, local downloads, and restored playback sessions.
- [x] Resume seekable episodes; periodically save progress and save on track switch, stop, and application exit.
- [x] Mark played near completion; expose played/unplayed and restart actions; show New, In Progress, and Played.

### Unified library and queue

- [x] Add Selected Show, All Episodes, and Continue Watching views, with cross-show search and status/download filters.
- [x] Queue episodes after the active playlist, reorder or remove upcoming episodes, and clear upcoming items while preserving the current item.
- [x] Refresh status immediately when an episode changes state and refresh download badges when downloads finish.

### Video, downloads, and show organization

- [x] Prefer video enclosures, allow a per-show audio/video preference, or ask when multiple formats are available.
- [x] Display episode artwork metadata, date, duration, media type, and show identity when feeds provide them.
- [x] Mark completed downloads and play their local copies while retaining episode progress.
- [x] Set per-show download folders and group subscriptions for filtering.
- [x] Import/export OPML and retain imported show titles.

### Subscription discovery and refresh

- [x] Search the public Apple Podcasts directory asynchronously, show available RSS subscriptions, filter known feeds, and validate before subscribing.
- [x] Normalize feed URLs for duplicate detection and preserve show preferences when updating a feed URL or following a redirect.
- [x] Make bounded network requests (15 second timeout, 10 MB limit), retry transient failures, use conditional requests, preserve the last good cache after parse errors, and keep cached episodes available offline.
- [x] Add opt-in scheduled refresh, configurable library and per-show intervals from 1 to 168 hours, pause control, and feed status tooltips.
- [x] Optionally prune dated cached episodes and playback history by age; leave undated episodes and downloaded files intact.

### Documentation and checks

- [x] Document setup, directory search, OPML, offline cache, refresh options, downloads, and retention.
- [x] Add offline checks for identity/state, cache and refresh behavior, group and status filtering, download badges, directory results, queue operations, and restored episode metadata.

## Remaining verification

- [x] Run a live directory search and validate a returned Radiolab RSS feed (20 catalog results; feed parsed with 684 episodes).
- [ ] Verify real player behavior with representative MP4/WebM, direct HLS and DASH, audio-only, signed/expired enclosures, and deleted feed URLs. Current code recognizes HLS/DASH MIME/extensions and hands the URL to mpv; stream capability and provider-specific errors still require runtime verification.
- [ ] Exercise directory rate-limit and outage responses against the live service.
- [ ] Verify artwork image loading in the details view; current view renders feed-provided image URLs, whose remote loading depends on QTextBrowser behavior.

## Implementation status

The implementation and offline checks cover the library workflows above. Release acceptance remains open for live network and media-engine behavior; do not treat URL classification alone as a guarantee that a provider or device can play a particular stream.

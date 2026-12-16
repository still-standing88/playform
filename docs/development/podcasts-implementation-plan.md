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
- [x] Show a podcast-specific playback error when mpv reports an expired or unsupported enclosure.

### Unified library and queue

- [x] Add Selected Show, All Episodes, and Continue Watching views, with cross-show search and status/download filters.
- [x] Queue episodes after the active playlist, reorder or remove upcoming episodes, and clear upcoming items while preserving the current item.
- [x] Refresh status immediately when an episode changes state and refresh download badges when downloads finish.

### Video, downloads, and show organization

- [x] Prefer video enclosures, allow a per-show audio/video preference, or ask when multiple formats are available.
- [x] Display episode artwork, date, duration, media type, and show identity when feeds provide them. Remote artwork loads asynchronously with a size limit and timeout.
- [x] Mark completed downloads and play their local copies while retaining episode progress.
- [x] Set per-show download folders and group subscriptions for filtering.
- [x] Import/export OPML and retain imported show titles.

### Subscription discovery and refresh

- [x] Search the public Apple Podcasts directory asynchronously, show available RSS subscriptions, filter known feeds, and validate before subscribing.
- [x] Normalize feed URLs for duplicate detection and preserve show preferences when updating a feed URL or following a redirect.
- [x] Make bounded network requests (15 second per-attempt timeout, 10 MB feed limit), retry transient failures, use conditional requests, preserve the last good cache after parse errors, and keep cached episodes available offline.
- [x] Add opt-in scheduled refresh, configurable library and per-show intervals from 1 to 168 hours, pause control, and feed status tooltips.
- [x] Optionally prune dated cached episodes and playback history by age; leave undated episodes and downloaded files intact.

### Documentation and checks

- [x] Document directory search, OPML, offline cache, refresh options, downloads, and retention.
- [x] Add offline checks for identity/state, cache and refresh behavior, group and status filtering, download badges, directory results/errors, artwork, queue operations, and restored episode metadata.
- [x] Validate a live directory search and RSS feed (20 catalog results; Radiolab feed parsed with 684 episodes).
- [x] Load generated MP4, WebM, audio-only MP3, HLS, and DASH samples with the bundled mpv 0.41 runtime; all reported a playable duration.
- [x] Confirm a local HTTP 404 produces mpv's playback-error event and the podcast UI formats an enclosure error message.
- [x] Load artwork from a local HTTP server and verify it is registered as an image resource in the details view.

## Completion notes

The implementation and focused acceptance checks are complete. Live provider streams and hardware-specific output can still vary, and signed enclosure URLs may expire; the player now surfaces mpv's error details for those failures.

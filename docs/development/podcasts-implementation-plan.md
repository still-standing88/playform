# Podcast library implementation plan

## Goal

Make PlayForm a dependable home for subscribed audio and video podcasts, with a video-first viewing flow that uses the existing player, remembers where each episode was left, and makes the next episode easy to find. Feed data remains refreshable from its source; user playback state is stored separately so a feed refresh cannot erase it.

## Current baseline

The Podcasts dock subscribes to RSS/Atom URLs, caches parsed feed data, refreshes feeds in a worker, displays one selected feed at a time, and sends direct enclosure URLs to the main player. Episode downloads use the shared downloader. The current view does not persist episode watch state, pass episode metadata to the player, resume an episode, browse all feeds together, import/export subscriptions, or refresh on a schedule. The enclosure resolver chooses the first available media link.

## Delivery phases

### 1. Episode identity and viewing continuity

- Derive a stable episode key from the feed URL and feed GUID/ID, with deterministic fallbacks for feeds without GUIDs.
- Store per-episode status, last position, duration, title, feed, and update time in the existing user settings database, separately from feed cache files.
- Play podcast episodes with their show and episode metadata attached to the player playlist entry.
- Save progress periodically and when playback closes; resume in-progress episodes when selected.
- Mark an episode played near completion; expose Mark Played, Mark Unplayed, and Play from Beginning actions.
- Show New, In Progress, and Played state in the episode list.

### 2. Unified watch queue and library views

- Add All Episodes and Continue Watching views across subscriptions.
- Search and filter across all feeds by show, title, status, and downloaded state.
- [x] Add Up Next insertion, playlist reordering, and autoplay through the existing playlist player.
- [x] Add clear and remove controls for upcoming playlist items while preserving the active episode.
- [x] Keep episode identity and progress attached when an item moves from a feed view into the playlist.

### 3. Video episode support

- [x] Prefer video enclosures and offer a format choice when a feed exposes multiple media links.
- [x] Show publication date, media type, and feed artwork in episode details when supplied.
- [ ] Resolve formats against player capabilities, including HLS/DASH support.
- Show episode and show artwork, duration, publication date, and video/audio availability.
- Handle direct MP4/WebM and common HLS/DASH sources through existing playback paths, with clear errors for unsupported or expired enclosures.
- [x] Mark completed episode downloads and play the local copy when available.

### 4. Subscription management

- [x] Import and export OPML subscriptions, preserving feed URLs and supplied show titles in feed metadata.
- Add feed discovery/search, duplicate detection, redirects, and clearer validation errors.
- [x] Organize subscriptions into user-created groups.
- [x] Support per-show video/audio preference and download folder settings.
- [ ] Add podcast directory discovery/search.

### 5. Reliable refresh and maintenance

- [x] Add opt-in daily refresh, scheduled after startup and every 24 hours.
- [x] Add a configurable 1–168 hour refresh interval.
- [x] Add a persistent pause control that blocks manual and scheduled feed refreshes.
- [x] Surface last successful refresh and the latest refresh issue in each feed tooltip.
- [x] Show the next expected refresh in feed tooltips.
- [x] Mark feed cache stale when its last successful refresh is older than 1.5 configured intervals.
- [x] Preserve the last good feed cache and refresh timestamp when a response fails to parse.
- [x] Bound feed responses to 10 MB and 15 seconds, retry transient failures, and retain cached episodes offline.
- Add retention options for old feed entries and playback history without deleting downloaded media.

### 6. Release quality

- Add offline tests for identity, state persistence, refresh/deduplication, enclosure selection, queue transitions, and progress recovery.
- Verify direct video, audio-only, multiple enclosure, expired URL, deleted feed, restart/resume, and downloaded episode flows.
- Document setup, OPML migration, offline behavior, and video compatibility.

## Implementation order

Episode identity and resume are implemented. The current work adds cross-feed views and episode actions, followed by video and offline viewing support. Remaining queue management, feed discovery, and refresh reliability work can build on these pieces while retaining compatibility with existing subscriptions and the shared download manager.

## Work completed

- [x] Stable, feed-scoped episode identity with GUID and metadata fallbacks.
- [x] Persist progress and played state in the existing settings database, separate from refreshed feed data.
- [x] Carry show and episode metadata into the player and resume a seekable episode.
- [x] Save progress periodically, when switching episodes, on stop/close, and at app exit.
- [x] Show New, In Progress, and Played status, with mark and restart actions.
- [x] Add offline checks for identity, persistence, resume payloads, and UI status.

- [x] Add cross-feed All Episodes and Continue Watching views with status filters.
- [x] Search across episode metadata and subscribed show names.
- [x] Add podcast episodes to the end of the active playlist as Up Next items; they autoplay with episode metadata.
- [x] Reorder upcoming episodes in the playlist dialog.
- [x] Display completed downloads and play the local episode copy.
- [x] Retain episode identity and resume progress when playing downloaded copies.
- [x] Prefer video formats, show episode artwork/details, and import/export OPML subscriptions.
- [x] Show normalized episode duration and show identity when feed metadata is available.

Player capability checks for HLS/DASH and scheduled feed refresh remain open.

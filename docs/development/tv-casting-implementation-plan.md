# PlayForm TV casting implementation plan

Branch `feature/tv-casting` starts at `32f4049` on develop. Each commit changes one file. Keep the existing local player available throughout. Never start discovery or a server at application startup.

## User journey and boundaries

Open media, choose Media → Cast to TV, then select a connected screen, Google Cast device or DLNA MediaRenderer. Leave the controls, library, screen reader and subtitle speech on the computer. Provide an explicit return action and show connection progress. Do not change the OS display topology. An extended display can be HDMI or an already connected wireless display. It preserves mpv rendering and uses PlayForm's audio device selection.

For network devices, hand off at the playhead with the current pause state. Keep the local source open and paused so metadata, subtitles, original paths and playlists remain available. Route commands and the timeline to remote status. Resume from the last confirmed time on return. Stop and unexpected disconnection leave local playback paused. A completed item alone can advance the queue. Never persist generated URLs or overwrite the local volume with receiver volume.

## Implementation sequence

Each numbered unit targets one file. Follow-up tests and fixes retain the same one-file rule.

1. Declare receiver libraries in requirements-runtime.txt.
2. Include the runtime dependencies in build.py for the separately compiled media core.
3. Define device, source and status records in media_core/casting/__init__.py.
4. Select direct delivery or conversion from source tracks and user mode in planner.py.
5. Translate compatible active audio and picture controls in filters.py.
6. Prepare compatible FFmpeg media with cancellable jobs in transcode.py.
7. Publish one session's media via HTTP with range and subtitle support in server.py.
8. Convert loaded timed cues to WebVTT in captions.py.
9. Discover and control Chromecast receivers in google.py.
10. Discover and control DLNA renderers in dlna.py.
11. Coordinate discovery and endpoint selection in discovery.py.
12. Serialize transport commands, playback status and cleanup in session.py.
13. Expose receiver state through the instance controls in player/core/remote_playback.py.
14. Isolate the local monitor and route track starts in __AV_Player.py.
15. Route snapshots, speed and relative seeking in lazy_playlist_player.py.
16. Support selected screens in video_display_widget.py.
17. Provide an accessible chooser in gui/dialogs/cast_dialog.py.
18. Coordinate Qt events and handoff in player/core/cast_controller.py.
19. Integrate media changes, state, stop and volume in player_widget.py.
20. Preserve local volume for global shortcuts in global_playback_actions.py.
21. Preserve local volume for touch gestures in touch_actions.py.
22. Expose the actions in menu_manager.py.
23. Release the session on application exit in main_window.py.
24. Test media selection, filter rendering, captions and HTTP delivery.
25. Test receiver commands, end detection, cancellation and handoff with fake devices.
26. Exercise the chooser and connected display offscreen.
27. Document usage, limits and manual TV checks in the user guide.

## Delivery policy

Use a private LAN address routed to the selected receiver. Only publish the active file and explicit caption resource with random paths. Limit access to the selected receiver. Keep signed or split online sources on the computer when processing. Do not expose generic file, directory or proxy endpoints. Revoke access and remove temporary files on every exit. Prefer original media when compatible. Offer explicit conversion for incompatible receivers. Support finite, seekable conversion output and describe preparation time. Live sources need a receiver-compatible stream. Use extended display mode for arbitrary mpv rendering, reverse playback, protected or unsupported online media and precise local looping.

## Release checks

Run synthetic media through real FFmpeg and verify with ffprobe. Check HTTP HEAD, ranges, access control, revocation, worker cancellation, remote stop vs completion, stale events and paused handoff. Test keyboard navigation and local playback with receiver dependencies absent. On hardware, verify an MP4, an MKV with effects, audio, subtitles, remote pause, next, repeat, network loss, display removal and application exit. Check the packaged Windows application separately. Leave AirPlay and a dedicated receiver for a later release.

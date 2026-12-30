from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, QSignalBlocker, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QLabel, QMessageBox

from media_core.av_play import AVPlaybackState, AVPlaylistRepeatMode, AVPlaylistState
from media_core.casting import Device, Source
from media_core.casting.captions import webvtt
from media_core.casting.filters import audio_graph, picture_graph
from media_core.casting.session import Session
from .remote_playback import RemotePlayback


class CastController(QObject):
    received = Signal(int, str, object)
    activeChanged = Signal(bool)

    def __init__(self, widget, announce):
        super().__init__(widget)
        self.widget = widget
        self.player = widget.player
        self.announce = announce
        self.session = self.screen = None
        self.generation = 0
        self.current = None
        self.waiting_for_file = False
        self.track_timeout = QTimer(self)
        self.track_timeout.setSingleShot(True)
        self.track_timeout.timeout.connect(
            lambda: self.failed(_("The next track could not be opened for TV playback.")))
        self.banner = QLabel(widget)
        self.banner.setTextFormat(Qt.TextFormat.PlainText)
        self.banner.setWordWrap(True)
        self.banner.hide()
        widget.media_scroll.widget().layout().insertWidget(1, self.banner)
        self.received.connect(self.receive, Qt.ConnectionType.QueuedConnection)
        QGuiApplication.instance().screenRemoved.connect(self.screen_removed)

    def message(self, message):
        self.banner.setText(message)
        self.banner.show()
        self.announce(message)

    def choose(self):
        from gui.dialogs.cast_dialog import CastDialog
        if not self.player.local_instance:
            QMessageBox.information(self.widget, _("Cast to TV"), _("Open media first."))
            return
        dialog = CastDialog(self.widget, self.widget.window().screen())
        try:
            if not dialog.exec() or not dialog.target:
                return
            target = dialog.target
            if not isinstance(target, Device):
                if target in QGuiApplication.screens():
                    self.screen = target
                    if self.widget.video_display._fullscreen:
                        self.widget._on_fullscreen_toggled(False)
                        self.screen = target
                    self.widget._on_fullscreen_toggled(True)
                    self.activeChanged.emit(True)
                return
            self.start(target, dialog.mode.currentData(), dialog.captions.isChecked())
        finally:
            dialog.deleteLater()

    def screen_removed(self, screen):
        if screen == self.screen:
            self.disconnect_tv()

    def start(self, device, mode, captions):
        p = self.player
        instance = p.local_instance
        if self.session or not instance or p.is_reverse_playback_active():
            QMessageBox.information(self.widget, _("Cast to TV"), _("Start normal forward playback first."))
            return
        paused = instance.get_playback_state() == AVPlaybackState.AV_STATE_PAUSED
        start = instance.get_position()
        self.mode, self.captions = mode, captions
        self.has_played = False
        self.session = Session(device, self.received.emit)
        p.remote = RemotePlayback(p, self.submit)
        instance.pause()
        slider = self.widget.player_controls.volume_slider
        with QSignalBlocker(slider):
            slider.setMaximum(100)
        self.session.start()
        self.activeChanged.emit(True)
        self.load(start, paused)

    def submit(self, action, value):
        if not self.session:
            return
        remote = self.player.remote
        if action == "clear":
            # Navigation invalidates the old receiver before URL resolution.
            self.generation += 1
            self.current = None
            self.waiting_for_file = True
            remote.begin(paused=bool(value))
            self.track_timeout.start(60000)
            self.message(_("Opening the next track…"))
            self.session.submit(self.generation, "clear", None)
        elif action == "stop":
            self.stop()
        elif action == "restart":
            if self.waiting_for_file:
                remote.begin()
                self.track_timeout.start(60000)
            else:
                self.load()
        elif not self.waiting_for_file:
            self.session.submit(self.generation, action, value)

    def stop(self):
        # Stop just this item. Keep the selected output and paused local
        # instance so Play, Next and opening a new playlist stay on the TV.
        self.track_timeout.stop()
        self.generation += 1
        self.session.submit(self.generation, "clear", None)
        self.player.remote.stopped()
        self.message(_("Casting to {name}").format(name=self.session.device.name))
        self.widget._update_player_state()

    def file_loaded(self, start):
        if not self.session or not self.waiting_for_file:
            return
        self.waiting_for_file = False
        self.track_timeout.stop()
        state = self.player.remote.status.state
        if state == "stopped":
            self.current = self.player.local_instance.file_path
            return
        self.load(start, paused=state == "paused")

    def load(self, start=0, paused=False):
        if not self.session:
            return
        self.track_timeout.stop()
        from tools.ffmpeg_handler import FFmpegHandler
        self.generation += 1
        w, p = self.widget, self.player
        local = p.local_instance
        try:
            path = local.file_path
            self.current = path
            snapshot = p.local_snapshot()
            video = not (p.vid_is_audio_only(snapshot["vid"]) if snapshot.get("ok") else p.is_audio_only())
            duration = snapshot.get("duration") or local.get_length() or 0
            p.remote.video = video
            p.remote.begin(start, duration, paused)
            stream = None if p.is_queue_track_active() else p.get_streaming_url(p.get_current_track_index())
            separate = stream.audio_url if stream and stream.url == path else ""
            audio, skipped = audio_graph(p.cast_audio_effects(), p.get_audio_delay())
            controls, filters = w.player_controls, w.filters_widget
            picture = picture_graph(
                filters.brightness_spin.value(), filters.contrast_spin.value(),
                filters.saturation_spin.value(), filters.gamma_spin.value(), filters.hue_spin.value(),
                controls.video_rotate, controls.is_flip_horizontal, controls.is_flip_vertical)
            text = ""
            if video and self.captions and p.get_subtitle_visibility():
                text = webvtt(w.subtitle_manager.subtitles, p.get_subtitle_delay())
            ffmpeg, ffprobe = FFmpegHandler.get_ffmpeg_binary()
            source = Source(path, Path(path).name if Path(path).is_absolute() else "PlayForm", duration, video,
                            start, paused, separate or "", audio, picture if video else "", text,
                            self.mode, str(ffmpeg), str(ffprobe or "ffprobe"), controls.current_speed,
                            **p.remote.audio_settings)
            self.note = _(" Some effects need a connected display.") if skipped else ""
            self.ready = False
            self.message(_("Preparing TV playback…") + self.note)
            self.source = source
            self.submit("load", source)
        except Exception:
            self.failed(_("Could not prepare the selected track for the TV."))

    @Slot(int, str, object)
    def receive(self, token, event, value):
        p = self.player
        if not self.session or token != self.generation or not p.local_instance or self.waiting_for_file:
            return
        if p.local_instance.file_path != self.current:
            return
        if event == "status":
            p.remote.update(value)
            if not self.ready:
                self.ready = True
                self.has_played = True
                self.message(_("Casting to {name}").format(name=self.session.device.name) + self.note)
            self.widget._update_player_state()
        elif event in ("info", "warning"):
            self.message(value + self.note)
        elif event == "error":
            self.failed(value)
        elif event == "stopped":
            self.stop()
        elif event == "finished":
            if p.is_auto_play_enabled():
                mode = p.get_playlist_repeat_mode()
                repeat = mode == AVPlaylistRepeatMode.REPEAT_ONE or (
                    mode == AVPlaylistRepeatMode.REPEAT_ALL and len(p.current_playlist) == 1)
                if repeat and not p.get_queue() and not p.is_queue_track_active():
                    # Reuse the prepared file. Reopening mpv and converting a
                    # whole movie on every repeat can take several minutes.
                    self.generation += 1
                    p.remote.begin(duration=self.source.duration)
                    self.source = replace(self.source, start=0, paused=False,
                                          rate=self.widget.player_controls.current_speed,
                                          **p.remote.audio_settings)
                    self.submit("repeat", self.source)
                    return
                p.next()
                if p.get_playlist_state() != AVPlaylistState.FINISHED:
                    if not p.is_queue_track_active():
                        self.widget._update_current_track(p.get_current_track_index())
                    return
            self.stop()

    def failed(self, message):
        if self.session and self.has_played:
            # A bad item should not redirect the rest of a playlist to the PC.
            self.stop()
        else:
            self.disconnect_tv(False)
        self.announce(message)
        QMessageBox.warning(self.widget, _("Cast to TV"), message)

    def disconnect_tv(self, resume=True, shutdown=False):
        if self.screen is not None:
            self.screen = None
            self.widget._on_fullscreen_toggled(False)
            self.activeChanged.emit(False)
        if not self.session:
            return
        p = self.player
        self.track_timeout.stop()
        self.waiting_for_file = False
        session, self.session = self.session, None
        self.generation += 1
        session.submit(self.generation, "close")
        status = p.remote.status
        p.remote = None
        self.banner.hide()
        self.widget.player_controls.volume_slider.setMaximum(300)
        self.activeChanged.emit(False)
        if shutdown:
            session.join(timeout=7)
            return
        local = p.local_instance
        if local and local.file_path == getattr(self, "current", None):
            p.set_playback_speed(self.widget.player_controls.current_speed)
            if status.duration and p.can_seek():
                local.set_position(status.position)
            if resume and status.state == "playing":
                local.play()
            else:
                local.pause()
        self.announce(_("TV playback ended."))

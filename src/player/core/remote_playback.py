"""Local metadata and filters, remote transport. No network calls from Qt."""
from dataclasses import replace
from time import monotonic

from media_core.av_play import AVMuteState, AVPlaybackState
from media_core.casting import Status


class RemotePlayback:
    def __init__(self, player, submit):
        self.player = player
        self.submit = submit
        self._pending = {}
        self.audio_settings = {}
        if player.local_instance.get_mute_state() == AVMuteState.AV_AUDIO_MUTED:
            self.audio_settings["muted"] = True
        self.status = Status("buffering", **self.audio_settings)
        self.video = True

    def __getattr__(self, attr):
        return getattr(self.player.local_instance, attr)

    def begin(self, start=0, duration=0, paused=False):
        self._pending.clear()
        self.status = replace(self.status, state="paused" if paused else "buffering",
                              position=start, duration=duration, seekable=False)

    def stopped(self):
        self._pending.clear()
        self.status = replace(self.status, state="stopped", position=0, seekable=False)

    def _request(self, field, value):
        # Let a second click toggle the requested value even while the TV
        # is still reporting its previous state. Eventually trust the TV
        # again if a command was rejected or the hardware remote was used.
        self.status = replace(self.status, **{field: value})
        self._pending[field] = monotonic() + 3

    def update(self, status):
        if not status.duration:
            status = replace(status, duration=self.status.duration)
        for field, deadline in list(self._pending.items()):
            value = getattr(self.status, field)
            if getattr(status, field) == value or monotonic() >= deadline:
                del self._pending[field]
            else:
                status = replace(status, **{field: value})
        for field in self.audio_settings:
            self.audio_settings[field] = getattr(status, field)
        self.status = status

    def get_playback_state(self):
        return {"playing": AVPlaybackState.AV_STATE_PLAYING,
                "stopped": AVPlaybackState.AV_STATE_STOPPED,
                "buffering": AVPlaybackState.AV_STATE_PLAYING,
                "paused": AVPlaybackState.AV_STATE_PAUSED}.get(
                    self.status.state, AVPlaybackState.AV_STATE_BUFFERING)

    def get_mute_state(self):
        return (AVMuteState.AV_AUDIO_MUTED if self.status.muted
                else AVMuteState.AV_AUDIO_UNMUTED)

    def get_position(self):
        return self.status.position

    def get_length(self):
        return self.status.duration

    def get_volume(self):
        return self.status.volume

    def snapshot(self):
        s = self.status
        return dict(ok=True, time_pos=None if s.state == "stopped" else s.position, duration=s.duration,
                    mute=s.muted, volume=s.volume, vid=1 if self.video else "no")

    def play(self):
        if self.status.state == "stopped":
            self.submit("restart", None)
            return
        self._request("state", "playing")
        self.submit("play", None)

    def stop(self):
        self.submit("stop", None)

    def pause(self):
        if self.status.state != "stopped":
            self._request("state", "paused")
            self.submit("pause", None)

    def _audio(self, field, value):
        self.audio_settings[field] = value
        self._request(field, value)
        if self.status.state != "stopped":
            self.submit("mute" if field == "muted" else field, value)

    def mute(self):
        self._audio("muted", True)

    def unmute(self):
        self._audio("muted", False)

    def set_position(self, seconds):
        if self.status.seekable and self.status.duration:
            self.submit("seek", max(0, min(seconds, self.status.duration)))

    def set_volume(self, percent):
        self._audio("volume", max(0, min(percent, 100)))

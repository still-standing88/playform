"""Local metadata and filters, remote transport. No network calls from Qt."""
from media_core.av_play import AVMuteState, AVPlaybackState
from media_core.casting import Status


class RemotePlayback:
    def __init__(self, player, submit, stop):
        self.player = player
        self.submit = submit
        self.stop = stop
        self.status = Status("buffering")
        self.video = True

    def __getattr__(self, attr):
        return getattr(self.player.local_instance, attr)

    def get_playback_state(self):
        return {"playing": AVPlaybackState.AV_STATE_PLAYING,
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
        return dict(ok=True, time_pos=s.position, duration=s.duration,
                    mute=s.muted, volume=s.volume, vid=1 if self.video else "no")

    def play(self):
        self.submit("play", None)

    def pause(self):
        self.submit("pause", None)

    def mute(self):
        self.submit("mute", True)

    def unmute(self):
        self.submit("mute", False)

    def set_position(self, seconds):
        if self.status.seekable and self.status.duration:
            self.submit("seek", max(0, min(seconds, self.status.duration)))

    def set_volume(self, percent):
        self.submit("volume", max(0, min(percent, 100)))

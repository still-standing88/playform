"""TV playback. Load optional network dependencies only on demand."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Device:
    kind: str
    name: str
    host: str
    endpoint: str = ""
    port: int = 0


@dataclass(frozen=True)
class Source:
    path: str = field(repr=False)
    title: str
    duration: float
    video: bool
    start: float = 0
    paused: bool = False
    audio: str = field(default="", repr=False)
    audio_filters: str = ""
    video_filters: str = ""
    captions: str = field(default="", repr=False)
    mode: str = "auto"
    ffmpeg: str = "ffmpeg"
    ffprobe: str = "ffprobe"
    rate: float = 1.0


@dataclass(frozen=True)
class Status:
    state: str
    position: float = 0
    duration: float = 0
    volume: float = 0
    muted: bool = False
    seekable: bool = False


class CastError(Exception):
    """Safe to display without including a media URL."""

"""TV playback. Load optional network dependencies only on demand."""
from dataclasses import dataclass, field
import unicodedata


def _device_name(value):
    """Return a safe, normalized Unicode name for display and sorting."""
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    elif value is None:
        value = ""
    elif not isinstance(value, str):
        value = str(value)

    # Replace lone surrogates some platform APIs may return. They are not valid
    # Unicode text and can otherwise fail in Qt or when sorting device names.
    value = value.encode("utf-8", errors="replace").decode("utf-8")
    return unicodedata.normalize("NFC", value).strip()


@dataclass(frozen=True)
class Device:
    kind: str
    name: str
    host: str
    endpoint: str = ""
    port: int = 0

    def __post_init__(self):
        name = _device_name(self.name) or _device_name(self.host)
        object.__setattr__(self, "name", name)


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
    muted: bool | None = None
    volume: float | None = None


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

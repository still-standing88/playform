from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from . import CastError, Source


@dataclass(frozen=True)
class Plan:
    mime: str
    suffix: str
    convert: bool = False
    copy_video: bool = False
    copy_audio: bool = False


def plan(source: Source, streams: list[dict]) -> Plan:
    web = urlsplit(source.path).scheme.lower() in ("http", "https")
    if not web and not Path(source.path).is_file():
        raise CastError(_("Select a local media file or an HTTP stream."))
    ext = Path(urlsplit(source.path).path if web else source.path).suffix.lower()
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), {})
    video_ok = (video.get("codec_name") == "h264" and video.get("pix_fmt") == "yuv420p"
                and video.get("width", 0) <= 1920 and video.get("height", 0) <= 1080)
    audio_ok = audio.get("codec_name") == "aac" and audio.get("channels", 2) <= 2
    direct = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mp3": "audio/mpeg",
              ".m4a": "audio/mp4", ".aac": "audio/aac", ".webm": "video/webm",
              ".mkv": "video/x-matroska", ".wav": "audio/wav", ".flac": "audio/flac",
              ".ogg": "audio/ogg", ".m3u8": "application/vnd.apple.mpegurl"}
    compatible = (ext in (".mp3", ".aac") or (ext == ".m4a" and audio_ok)
                  or (ext in (".mp4", ".m4v") and video_ok and (not audio or audio_ok)))
    if source.mode == "direct" and source.audio:
        raise CastError(_("Separate audio and video require automatic or converted playback."))
    if source.mode == "direct" or (web and not source.duration and not source.audio) or (
            source.mode == "auto" and compatible and not web
            and not (source.audio or source.video_filters or source.audio_filters)):
        return Plan(direct.get(ext, "video/mp4" if source.video else "audio/mpeg"), ext)
    if not source.duration:
        raise CastError(_("Live sources require a compatible direct stream or an extended display."))
    if source.video:
        return Plan("video/mp4", ".mp4", True,
                    video_ok and not source.video_filters and source.mode != "convert",
                    audio_ok and not source.audio_filters and not source.audio and source.mode != "convert")
    return Plan("audio/mpeg", ".mp3", True)

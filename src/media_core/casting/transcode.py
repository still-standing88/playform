import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
from urllib.parse import urlsplit

from . import CastError
from .planner import plan


async def execute(*args, timeout=None):
    process = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        stdin=asyncio.subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        data, _errors = await asyncio.wait_for(process.communicate(), timeout)
        if process.returncode:
            raise CastError(_("Media preparation failed. Check FFmpeg, disk space and stream availability."))
        return data
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


async def prepare(source, folder, notify):
    web = urlsplit(source.path).scheme.lower() in ("http", "https")
    if web and (urlsplit(source.path).username or urlsplit(source.path).password):
        raise CastError(_("Use a connected screen for authenticated media."))
    streams = []
    if not web and source.mode == "auto" and os.path.isfile(source.path):
        try:
            data = await execute(source.ffprobe, "-v", "error", "-show_streams",
                                 "-of", "json", os.path.abspath(source.path), timeout=12)
            streams = json.loads(data)["streams"]
        except (OSError, CastError, TimeoutError, ValueError, KeyError):
            pass
    choice = plan(source, streams)
    if not choice.convert:
        notify(_("Direct playback"))
        return source.path, choice.mime
    notify(_("Preparing a seekable copy with FFmpeg. Long videos can take several minutes."))
    output = Path(folder) / ("media" + choice.suffix)
    args = [source.ffmpeg, "-nostdin", "-v", "error"]
    for location in filter(None, (source.path, source.audio)):
        if urlsplit(location).scheme.lower() in ("http", "https"):
            args += ["-protocol_whitelist", "http,https,tcp,tls,crypto", "-rw_timeout", "15000000"]
        else:
            location = os.path.abspath(location)
        args += ["-i", location]
    if source.video:
        args += ["-map", "0:V:0", "-movflags", "+faststart"]
        if choice.copy_video:
            args += ["-c:v", "copy"]
        else:
            size = ("scale=w='min(iw,1920)':h='min(ih,1080)':"
                    "force_original_aspect_ratio=decrease:force_divisible_by=2")
            args += ["-vf", ",".join(filter(None, (source.video_filters, size))),
                     "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                     "-crf", "22", "-maxrate", "8M", "-bufsize", "16M"]
    args += ["-map", "1:a:0" if source.audio else ("0:a:0?" if source.video else "0:a:0")]
    if choice.copy_audio:
        args += ["-c:a", "copy"]
    else:
        if source.audio_filters:
            args += ["-af", source.audio_filters]
        args += ["-c:a", "aac" if source.video else "libmp3lame", "-ac", "2", "-b:a", "192k"]
    if shutil.disk_usage(folder).free < 64 * 1024 * 1024:
        raise CastError(_("Free up space for a temporary media copy."))
    await execute(*args, "-t", str(source.duration), "-map_metadata", "-1", str(output))
    if not output.stat().st_size:
        raise CastError(_("FFmpeg produced an empty file."))
    return str(output), choice.mime

"""One rendering path for analysis, previews and final encodes."""
import json
from collections import deque
from dataclasses import dataclass

from media_core.ffmpeg import FFmpeg
from .compiler import graph, measurement


@dataclass(frozen=True)
class Media:
    rate: int
    channels: int
    video: bool
    duration: str


def probe(binary, path, *, watch=lambda process: None):
    command = (FFmpeg(executable=binary).option("v", "error").option("of", "json")
              .option("show_streams").option("show_format").input(path))
    watch(command)
    result = command.execute(timeout=30)
    data = json.loads(result)
    streams = data.get("streams", [])
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not audio or not int(audio.get("sample_rate", 0)):
        raise ValueError(_("No readable audio stream"))
    video = any(s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
                for s in streams)
    return Media(int(audio["sample_rate"]), int(audio["channels"]), video,
                 data.get("format", {}).get("duration", "?"))


def render(binary, path, output, plan, rate, *, seconds=None, original=False,
           log=lambda line: None, progress=lambda line: None, watch=lambda process: None):
    def command(filters, assets):
        ff = FFmpeg(executable=binary).option("nostdin").option("y")
        ff.option("abort_on", "empty_output_stream").input(path)
        for asset in assets:
            ff.input(asset)
        ff.option("filter_complex", filters)
        ff.on("stderr", log)
        ff.on("progress", lambda p: progress(f"{p.time}   {p.speed:.2f}x"))
        return ff

    def analyze(kind, filters, assets):
        lines = deque(maxlen=100)
        progress(f"Measuring {kind}")
        ff = command(filters, assets)
        ff.on("stderr", lines.append)
        ff.output("-", map="[out]", f="null")
        watch(ff)
        ff.execute()
        return measurement(kind, lines)

    filters, assets = ("[0:a:0]anull[out]", []) if original else graph(plan, rate, analyze)
    ff = command(filters, assets)
    options = dict(plan.options)
    if seconds is not None:
        options = {"c:a": "pcm_s16le", "t": seconds, "ac": 2}
    options["map"] = ["0:V:0", "[out]"] if plan.video and seconds is None else "[out]"
    ff.output(output, **options)
    progress("Rendering processed audio" if not original else "Rendering original audio")
    watch(ff)
    ff.execute()

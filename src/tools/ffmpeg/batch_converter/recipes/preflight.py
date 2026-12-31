"""Resolve a stable list of files before displaying the run confirmation."""
import os
from dataclasses import dataclass
from pathlib import Path

from media_core.ffmpeg import FFmpeg
from media_core.ffmpeg.effects_catalog import get_effect
from media_core.ffmpeg.conversion_job import ConversionRunner, resolve_files_from_entries
from media_core.ffmpeg.format_capabilities import get_format
from .render import probe


@dataclass(frozen=True)
class Entry:
    path: str
    output: str
    rate: int = 0
    detail: str = ""
    skip: str = ""
    error: str = ""


def identity(path):
    return os.path.normcase(os.path.realpath(path))


def check_tools(binary, plan, watch=lambda process: None):
    """Query the selected build, since filter and encoder sets differ by build."""
    for option, required in (("filters", plan.filters()),
                             ("encoders", {v for k, v in plan.options if k in ("c:v", "c:a")})):
        command = FFmpeg(executable=binary).option("hide_banner").option(option)
        watch(command)
        lines = command.execute(timeout=15).decode(errors="replace").splitlines()
        available = {parts[1] for line in lines if len(parts := line.split()) >= 2}
        missing = required - available
        if missing:
            message = _("Missing FFmpeg filters: {names}") if option == "filters" else _("Missing FFmpeg encoders: {names}")
            raise ValueError(message.format(names=", ".join(sorted(missing))))


def review(entries, convert, dest, plan, ffprobe, cancelled=lambda: False, watch=lambda process: None):
    resolver = ConversionRunner([], convert, [], dest)
    files = resolve_files_from_entries(entries)
    if not files:
        raise ValueError(_("No files matched the selected sources"))
    protected = {identity(path) for path, root in files}
    for key, params in plan.chain():
        if key == "convolution_reverb":
            asset = params["impulse_response_path"]
            probe(ffprobe, asset, watch=watch)
            protected.add(identity(asset))
    if dest.get("create_log_file"):
        log_path = dest.get("log_file_path")
        if not log_path or identity(log_path) in protected:
            raise ValueError(_("Choose a separate log file"))
        if not Path(log_path).parent.is_dir() or Path(log_path).is_dir():
            raise ValueError(_("Choose a log file in an existing folder"))
        protected.add(identity(log_path))
    results = []
    destinations = set()
    seen = set()
    for path, root in files:
        if cancelled():
            raise InterruptedError()
        output = resolver._resolve_output_path(path, root)
        if not output:
            raise ValueError(_("Select a destination folder"))
        target = identity(output)
        source = identity(path)
        reason = ""
        if source in seen:
            reason = _("Duplicate source")
        elif target in protected:
            reason = _("Would replace an input, asset or log")
        elif target in destinations:
            reason = _("Another input has the same output name")
        elif Path(output).is_dir():
            reason = _("Output is a directory")
        elif os.path.lexists(output) and not dest.get("overwrite_existing"):
            reason = _("Output already exists")
        seen.add(source)
        if reason:
            results.append(Entry(path, output, skip=reason))
            continue
        destinations.add(target)
        try:
            media = probe(ffprobe, path, watch=watch)
            if plan.video and not media.video:
                raise ValueError(_("Video output needs a video stream"))
            if not plan.video:
                limit = get_format(convert["format_id"]).max_channels
                if limit and media.channels > limit:
                    raise ValueError(_("Format supports at most {limit} channels").format(limit=limit))
            for key, values in plan.chain():
                if key in {"highpass", "lowpass", "bandpass", "notch", "bass_adjust", "treble_adjust"}:
                    if values["frequency"] >= media.rate / 2:
                        raise ValueError(_("{effect} frequency must be below {limit:g} Hz").format(
                            effect=_(get_effect(key).label), limit=media.rate / 2))
            kind = _("Video") if media.video else _("Audio")
            detail = _("{kind} — {duration} s, {channels} ch, {rate} Hz").format(
                kind=kind, duration=media.duration, channels=media.channels, rate=media.rate)
            if Path(output).exists():
                detail += _(" — replace existing file")
            results.append(Entry(path, output, media.rate, detail))
        except Exception as error:
            results.append(Entry(path, output, error=str(error) or _("Unable to probe file")))
    return tuple(results)

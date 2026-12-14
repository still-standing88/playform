"""Resolve a stable list of files before displaying the run confirmation."""
import os
from dataclasses import dataclass
from pathlib import Path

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


def review(entries, convert, dest, plan, ffprobe, cancelled=lambda: False):
    resolver = ConversionRunner([], convert, [], dest)
    files = resolve_files_from_entries(entries)
    if not files:
        raise ValueError("No files matched the selected sources")
    protected = {identity(path) for path, root in files}
    for key, params in plan.chain():
        if key == "convolution_reverb":
            asset = params["impulse_response_path"]
            probe(ffprobe, asset)
            protected.add(identity(asset))
    if dest.get("create_log_file"):
        log_path = dest.get("log_file_path")
        if not log_path or identity(log_path) in protected:
            raise ValueError("Choose a separate log file")
        protected.add(identity(log_path))
    results = []
    destinations = set()
    seen = set()
    for path, root in files:
        if cancelled():
            raise InterruptedError()
        output = resolver._resolve_output_path(path, root)
        if not output:
            raise ValueError("Select a destination folder")
        target = identity(output)
        source = identity(path)
        reason = ""
        if source in seen:
            reason = "Duplicate source"
        elif target in protected:
            reason = "Would replace an input, asset or log"
        elif target in destinations:
            reason = "Another input has the same output name"
        elif os.path.lexists(output) and not dest.get("overwrite_existing"):
            reason = "Output already exists"
        seen.add(source)
        if reason:
            results.append(Entry(path, output, skip=reason))
            continue
        destinations.add(target)
        try:
            media = probe(ffprobe, path)
            if plan.video and not media.video:
                raise ValueError("Video output needs a video stream")
            if not plan.video:
                limit = get_format(convert["format_id"]).max_channels
                if limit and media.channels > limit:
                    raise ValueError(f"Format supports at most {limit} channels")
            for key, values in plan.chain():
                if key in {"highpass", "lowpass", "bandpass", "notch", "bass_adjust", "treble_adjust"}:
                    if values["frequency"] >= media.rate / 2:
                        raise ValueError(f"{key} frequency must be below {media.rate / 2:g} Hz")
            detail = f"{media.duration} s, {media.channels} ch, {media.rate} Hz"
            if Path(output).exists():
                detail += " — replace existing file"
            results.append(Entry(path, output, media.rate, detail))
        except Exception as error:
            results.append(Entry(path, output, error=str(error) or "Unable to probe file"))
    return tuple(results)

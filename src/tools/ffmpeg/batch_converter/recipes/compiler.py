"""Compile ordered audio graphs. Analysis runs on the prefix at its actual position."""
import re
from dataclasses import dataclass

from media_core.ffmpeg.effects_catalog import get_effect
from media_core.ffmpeg.format_capabilities import build_ffmpeg_output_options
from .validation import validate, check_convert

CHANGES_TIME = {
    "silence_leading", "silence_trailing", "silence_all", "silence_custom",
    "trim", "speed_no_pitch", "delay", "echo", "chorus", "reverb_simple",
}
METERS = {"max_volume": "volumedetect", "mean_volume": "volumedetect", "track_gain": "replaygain"}


@dataclass(frozen=True)
class Plan:
    steps: tuple
    options: tuple
    video: bool

    def chain(self):
        return [(key, dict(values)) for key, values in self.steps]

    def describe(self):
        for key, params in self.chain():
            effect = get_effect(key)
            action = effect.needs_analysis_pass
            if action:
                detail = METERS[action] + " → volume"
            elif key == "pitch_no_speed":
                detail = "asetrate → aresample → atempo"
            else:
                detail = effect.build_filter(params)
            yield f"{effect.label}   {detail}"


def compile_recipe(data, convert):
    chain = validate(data)
    check_convert(convert)
    video = convert["mode"] == "video"
    if video:
        output = {"c:v": convert["codec"]}
        for key, flag in (("resolution", "s"), ("video_bit_rate", "b:v"), ("framerate", "r")):
            if convert.get(key):
                output[flag] = convert[key]
    else:
        output = build_ffmpeg_output_options(
            convert["format_id"], sample_rate=convert.get("sample_rate"),
            bit_depth=convert.get("bit_depth"), bitrate_kbps=convert.get("bit_rate_kbps"),
            vbr_quality=convert.get("vbr_quality"), codec_option_values=convert.get("codec_option_values"))
    steps = tuple((key, tuple(values.items())) for key, values in chain)
    return Plan(steps, tuple((k, int(v) if type(v) is bool else v) for k, v in output.items()), video)


def measurement(kind, lines):
    pattern = re.compile(rf"{kind}\s*[:=]\s*([+-]?\d+(?:\.\d+)?)\s*dB")
    for line in reversed(lines):
        match = pattern.search(line)
        if match:
            return float(match[1])
    raise ValueError(f"No usable {kind} measurement from FFmpeg")


def graph(plan, sample_rate, analyze):
    inputs = []
    parts = []
    source = "[0:a:0]"
    for index, (key, params) in enumerate(plan.chain()):
        effect = get_effect(key)
        if effect.needs_analysis_pass:
            kind = effect.needs_analysis_pass
            prefix = ";".join(parts + [source + METERS[kind] + "[out]"])
            params["_measured_db"] = analyze(kind, prefix, tuple(inputs))
        if key == "pitch_no_speed":
            params["_source_sample_rate"] = sample_rate
        if effect.needs_secondary_input:
            inputs.append(params["impulse_response_path"])
            source += f"[{len(inputs)}:a:0]"
        stage = effect.build_filter(params)
        if key == "silence_trailing":
            # stop_periods=1 alone would discard everything after an internal pause.
            stage = f"areverse,{stage.replace('stop_', 'start_')},areverse"
        if key == "loudnorm":
            stage += f",aresample={sample_rate}"
        target = f"[s{index}]"
        parts.append(source + stage + target)
        source = target
    return ";".join(parts + [source + "anull[out]"]), inputs

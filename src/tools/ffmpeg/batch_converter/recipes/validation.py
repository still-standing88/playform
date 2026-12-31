"""Only catalog-defined values may reach FFmpeg or the conversion panels."""
import math
from pathlib import Path

from media_core.ffmpeg.effects_catalog import EFFECTS_BY_ID
from media_core.ffmpeg.format_capabilities import get_format_ids, get_format, get_video_formats_map
from utilities.parameter_labels import choice_label, parameter_label
from .schema import check_shape


def parameters(specs, values):
    if not isinstance(values, dict) or set(values) - {p.key for p in specs}:
        raise ValueError(_("Unexpected parameter"))
    result = {}
    for p in specs:
        value = values.get(p.key, p.default)
        if value is None and p.default is None:
            continue
        if p.kind == "choice":
            valid = any(type(value) is type(c) and value == c for c in p.choices)
        elif p.kind == "bool":
            valid = type(value) is bool
        elif p.kind == "file":
            valid = isinstance(value, str) and len(value) <= 4096 and "\0" not in value
        else:
            valid = (type(value) in ((int,) if p.kind == "int" else (int, float))
                     and abs(value) < 1e12 and math.isfinite(value)
                     and (not p.value_range or p.value_range[0] <= value <= p.value_range[1]))
        if not valid:
            if p.choices:
                expected = ", ".join(map(choice_label, p.choices))
            elif p.value_range:
                expected = " – ".join(map(str, p.value_range))
            elif p.kind == "bool":
                expected = f"{_('Yes')} / {_('No')}"
            else:
                expected = _("File") if p.kind == "file" else p.kind
            raise ValueError(_("Invalid value for {label}. Expected: {expected}").format(
                label=parameter_label(p), expected=expected))
        result[p.key] = value
    return result


def check_convert(state):
    if not isinstance(state, dict):
        raise ValueError(_("Expected conversion settings"))
    if state.get("mode") == "video":
        formats = get_video_formats_map()
        label = state.get("format_label")
        if not isinstance(label, str) or label not in formats or state.get("codec") != formats[label]:
            raise ValueError(_("Invalid video format or codec"))
        choices = dict(resolution=["3840x2160", "1920x1080", "1280x720", "854x480"],
                       video_bit_rate=["500k", "1000k", "2000k", "4000k", "6000k", "8000k", "12000k"],
                       framerate=["24", "25", "30", "50", "60"])
        allowed = {"mode", "format_label", "codec"}
    elif state.get("mode") == "audio" and state.get("format_id") in get_format_ids():
        fmt = get_format(state["format_id"])
        parameters(fmt.codec_options, state.get("codec_option_values", {}))
        choices = dict(sample_rate=[0, *(fmt.sample_rates or [])],
                       bit_depth=[0, *(fmt.bit_depths or [])],
                       bit_rate_kbps=[0, *(fmt.bitrates_kbps or [])],
                       vbr_quality=[fmt.default_vbr_quality])
        if state.get("vbr_quality") is not None and state.get("bit_rate_kbps") is not None:
            raise ValueError(_("Choose either variable quality or a bit rate"))
        allowed = {"mode", "format_id", "codec_option_values"}
    else:
        raise ValueError(_("Unknown conversion format"))
    if set(state) - allowed - choices.keys():
        raise ValueError(_("Unexpected conversion option"))
    for key, options in choices.items():
        value = state.get(key)
        if value is not None and not any(value == opt and type(value) is type(opt) for opt in options):
            raise ValueError(_("Unsupported setting: {key}").format(key=key))


def validate(data, *, require_files=True, allow_unknown=False):
    check_shape(data)
    if data.get("convert") is not None:
        check_convert(data["convert"])
    chain = []
    for index, item in enumerate(data["steps"], 1):
        key = item["effect"]
        effect = EFFECTS_BY_ID.get(key)
        if not effect:
            if item["enabled"] and not allow_unknown:
                raise ValueError(_("Step {index} ({key}) is unavailable. Disable or remove it.").format(index=index, key=key))
            continue
        try:
            values = parameters(effect.params, item["params"])
            if not item["enabled"]:
                continue
            # Some catalog endpoints are outside FFmpeg's accepted domain.
            if key == "limiter" and values["limit_db"] < 20 * math.log10(0.0625):
                raise ValueError(_("Use a limit of at least -24.082 dB"))
            if key == "phaser" and (values["speed"] > 2 or not values["delay_ms"]):
                raise ValueError(_("Choose a positive delay and speed up to 2 Hz"))
            if key == "echo" and not values["delay_ms"]:
                raise ValueError(_("Choose a positive echo delay"))
            if key in {"echo", "reverb_simple"} and values["decay"] < 0.001:
                raise ValueError(_("Choose a decay of at least 0.001"))
            if key == "trim":
                # The shared numeric form represents an unset end with zero.
                if values.get("end_time") == 0:
                    values.pop("end_time")
                start = values.get("start_time", 0)
                if values["mode"] == "start_duration":
                    if not values.get("duration"):
                        raise ValueError(_("Enter a positive duration"))
                elif values.get("end_time") is not None and values["end_time"] <= start:
                    raise ValueError(_("End must be after start"))
            if effect.needs_secondary_input and require_files:
                path = Path(values["impulse_response_path"])
                if not path.is_absolute() or not path.is_file():
                    raise ValueError(_("Choose a local impulse response file"))
            chain.append((key, values))
        except (ValueError, OSError) as error:
            raise ValueError(_("Step {index} ({effect}) — {error}").format(
                index=index, effect=_(effect.label), error=error)) from error
    return chain

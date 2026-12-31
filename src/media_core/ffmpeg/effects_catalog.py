from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from utilities.i18n import N_


@dataclass(frozen=True)
class EffectParam:
    key: str
    label: str
    kind: str  # "int" | "float" | "choice" | "bool" | "time" | "file"
    default: object
    value_range: Optional[tuple] = None
    choices: Optional[list] = None
    suffix: str = ""
    band: Optional[int] = None


@dataclass(frozen=True)
class EffectDefinition:
    id: str
    label: str
    branch: str  # "edits" | "filters"
    category: str
    manual_source: str
    params: list = field(default_factory=list)
    build_filter: Optional[Callable[[dict], str]] = None
    needs_secondary_input: bool = False
    needs_analysis_pass: Optional[str] = None  # "max_volume" | "mean_volume" | None


def _fmt(value) -> str:
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return str(value)


def _volume_filter(values: dict) -> str:
    mode = values.get("mode", "increase")
    amount = values.get("amount", 0)
    if mode == "multiply":
        return f"volume={_fmt(amount)}"
    sign = "+" if mode == "increase" else "-"
    return f"volume={sign}{_fmt(abs(amount))}dB"


def _fade_filter(values: dict) -> str:
    direction = values.get("direction", "in")
    start = values.get("start_time", 0)
    duration = values.get("duration", 3)
    return f"afade=type={direction}:start_time={_fmt(start)}:duration={_fmt(duration)}"


def _trim_filter(values: dict) -> str:
    # start/end and start/duration are mutually exclusive in atrim -- the
    # mode choice makes the user pick which pair applies instead of
    # silently preferring end when both end and duration were filled.
    parts = []
    if values.get("start_time") not in (None, ""):
        parts.append(f"start={_fmt(values['start_time'])}")
    if values.get("mode", "start_end") == "start_duration":
        if values.get("duration") not in (None, ""):
            parts.append(f"duration={_fmt(values['duration'])}")
    elif values.get("end_time") not in (None, ""):
        parts.append(f"end={_fmt(values['end_time'])}")
    return f"atrim={':'.join(parts)},asetpts=PTS-STARTPTS"


def _silence_leading_filter(values: dict) -> str:
    return (f"silenceremove=start_periods=1:start_duration={_fmt(values.get('min_duration', 0.1))}"
            f":start_threshold={_fmt(values.get('threshold_db', -50))}dB")


def _silence_trailing_filter(values: dict) -> str:
    return (f"silenceremove=stop_periods=1:stop_duration={_fmt(values.get('min_duration', 0.1))}"
            f":stop_threshold={_fmt(values.get('threshold_db', -50))}dB")


def _silence_all_filter(values: dict) -> str:
    duration_seconds = _fmt(values.get("min_duration_ms", 500) / 1000)
    return (f"silenceremove=stop_periods=-1:stop_duration={duration_seconds}"
            f":stop_threshold={_fmt(values.get('threshold_db', -50))}dB")


def _silence_custom_filter(values: dict) -> str:
    return (f"silenceremove=start_periods={_fmt(values.get('start_periods', 1))}"
            f":start_duration={_fmt(values.get('start_duration', 0.1))}"
            f":start_threshold={_fmt(values.get('start_threshold_db', -50))}dB"
            f":stop_periods={_fmt(values.get('stop_periods', -1))}"
            f":stop_duration={_fmt(values.get('stop_duration', 0.1))}"
            f":stop_threshold={_fmt(values.get('stop_threshold_db', -50))}dB")


def _loudnorm_filter(values: dict) -> str:
    return (f"loudnorm=I={_fmt(values.get('integrated_lufs', -24))}"
            f":LRA={_fmt(values.get('loudness_range', 7))}"
            f":TP={_fmt(values.get('true_peak_db', -2))}")


def _simple_eq_filter(values: dict) -> str:
    bands = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
    stages = []
    for band in bands:
        gain = values.get(f"band_{band}", 0)
        if gain:
            stages.append(f"equalizer=f={band}:t=q:w=1:g={_fmt(gain)}")
    return ",".join(stages) if stages else "anull"


def _parametric_eq_filter(values: dict) -> str:
    stages = []
    for i in range(1, 4):
        gain = values.get(f"band{i}_gain", 0)
        if not gain:
            continue
        freq = values.get(f"band{i}_freq", 1000)
        q = values.get(f"band{i}_q", 1.0)
        stages.append(f"equalizer=f={_fmt(freq)}:t=q:w={_fmt(q)}:g={_fmt(gain)}")
    return ",".join(stages) if stages else "anull"


def _expander_filter(values: dict) -> str:
    threshold = values.get("threshold_db", -30)
    ratio = values.get("ratio", 2.0)
    probe = threshold - 10
    expanded = threshold + (probe - threshold) * ratio
    return f"compand=attacks=0.05:decays=0.2:points=-90/-90|{_fmt(probe)}/{_fmt(expanded)}|{_fmt(threshold)}/{_fmt(threshold)}|0/0"


def _pitch_only_filter(values: dict) -> str:
    factor = values.get("factor", 1.0)
    source_rate = values.get("_source_sample_rate", 44100)
    target_rate = int(round(source_rate * factor))
    inverse_tempo = 1.0 / factor if factor else 1.0
    return f"asetrate={target_rate},aresample={source_rate},atempo={_fmt(round(inverse_tempo, 6))}"


def _speed_only_filter(values: dict) -> str:
    factor = values.get("factor", 1.0)
    stages = []
    remaining = factor
    while remaining > 2.0:
        stages.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5:
        stages.append("atempo=0.5")
        remaining /= 0.5
    stages.append(f"atempo={_fmt(round(remaining, 6))}")
    return ",".join(stages)


def _reverb_simple_filter(values: dict) -> str:
    size = values.get("room_size", 0.5)
    decay = values.get("decay", 0.5)
    stages = []
    for i, base_delay in enumerate((500, 900, 1400), start=1):
        delay = int(base_delay * (0.5 + size))
        stages.append(f"aecho=0.8:0.88:{delay}:{_fmt(round(decay * (1.0 - i * 0.15), 3))}")
    return ",".join(stages)


EFFECTS: list = [
    EffectDefinition(
        id="normalize_peak", label=N_("Normalize Peak"), branch="edits", category=N_("Loudness"),
        manual_source="ffmpeg-filters/8-audio-filters/volumedetect.md + volume.md",
        needs_analysis_pass="max_volume",
        params=[EffectParam("target_db", N_("Target Peak (dBFS)"), "float", -1.0, value_range=(-24.0, 0.0))],
        build_filter=lambda values: f"volume={_fmt(values.get('target_db', -1.0) - values.get('_measured_db', 0.0))}dB",
    ),
    EffectDefinition(
        id="normalize_rms", label=N_("Normalize RMS"), branch="edits", category=N_("Loudness"),
        manual_source="ffmpeg-filters/8-audio-filters/volumedetect.md + volume.md",
        needs_analysis_pass="mean_volume",
        params=[EffectParam("target_db", N_("Target RMS (dBFS)"), "float", -20.0, value_range=(-40.0, 0.0))],
        build_filter=lambda values: f"volume={_fmt(values.get('target_db', -20.0) - values.get('_measured_db', 0.0))}dB",
    ),
    EffectDefinition(
        id="loudnorm", label=N_("EBU R128 Loudness (loudnorm)"), branch="edits", category=N_("Loudness"),
        manual_source="ffmpeg-filters/8-audio-filters/loudnorm.md",
        params=[
            EffectParam("integrated_lufs", N_("Integrated Loudness (LUFS)"), "float", -24.0, value_range=(-70.0, -5.0)),
            EffectParam("loudness_range", N_("Loudness Range (LRA)"), "float", 7.0, value_range=(1.0, 50.0)),
            EffectParam("true_peak_db", N_("Max True Peak (dBTP)"), "float", -2.0, value_range=(-9.0, 0.0)),
        ],
        build_filter=_loudnorm_filter,
    ),
    EffectDefinition(
        id="replaygain", label=N_("ReplayGain (analyze + apply)"), branch="edits", category=N_("Loudness"),
        manual_source="ffmpeg-filters/8-audio-filters/replaygain.md",
        needs_analysis_pass="track_gain",
        params=[],
        build_filter=lambda values: f"volume={_fmt(values.get('_measured_db', 0.0))}dB",
    ),
    EffectDefinition(
        id="volume", label=N_("Volume (Increase / Decrease / Multiply)"), branch="edits", category=N_("Volume"),
        manual_source="ffmpeg-filters/8-audio-filters/volume.md",
        params=[
            EffectParam("mode", N_("Mode"), "choice", "increase", choices=["increase", "decrease", "multiply"]),
            EffectParam("amount", N_("Amount (dB or factor)"), "float", 3.0, value_range=(0.0, 60.0)),
        ],
        build_filter=_volume_filter,
    ),
    EffectDefinition(
        id="silence_leading", label=N_("Remove Leading Silence"), branch="edits", category=N_("Silence"),
        manual_source="ffmpeg-filters/8-audio-filters/silenceremove.md",
        params=[
            EffectParam("threshold_db", N_("Silence Threshold (dB)"), "float", -50.0, value_range=(-90.0, 0.0)),
            EffectParam("min_duration", N_("Min Silence Duration (s)"), "float", 0.1, value_range=(0.0, 10.0)),
        ],
        build_filter=_silence_leading_filter,
    ),
    EffectDefinition(
        id="silence_trailing", label=N_("Remove Trailing Silence"), branch="edits", category=N_("Silence"),
        manual_source="ffmpeg-filters/8-audio-filters/silenceremove.md",
        params=[
            EffectParam("threshold_db", N_("Silence Threshold (dB)"), "float", -50.0, value_range=(-90.0, 0.0)),
            EffectParam("min_duration", N_("Min Silence Duration (s)"), "float", 0.1, value_range=(0.0, 10.0)),
        ],
        build_filter=_silence_trailing_filter,
    ),
    EffectDefinition(
        id="silence_all", label=N_("Remove All Silence Longer Than X ms"), branch="edits", category=N_("Silence"),
        manual_source="ffmpeg-filters/8-audio-filters/silenceremove.md",
        params=[
            EffectParam("threshold_db", N_("Silence Threshold (dB)"), "float", -50.0, value_range=(-90.0, 0.0)),
            EffectParam("min_duration_ms", N_("Min Silence Duration (ms)"), "int", 500, value_range=(0, 60000)),
        ],
        build_filter=_silence_all_filter,
    ),
    EffectDefinition(
        id="silence_custom", label=N_("Trim Silence Below Threshold (Advanced)"), branch="edits", category=N_("Silence"),
        manual_source="ffmpeg-filters/8-audio-filters/silenceremove.md",
        params=[
            EffectParam("start_periods", N_("Start Periods"), "int", 1, value_range=(0, 10)),
            EffectParam("start_duration", N_("Start Duration (s)"), "float", 0.1, value_range=(0.0, 10.0)),
            EffectParam("start_threshold_db", N_("Start Threshold (dB)"), "float", -50.0, value_range=(-90.0, 0.0)),
            EffectParam("stop_periods", N_("Stop Periods (-1 = all)"), "int", -1, value_range=(-10, 10)),
            EffectParam("stop_duration", N_("Stop Duration (s)"), "float", 0.1, value_range=(0.0, 10.0)),
            EffectParam("stop_threshold_db", N_("Stop Threshold (dB)"), "float", -50.0, value_range=(-90.0, 0.0)),
        ],
        build_filter=_silence_custom_filter,
    ),
    EffectDefinition(
        id="fade_in", label=N_("Fade In"), branch="edits", category=N_("Fade"),
        manual_source="ffmpeg-filters/8-audio-filters/afade.md",
        params=[EffectParam("duration", N_("Duration (s)"), "float", 3.0, value_range=(0.0, 60.0))],
        build_filter=lambda values: _fade_filter({**values, "direction": "in", "start_time": 0}),
    ),
    EffectDefinition(
        id="fade_out", label=N_("Fade Out"), branch="edits", category=N_("Fade"),
        manual_source="ffmpeg-filters/8-audio-filters/afade.md",
        params=[
            EffectParam("start_time", N_("Start Time (s)"), "float", 0.0, value_range=(0.0, 36000.0)),
            EffectParam("duration", N_("Duration (s)"), "float", 3.0, value_range=(0.0, 60.0)),
        ],
        build_filter=lambda values: _fade_filter({**values, "direction": "out"}),
    ),
    EffectDefinition(
        id="trim", label=N_("Trim (Start / End / Duration)"), branch="edits", category=N_("Trim"),
        manual_source="ffmpeg-filters/8-audio-filters/atrim.md",
        params=[
            EffectParam("mode", N_("Trim By"), "choice", "start_end", choices=["start_end", "start_duration"]),
            EffectParam("start_time", N_("Start Time (s)"), "float", None, value_range=(0.0, 36000.0)),
            EffectParam("end_time", N_("End Time (s)"), "float", None, value_range=(0.0, 36000.0)),
            EffectParam("duration", N_("Duration (s)"), "float", None, value_range=(0.0, 36000.0)),
        ],
        build_filter=_trim_filter,
    ),
    EffectDefinition(
        id="dynaudnorm", label=N_("Dynamic Normalize (even out loud/quiet parts)"), branch="edits", category=N_("Loudness"),
        manual_source="ffmpeg-filters/8-audio-filters/dynaudnorm.md",
        params=[
            EffectParam("peak_target", N_("Target Peak (0-1)"), "float", 0.95, value_range=(0.0, 1.0)),
            EffectParam("max_gain", N_("Max Gain Factor"), "float", 10.0, value_range=(1.0, 100.0)),
            EffectParam("frame_length_ms", N_("Frame Length (ms)"), "int", 500, value_range=(10, 8000)),
        ],
        build_filter=lambda values: (
            f"dynaudnorm=p={_fmt(values.get('peak_target', 0.95))}"
            f":m={_fmt(values.get('max_gain', 10.0))}"
            f":f={_fmt(values.get('frame_length_ms', 500))}"
        ),
    ),
    EffectDefinition(
        id="speechnorm", label=N_("Speech Normalizer (boost quiet speech)"), branch="edits", category=N_("Loudness"),
        manual_source="ffmpeg-filters/8-audio-filters/speechnorm.md",
        params=[
            EffectParam("expansion", N_("Max Expansion Factor"), "float", 2.0, value_range=(1.0, 50.0)),
            EffectParam("peak_target", N_("Target Peak (0-1)"), "float", 0.95, value_range=(0.0, 1.0)),
            EffectParam("raise_amount", N_("Expansion Raise Per Half-Cycle"), "float", 0.001, value_range=(0.0, 1.0)),
        ],
        build_filter=lambda values: (
            f"speechnorm=e={_fmt(values.get('expansion', 2.0))}"
            f":p={_fmt(values.get('peak_target', 0.95))}"
            f":r={_fmt(values.get('raise_amount', 0.001))}"
        ),
    ),
    EffectDefinition(
        id="afftdn", label=N_("Noise Reduction (FFT Denoiser)"), branch="edits", category=N_("Noise Reduction"),
        manual_source="ffmpeg-filters/8-audio-filters/afftdn.md",
        params=[
            EffectParam("noise_reduction_db", N_("Noise Reduction (dB)"), "float", 12.0, value_range=(0.01, 97.0)),
            EffectParam("noise_floor_db", N_("Noise Floor (dB)"), "float", -50.0, value_range=(-80.0, -20.0)),
            EffectParam("track_noise", N_("Track Noise Floor Automatically"), "bool", True),
        ],
        build_filter=lambda values: (
            f"afftdn=nr={_fmt(values.get('noise_reduction_db', 12))}"
            f":nf={_fmt(values.get('noise_floor_db', -50))}"
            f":tn={1 if values.get('track_noise', True) else 0}"
        ),
    ),
    EffectDefinition(
        id="reverse", label=N_("Reverse Audio"), branch="edits", category=N_("Reverse"),
        manual_source="ffmpeg-filters/8-audio-filters/areverse.md",
        params=[],
        build_filter=lambda values: "areverse",
    ),
    EffectDefinition(
        id="eq_simple", label=N_("Simple EQ (10-Band)"), branch="filters", category=N_("EQ"),
        manual_source="ffmpeg-filters/8-audio-filters/equalizer.md",
        params=[
            EffectParam(f"band_{band}", f"{band} Hz (dB)", "float", 0.0, value_range=(-12.0, 12.0))
            for band in (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
        ],
        build_filter=_simple_eq_filter,
    ),
    EffectDefinition(
        id="eq_parametric", label=N_("Parametric EQ (3-Band)"), branch="filters", category=N_("EQ"),
        manual_source="ffmpeg-filters/8-audio-filters/equalizer.md",
        params=[
            param
            for i in range(1, 4)
            for param in (
                EffectParam(f"band{i}_freq", N_("Band {band} Frequency (Hz)"), "float", 1000.0 * i, value_range=(20.0, 20000.0), band=i),
                EffectParam(f"band{i}_gain", N_("Band {band} Gain (dB)"), "float", 0.0, value_range=(-24.0, 24.0), band=i),
                EffectParam(f"band{i}_q", N_("Band {band} Q"), "float", 1.0, value_range=(0.1, 10.0), band=i),
            )
        ],
        build_filter=_parametric_eq_filter,
    ),
    EffectDefinition(
        id="highpass", label=N_("High-Pass"), branch="filters", category=N_("EQ"),
        manual_source="ffmpeg-filters/8-audio-filters/highpass.md",
        params=[
            EffectParam("frequency", N_("Cutoff Frequency (Hz)"), "float", 200.0, value_range=(1.0, 20000.0)),
            EffectParam("poles", N_("Poles"), "choice", 2, choices=[1, 2]),
        ],
        build_filter=lambda values: f"highpass=f={_fmt(values.get('frequency', 200))}:poles={_fmt(values.get('poles', 2))}",
    ),
    EffectDefinition(
        id="lowpass", label=N_("Low-Pass"), branch="filters", category=N_("EQ"),
        manual_source="ffmpeg-filters/8-audio-filters/lowpass.md",
        params=[
            EffectParam("frequency", N_("Cutoff Frequency (Hz)"), "float", 8000.0, value_range=(1.0, 20000.0)),
            EffectParam("poles", N_("Poles"), "choice", 2, choices=[1, 2]),
        ],
        build_filter=lambda values: f"lowpass=f={_fmt(values.get('frequency', 8000))}:poles={_fmt(values.get('poles', 2))}",
    ),
    EffectDefinition(
        id="bandpass", label=N_("Band-Pass"), branch="filters", category=N_("EQ"),
        manual_source="ffmpeg-filters/8-audio-filters/bandpass.md",
        params=[
            EffectParam("frequency", N_("Center Frequency (Hz)"), "float", 1000.0, value_range=(1.0, 20000.0)),
            EffectParam("width", N_("Width (Q)"), "float", 1.0, value_range=(0.1, 10.0)),
        ],
        build_filter=lambda values: f"bandpass=f={_fmt(values.get('frequency', 1000))}:width_type=q:w={_fmt(values.get('width', 1.0))}",
    ),
    EffectDefinition(
        id="notch", label=N_("Notch (Band-Reject)"), branch="filters", category=N_("EQ"),
        manual_source="ffmpeg-filters/8-audio-filters/bandreject.md",
        params=[
            EffectParam("frequency", N_("Center Frequency (Hz)"), "float", 1000.0, value_range=(1.0, 20000.0)),
            EffectParam("width", N_("Width (Q)"), "float", 1.0, value_range=(0.1, 10.0)),
        ],
        build_filter=lambda values: f"bandreject=f={_fmt(values.get('frequency', 1000))}:width_type=q:w={_fmt(values.get('width', 1.0))}",
    ),
    EffectDefinition(
        id="compressor", label=N_("Compressor"), branch="filters", category=N_("Dynamics"),
        manual_source="ffmpeg-filters/8-audio-filters/acompressor.md",
        params=[
            EffectParam("threshold_db", N_("Threshold (dB)"), "float", -20.0, value_range=(-60.0, 0.0)),
            EffectParam("ratio", N_("Ratio"), "float", 3.0, value_range=(1.0, 20.0)),
            EffectParam("attack_ms", N_("Attack (ms)"), "float", 20.0, value_range=(0.01, 2000.0)),
            EffectParam("release_ms", N_("Release (ms)"), "float", 250.0, value_range=(0.01, 9000.0)),
            EffectParam("makeup_db", N_("Makeup Gain (dB)"), "float", 0.0, value_range=(0.0, 24.0)),
        ],
        build_filter=lambda values: (
            f"acompressor=threshold={_fmt(values.get('threshold_db', -20))}dB"
            f":ratio={_fmt(values.get('ratio', 3))}:attack={_fmt(values.get('attack_ms', 20))}"
            f":release={_fmt(values.get('release_ms', 250))}:makeup={_fmt(values.get('makeup_db', 0))}dB"
        ),
    ),
    EffectDefinition(
        id="limiter", label=N_("Limiter"), branch="filters", category=N_("Dynamics"),
        manual_source="ffmpeg-filters/8-audio-filters/alimiter.md",
        params=[
            EffectParam("limit_db", N_("Limit (dB)"), "float", -1.0, value_range=(-30.0, 0.0)),
            EffectParam("attack_ms", N_("Attack (ms)"), "float", 5.0, value_range=(0.1, 80.0)),
            EffectParam("release_ms", N_("Release (ms)"), "float", 50.0, value_range=(1.0, 8000.0)),
        ],
        build_filter=lambda values: (
            f"alimiter=limit={_fmt(values.get('limit_db', -1))}dB"
            f":attack={_fmt(values.get('attack_ms', 5))}:release={_fmt(values.get('release_ms', 50))}"
        ),
    ),
    EffectDefinition(
        id="expander", label=N_("Expander"), branch="filters", category=N_("Dynamics"),
        manual_source="ffmpeg-filters/8-audio-filters/compand.md",
        params=[
            EffectParam("threshold_db", N_("Threshold (dB)"), "float", -30.0, value_range=(-60.0, 0.0)),
            EffectParam("ratio", N_("Ratio"), "float", 2.0, value_range=(1.0, 10.0)),
        ],
        build_filter=_expander_filter,
    ),
    EffectDefinition(
        id="noise_gate", label=N_("Noise Gate"), branch="filters", category=N_("Dynamics"),
        manual_source="ffmpeg-filters/8-audio-filters/agate.md",
        params=[
            EffectParam("threshold_db", N_("Threshold (dB)"), "float", -40.0, value_range=(-80.0, 0.0)),
            EffectParam("ratio", N_("Ratio"), "float", 2.0, value_range=(1.0, 20.0)),
            EffectParam("attack_ms", N_("Attack (ms)"), "float", 20.0, value_range=(0.01, 9000.0)),
            EffectParam("release_ms", N_("Release (ms)"), "float", 250.0, value_range=(0.01, 9000.0)),
            EffectParam("range_db", N_("Range (dB)"), "float", -30.0, value_range=(-90.0, 0.0)),
        ],
        build_filter=lambda values: (
            f"agate=threshold={_fmt(values.get('threshold_db', -40))}dB:ratio={_fmt(values.get('ratio', 2))}"
            f":attack={_fmt(values.get('attack_ms', 20))}:release={_fmt(values.get('release_ms', 250))}"
            f":range={_fmt(values.get('range_db', -30))}dB"
        ),
    ),
    EffectDefinition(
        id="speed_no_pitch", label=N_("Speed Without Pitch"), branch="filters", category=N_("Pitch"),
        manual_source="ffmpeg-filters/8-audio-filters/atempo.md",
        params=[EffectParam("factor", N_("Speed Factor"), "float", 1.0, value_range=(0.25, 4.0))],
        build_filter=_speed_only_filter,
    ),
    EffectDefinition(
        id="pitch_no_speed", label=N_("Pitch Without Speed"), branch="filters", category=N_("Pitch"),
        manual_source="ffmpeg-filters/8-audio-filters/rubberband.md (asetrate/atempo fallback used by default)",
        params=[EffectParam("factor", N_("Pitch Factor"), "float", 1.0, value_range=(0.5, 2.0))],
        build_filter=_pitch_only_filter,
    ),
    EffectDefinition(
        id="delay", label=N_("Delay"), branch="filters", category=N_("Time-Based"),
        manual_source="ffmpeg-filters/8-audio-filters/adelay.md",
        params=[EffectParam("delay_ms", N_("Delay (ms)"), "int", 200, value_range=(0, 10000))],
        build_filter=lambda values: f"adelay=delays={_fmt(values.get('delay_ms', 200))}:all=1",
    ),
    EffectDefinition(
        id="echo", label=N_("Echo"), branch="filters", category=N_("Time-Based"),
        manual_source="ffmpeg-filters/8-audio-filters/aecho.md",
        params=[
            EffectParam("in_gain", N_("Input Gain"), "float", 0.8, value_range=(0.0, 1.0)),
            EffectParam("out_gain", N_("Output Gain"), "float", 0.88, value_range=(0.0, 1.0)),
            EffectParam("delay_ms", N_("Delay (ms)"), "int", 900, value_range=(0, 90000)),
            EffectParam("decay", N_("Decay"), "float", 0.4, value_range=(0.0, 1.0)),
        ],
        build_filter=lambda values: (
            f"aecho={_fmt(values.get('in_gain', 0.8))}:{_fmt(values.get('out_gain', 0.88))}"
            f":{_fmt(values.get('delay_ms', 900))}:{_fmt(values.get('decay', 0.4))}"
        ),
    ),
    EffectDefinition(
        id="reverb_simple", label=N_("Reverb (Algorithmic)"), branch="filters", category=N_("Time-Based"),
        manual_source="ffmpeg-filters/8-audio-filters/aecho.md (chained approximation)",
        params=[
            EffectParam("room_size", N_("Room Size"), "float", 0.5, value_range=(0.0, 1.0)),
            EffectParam("decay", N_("Decay"), "float", 0.5, value_range=(0.0, 1.0)),
        ],
        build_filter=_reverb_simple_filter,
    ),
    EffectDefinition(
        id="chorus", label=N_("Chorus"), branch="filters", category=N_("Time-Based"),
        manual_source="ffmpeg-filters/8-audio-filters/chorus.md",
        params=[
            EffectParam("delay_ms", N_("Delay (ms)"), "float", 40.0, value_range=(20.0, 100.0)),
            EffectParam("decay", N_("Decay"), "float", 0.4, value_range=(0.0, 1.0)),
            EffectParam("speed", N_("Speed (Hz)"), "float", 0.8, value_range=(0.1, 5.0)),
            EffectParam("depth", N_("Depth (ms)"), "float", 2.0, value_range=(0.0, 10.0)),
        ],
        build_filter=lambda values: (
            f"chorus=0.7:0.9:{_fmt(values.get('delay_ms', 40))}:{_fmt(values.get('decay', 0.4))}"
            f":{_fmt(values.get('speed', 0.8))}:{_fmt(values.get('depth', 2.0))}"
        ),
    ),
    EffectDefinition(
        id="flanger", label=N_("Flanger"), branch="filters", category=N_("Time-Based"),
        manual_source="ffmpeg-filters/8-audio-filters/flanger.md",
        params=[
            EffectParam("delay_ms", N_("Delay (ms)"), "float", 0.0, value_range=(0.0, 30.0)),
            EffectParam("depth_ms", N_("Depth (ms)"), "float", 2.0, value_range=(0.0, 10.0)),
            EffectParam("speed", N_("Speed (Hz)"), "float", 0.5, value_range=(0.1, 10.0)),
        ],
        build_filter=lambda values: (
            f"flanger=delay={_fmt(values.get('delay_ms', 0))}:depth={_fmt(values.get('depth_ms', 2))}"
            f":speed={_fmt(values.get('speed', 0.5))}"
        ),
    ),
    EffectDefinition(
        id="phaser", label=N_("Phaser"), branch="filters", category=N_("Time-Based"),
        manual_source="ffmpeg-filters/8-audio-filters/aphaser.md",
        params=[
            EffectParam("delay_ms", N_("Delay (ms)"), "float", 3.0, value_range=(0.0, 5.0)),
            EffectParam("decay", N_("Decay"), "float", 0.4, value_range=(0.0, 0.99)),
            EffectParam("speed", N_("Speed (Hz)"), "float", 0.5, value_range=(0.1, 10.0)),
        ],
        build_filter=lambda values: (
            f"aphaser=in_gain=0.4:out_gain=0.74:delay={_fmt(values.get('delay_ms', 3))}"
            f":decay={_fmt(values.get('decay', 0.4))}:speed={_fmt(values.get('speed', 0.5))}"
        ),
    ),
    EffectDefinition(
        id="convolution_reverb", label=N_("Convolution Reverb"), branch="filters", category=N_("Time-Based"),
        manual_source="ffmpeg-filters/8-audio-filters/afir.md",
        needs_secondary_input=True,
        params=[
            EffectParam("impulse_response_path", N_("Impulse Response File"), "file", ""),
            EffectParam("dry", N_("Dry Gain"), "float", 1.0, value_range=(0.0, 10.0)),
            EffectParam("wet", N_("Wet Gain"), "float", 1.0, value_range=(0.0, 10.0)),
        ],
        build_filter=lambda values: f"afir=dry={_fmt(values.get('dry', 1.0))}:wet={_fmt(values.get('wet', 1.0))}",
    ),
    EffectDefinition(
        id="bass_adjust", label=N_("Bass (Low Shelf)"), branch="filters", category=N_("EQ"),
        manual_source="ffmpeg-filters/8-audio-filters/bass.md",
        params=[
            EffectParam("gain_db", N_("Gain (dB)"), "float", 3.0, value_range=(-20.0, 20.0)),
            EffectParam("frequency", N_("Shelf Frequency (Hz)"), "float", 100.0, value_range=(20.0, 600.0)),
        ],
        build_filter=lambda values: (
            f"bass=g={_fmt(values.get('gain_db', 3.0))}:f={_fmt(values.get('frequency', 100))}"
        ),
    ),
    EffectDefinition(
        id="treble_adjust", label=N_("Treble (High Shelf)"), branch="filters", category=N_("EQ"),
        manual_source="ffmpeg-filters/8-audio-filters/treble.md",
        params=[
            EffectParam("gain_db", N_("Gain (dB)"), "float", 3.0, value_range=(-20.0, 20.0)),
            EffectParam("frequency", N_("Shelf Frequency (Hz)"), "float", 3000.0, value_range=(1000.0, 15000.0)),
        ],
        build_filter=lambda values: (
            f"treble=g={_fmt(values.get('gain_db', 3.0))}:f={_fmt(values.get('frequency', 3000))}"
        ),
    ),
    EffectDefinition(
        id="deesser", label=N_("De-Esser"), branch="filters", category=N_("Dynamics"),
        manual_source="ffmpeg-filters/8-audio-filters/deesser.md",
        params=[
            EffectParam("intensity", N_("Trigger Intensity (0-1)"), "float", 0.0, value_range=(0.0, 1.0)),
            EffectParam("max_deessing", N_("Max Treble Ducking (0-1)"), "float", 0.5, value_range=(0.0, 1.0)),
            EffectParam("frequency_keep", N_("Original Content Kept (0-1)"), "float", 0.5, value_range=(0.0, 1.0)),
        ],
        build_filter=lambda values: (
            f"deesser=i={_fmt(values.get('intensity', 0.0))}"
            f":m={_fmt(values.get('max_deessing', 0.5))}"
            f":f={_fmt(values.get('frequency_keep', 0.5))}"
        ),
    ),
    EffectDefinition(
        id="crystalizer", label=N_("Crystalizer (Transient Sharpening)"), branch="filters", category=N_("Enhancement"),
        manual_source="ffmpeg-filters/8-audio-filters/crystalizer.md",
        params=[
            EffectParam("intensity", N_("Intensity (-10 to 10)"), "float", 2.0, value_range=(-10.0, 10.0)),
        ],
        build_filter=lambda values: f"crystalizer=i={_fmt(values.get('intensity', 2.0))}",
    ),
    EffectDefinition(
        id="tremolo", label=N_("Tremolo (Amplitude Modulation)"), branch="filters", category=N_("Time-Based"),
        manual_source="ffmpeg-filters/8-audio-filters/tremolo.md",
        params=[
            EffectParam("frequency", N_("Modulation Frequency (Hz)"), "float", 5.0, value_range=(0.1, 20000.0)),
            EffectParam("depth", N_("Depth (0-1)"), "float", 0.5, value_range=(0.0, 1.0)),
        ],
        build_filter=lambda values: (
            f"tremolo=f={_fmt(values.get('frequency', 5.0))}:d={_fmt(values.get('depth', 0.5))}"
        ),
    ),
    EffectDefinition(
        id="vibrato", label=N_("Vibrato (Pitch Modulation)"), branch="filters", category=N_("Time-Based"),
        manual_source="ffmpeg-filters/8-audio-filters/vibrato.md",
        params=[
            EffectParam("frequency", N_("Modulation Frequency (Hz)"), "float", 5.0, value_range=(0.1, 20000.0)),
            EffectParam("depth", N_("Depth (0-1)"), "float", 0.5, value_range=(0.0, 1.0)),
        ],
        build_filter=lambda values: (
            f"vibrato=f={_fmt(values.get('frequency', 5.0))}:d={_fmt(values.get('depth', 0.5))}"
        ),
    ),
]

EFFECTS_BY_ID: dict = {effect.id: effect for effect in EFFECTS}


def get_effect(effect_id: str) -> EffectDefinition:
    return EFFECTS_BY_ID[effect_id]


def effects_for_branch(branch: str) -> list:
    return [effect for effect in EFFECTS if effect.branch == branch]


def categories_for_branch(branch: str) -> list:
    seen = []
    for effect in effects_for_branch(branch):
        if effect.category not in seen:
            seen.append(effect.category)
    return seen

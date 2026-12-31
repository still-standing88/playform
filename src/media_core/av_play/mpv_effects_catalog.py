from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Type

from .mpv_audio_filter import (
    MPVAudioFilter,
    MPVEchoFilter,
    MPVReverbFilter,
    MPVConvolutionReverbFilter,
    MPVLowPassFilter,
    MPVHighPassFilter,
    MPVBandPassFilter,
    MPVBandRejectFilter,
    MPVBassFilter,
    MPVTrebleFilter,
    MPVTiltShelfFilter,
    MPVCompressorFilter,
    MPVLimiterFilter,
    MPVGateFilter,
    MPVDynamicNormalizerFilter,
    MPVSpeechNormalizerFilter,
    MPVCompandFilter,
    MPVDeesserFilter,
    MPVFlangerFilter,
    MPVChorusFilter,
    MPVTremoloFilter,
    MPVVibratoFilter,
    MPVPulsatorFilter,
    MPVPhaserFilter,
    MPVPitchShiftFilter,
    MPVTempoScaleFilter,
    MPVExtraStereoFilter,
    MPVStereoWidenFilter,
    MPVStereoToolsFilter,
    MPVHaasFilter,
    MPVBS2BFilter,
    MPVCrossfeedFilter,
    MPVEarwaxFilter,
    MPVDenoiseFFTFilter,
    MPVDenoiseNLMFilter,
    MPVCrystalizerFilter,
    MPVExciterFilter,
    MPVEqualizerFilter,
)

from utilities.i18n import N_

_MANUAL_DIR = "archive/docs/ffmpeg-manuals/ffmpeg-filters/8-audio-filters"


@dataclass(frozen=True)
class MPVEffectParam:
    key: str
    label: str
    kind: str  # "int" | "float" | "choice" | "bool" | "file"
    default: object
    value_range: Optional[tuple] = None
    choices: Optional[list] = None
    suffix: str = ""
    band: Optional[int] = None


@dataclass(frozen=True)
class MPVEffectDefinition:
    id: str
    label: str
    category: str
    manual_source: str
    filter_class: Type[MPVAudioFilter]
    params: list = field(default_factory=list)


def _p(key, label, kind, default, value_range=None, choices=None, suffix="") -> MPVEffectParam:
    return MPVEffectParam(key, label, kind, default, value_range, choices, suffix)


_BOOL_STR = ["true", "false"]

MPV_EFFECTS: list[MPVEffectDefinition] = [
    MPVEffectDefinition(
        id="echo", label=N_("Echo"), category=N_("Time-Based"), manual_source=f"{_MANUAL_DIR}/aecho.md",
        filter_class=MPVEchoFilter, params=[
            _p("in_gain", N_("Input Gain"), "float", 0.6, (0.0, 1.0)),
            _p("out_gain", N_("Output Gain"), "float", 0.3, (0.0, 1.0)),
            _p("delays", N_("Delays (ms, pipe-separated)"), "text", "1000"),
            _p("decays", N_("Decays (pipe-separated)"), "text", "0.5"),
        ],
    ),
    MPVEffectDefinition(
        id="reverb", label=N_("Reverb (Simple)"), category=N_("Reverb"), manual_source=f"{_MANUAL_DIR}/aecho.md",
        filter_class=MPVReverbFilter, params=[
            _p("in_gain", N_("Input Gain"), "float", 0.8, (0.0, 1.0)),
            _p("out_gain", N_("Output Gain"), "float", 0.6, (0.0, 1.0)),
            _p("decay", N_("Decay"), "float", 0.4, (0.0, 0.95)),
            _p("room_size", N_("Room Size"), "float", 1.0, (0.2, 5.0)),
        ],
    ),
    MPVEffectDefinition(
        id="convolution_reverb", label=N_("Convolution Reverb"), category=N_("Reverb"),
        manual_source=f"{_MANUAL_DIR}/afir.md", filter_class=MPVConvolutionReverbFilter, params=[
            _p("impulse_response_path", N_("Impulse Response File"), "file", ""),
            _p("dry", N_("Dry Level"), "float", 1.0, (0.0, 1.0)),
            _p("wet", N_("Wet Level"), "float", 1.0, (0.0, 1.0)),
        ],
    ),
    MPVEffectDefinition(
        id="lowpass", label=N_("Low Pass"), category=N_("Tone"), manual_source=f"{_MANUAL_DIR}/lowpass.md",
        filter_class=MPVLowPassFilter, params=[
            _p("frequency", N_("Frequency"), "float", 500.0, (20.0, 20000.0), suffix=" Hz"),
            _p("poles", N_("Poles"), "int", 2, (1, 2)),
            _p("width", N_("Width"), "float", 0.707, (0.1, 10.0)),
            _p("mix", N_("Mix"), "float", 1.0, (0.0, 1.0)),
        ],
    ),
    MPVEffectDefinition(
        id="highpass", label=N_("High Pass"), category=N_("Tone"), manual_source=f"{_MANUAL_DIR}/highpass.md",
        filter_class=MPVHighPassFilter, params=[
            _p("frequency", N_("Frequency"), "float", 3000.0, (20.0, 20000.0), suffix=" Hz"),
            _p("poles", N_("Poles"), "int", 2, (1, 2)),
            _p("width", N_("Width"), "float", 0.707, (0.1, 10.0)),
            _p("mix", N_("Mix"), "float", 1.0, (0.0, 1.0)),
        ],
    ),
    MPVEffectDefinition(
        id="bandpass", label=N_("Band Pass"), category=N_("Tone"), manual_source=f"{_MANUAL_DIR}/bandpass.md",
        filter_class=MPVBandPassFilter, params=[
            _p("frequency", N_("Frequency"), "float", 3000.0, (20.0, 20000.0), suffix=" Hz"),
            _p("width", N_("Width"), "float", 100.0, (0.1, 10000.0)),
            _p("csg", N_("Constant Skirt Gain"), "int", 0, (0, 1)),
            _p("mix", N_("Mix"), "float", 1.0, (0.0, 1.0)),
            _p("width_type", N_("Width Type"), "choice", "h", choices=["h", "q", "o", "s", "k"]),
        ],
    ),
    MPVEffectDefinition(
        id="bandreject", label=N_("Band Reject"), category=N_("Tone"), manual_source=f"{_MANUAL_DIR}/bandreject.md",
        filter_class=MPVBandRejectFilter, params=[
            _p("frequency", N_("Frequency"), "float", 3000.0, (20.0, 20000.0), suffix=" Hz"),
            _p("width_type", N_("Width Type"), "choice", "h", choices=["h", "q", "o", "s", "k"]),
            _p("width", N_("Width"), "float", 100.0, (0.1, 10000.0)),
            _p("mix", N_("Mix"), "float", 1.0, (0.0, 1.0)),
        ],
    ),
    MPVEffectDefinition(
        id="bass", label=N_("Bass (Shelf)"), category=N_("Tone"), manual_source=f"{_MANUAL_DIR}/bass.md",
        filter_class=MPVBassFilter, params=[
            _p("gain", N_("Gain"), "float", 0.0, (-20.0, 20.0), suffix=" dB"),
            _p("frequency", N_("Frequency"), "float", 100.0, (20.0, 20000.0), suffix=" Hz"),
            _p("width_type", N_("Width Type"), "choice", "q", choices=["h", "q", "o", "s", "k"]),
            _p("width", N_("Width"), "float", 0.5, (0.1, 10000.0)),
            _p("poles", N_("Poles"), "int", 2, (1, 2)),
            _p("mix", N_("Mix"), "float", 1.0, (0.0, 1.0)),
        ],
    ),
    MPVEffectDefinition(
        id="treble", label=N_("Treble (Shelf)"), category=N_("Tone"), manual_source=f"{_MANUAL_DIR}/treble.md",
        filter_class=MPVTrebleFilter, params=[
            _p("gain", N_("Gain"), "float", 0.0, (-20.0, 20.0), suffix=" dB"),
            _p("frequency", N_("Frequency"), "float", 3000.0, (20.0, 20000.0), suffix=" Hz"),
            _p("width_type", N_("Width Type"), "choice", "q", choices=["h", "q", "o", "s", "k"]),
            _p("width", N_("Width"), "float", 0.5, (0.1, 10000.0)),
            _p("poles", N_("Poles"), "int", 2, (1, 2)),
            _p("mix", N_("Mix"), "float", 1.0, (0.0, 1.0)),
        ],
    ),
    MPVEffectDefinition(
        id="tiltshelf", label=N_("Tilt Shelf"), category=N_("Tone"), manual_source=f"{_MANUAL_DIR}/tiltshelf.md",
        filter_class=MPVTiltShelfFilter, params=[
            _p("gain", N_("Gain"), "float", 0.0, (-20.0, 20.0), suffix=" dB"),
            _p("frequency", N_("Frequency"), "float", 3000.0, (20.0, 20000.0), suffix=" Hz"),
            _p("width_type", N_("Width Type"), "choice", "q", choices=["h", "q", "o", "s", "k"]),
            _p("width", N_("Width"), "float", 0.5, (0.1, 10000.0)),
            _p("poles", N_("Poles"), "int", 2, (1, 2)),
            _p("mix", N_("Mix"), "float", 1.0, (0.0, 1.0)),
        ],
    ),
    MPVEffectDefinition(
        id="compressor", label=N_("Compressor"), category=N_("Dynamics"), manual_source=f"{_MANUAL_DIR}/acompressor.md",
        filter_class=MPVCompressorFilter, params=[
            _p("level_in", N_("Input Level"), "float", 1.0, (0.015625, 64.0)),
            _p("threshold", N_("Threshold"), "float", 0.125, (0.00097563, 1.0)),
            _p("ratio", N_("Ratio"), "float", 2.0, (1.0, 20.0)),
            _p("attack", N_("Attack (ms)"), "float", 20.0, (0.01, 2000.0)),
            _p("release", N_("Release (ms)"), "float", 250.0, (0.01, 9000.0)),
            _p("makeup", N_("Makeup Gain"), "float", 1.0, (1.0, 64.0)),
            _p("knee", N_("Knee"), "float", 2.82843, (1.0, 8.0)),
            _p("detection", N_("Detection"), "choice", "rms", choices=["peak", "rms"]),
            _p("mix", N_("Mix"), "float", 1.0, (0.0, 1.0)),
        ],
    ),
    MPVEffectDefinition(
        id="limiter", label=N_("Limiter"), category=N_("Dynamics"), manual_source=f"{_MANUAL_DIR}/alimiter.md",
        filter_class=MPVLimiterFilter, params=[
            _p("level_in", N_("Input Level"), "float", 1.0, (0.0, 64.0)),
            _p("level_out", N_("Output Level"), "float", 1.0, (0.0, 64.0)),
            _p("limit", N_("Limit"), "float", 1.0, (0.0, 1.0)),
            _p("attack", N_("Attack (ms)"), "float", 5.0, (0.1, 1000.0)),
            _p("release", N_("Release (ms)"), "float", 50.0, (1.0, 9000.0)),
            _p("asc", N_("Auto Release"), "choice", "false", choices=_BOOL_STR),
            _p("asc_level", N_("Auto Release Level"), "float", 0.5, (0.0, 1.0)),
            _p("level", N_("Auto Leveling"), "choice", "true", choices=_BOOL_STR),
        ],
    ),
    MPVEffectDefinition(
        id="gate", label=N_("Gate"), category=N_("Dynamics"), manual_source=f"{_MANUAL_DIR}/agate.md",
        filter_class=MPVGateFilter, params=[
            _p("level_in", N_("Input Level"), "float", 1.0, (0.015625, 64.0)),
            _p("mode", N_("Mode"), "choice", "downward", choices=["downward", "upward"]),
            _p("range", N_("Range"), "float", 0.06125, (0.0, 1.0)),
            _p("threshold", N_("Threshold"), "float", 0.125, (0.0, 1.0)),
            _p("ratio", N_("Ratio"), "float", 2.0, (1.0, 9000.0)),
            _p("attack", N_("Attack (ms)"), "float", 20.0, (0.01, 9000.0)),
            _p("release", N_("Release (ms)"), "float", 250.0, (0.01, 9000.0)),
            _p("makeup", N_("Makeup Gain"), "float", 1.0, (1.0, 64.0)),
            _p("knee", N_("Knee"), "float", 2.828427125, (1.0, 8.0)),
            _p("detection", N_("Detection"), "choice", "rms", choices=["peak", "rms"]),
            _p("link", N_("Channel linking"), "choice", "average", choices=["average", "maximum"]),
        ],
    ),
    MPVEffectDefinition(
        id="dynaudnorm", label=N_("Dynamic Normalizer"), category=N_("Dynamics"), manual_source=f"{_MANUAL_DIR}/dynaudnorm.md",
        filter_class=MPVDynamicNormalizerFilter, params=[
            _p("framelen", N_("Frame Length (ms)"), "int", 500, (10, 8000)),
            _p("gausssize", N_("Gaussian Window"), "int", 31, (3, 301)),
            _p("peak", N_("Target Peak"), "float", 0.95, (0.0, 1.0)),
            _p("maxgain", N_("Max Gain"), "float", 10.0, (1.0, 100.0)),
            _p("targetrms", N_("Target RMS"), "float", 0.0, (0.0, 1.0)),
            _p("compress", N_("Compress Factor"), "float", 0.0, (0.0, 30.0)),
        ],
    ),
    MPVEffectDefinition(
        id="speechnorm", label=N_("Speech Normalizer"), category=N_("Dynamics"), manual_source=f"{_MANUAL_DIR}/speechnorm.md",
        filter_class=MPVSpeechNormalizerFilter, params=[
            _p("peak", N_("Target Peak"), "float", 0.95, (0.0, 1.0)),
            _p("expansion", N_("Expansion"), "float", 2.0, (1.0, 50.0)),
            _p("compression", N_("Compression"), "float", 2.0, (1.0, 50.0)),
            _p("threshold", N_("Threshold"), "float", 0.0, (0.0, 1.0)),
            _p("raise", N_("Raise Rate"), "float", 0.001, (0.0, 1.0)),
            _p("fall", N_("Fall Rate"), "float", 0.001, (0.0, 1.0)),
        ],
    ),
    MPVEffectDefinition(
        id="compand", label=N_("Compand"), category=N_("Dynamics"), manual_source=f"{_MANUAL_DIR}/compand.md",
        filter_class=MPVCompandFilter, params=[
            _p("attacks", N_("Attack (s)"), "float", 0.3, (0.0, 2.0)),
            _p("decays", N_("Decay (s)"), "float", 0.8, (0.0, 2.0)),
            _p("points", N_("Transfer Points"), "text", "-70/-70|-60/-20|-20/-20|0/-6"),
            _p("soft-knee", N_("Soft Knee"), "float", 0.01, (0.0, 10.0)),
            _p("gain", N_("Gain"), "float", 0.0, (-20.0, 20.0), suffix=" dB"),
        ],
    ),
    MPVEffectDefinition(
        id="deesser", label=N_("De-esser"), category=N_("Dynamics"), manual_source=f"{_MANUAL_DIR}/deesser.md",
        filter_class=MPVDeesserFilter, params=[
            _p("i", N_("Intensity"), "float", 0.0, (0.0, 1.0)),
            _p("m", N_("Ducking Amount"), "float", 0.5, (0.0, 1.0)),
            _p("f", N_("Frequency Keep"), "float", 0.5, (0.0, 1.0)),
            _p("s", N_("Output Mode"), "choice", "o", choices=["i", "o", "e"]),
        ],
    ),
    MPVEffectDefinition(
        id="flanger", label=N_("Flanger"), category=N_("Modulation"), manual_source=f"{_MANUAL_DIR}/flanger.md",
        filter_class=MPVFlangerFilter, params=[
            _p("delay", N_("Delay (ms)"), "float", 0.0, (0.0, 30.0)),
            _p("depth", N_("Depth"), "float", 2.0, (0.0, 10.0)),
            _p("regen", N_("Regeneration"), "float", 0.0, (-95.0, 95.0)),
            _p("width", N_("Width"), "float", 71.0, (0.0, 100.0)),
            _p("speed", N_("Speed (Hz)"), "float", 0.5, (0.1, 10.0)),
            _p("shape", N_("Shape"), "choice", "sinusoidal", choices=["sinusoidal", "triangular"]),
            _p("phase", N_("Phase"), "float", 25.0, (0.0, 100.0)),
            _p("interp", N_("Interpolation"), "choice", "linear", choices=["linear", "quadratic"]),
        ],
    ),
    MPVEffectDefinition(
        id="chorus", label=N_("Chorus"), category=N_("Modulation"), manual_source=f"{_MANUAL_DIR}/chorus.md",
        filter_class=MPVChorusFilter, params=[
            _p("in_gain", N_("Input Gain"), "float", 0.4, (0.0, 1.0)),
            _p("out_gain", N_("Output Gain"), "float", 0.4, (0.0, 1.0)),
            _p("delays", N_("Delays (ms, pipe-separated)"), "text", "55"),
            _p("decays", N_("Decays (pipe-separated)"), "text", "0.4"),
            _p("speeds", N_("Speeds (Hz, pipe-separated)"), "text", "0.25"),
            _p("depths", N_("Depths (ms, pipe-separated)"), "text", "2"),
        ],
    ),
    MPVEffectDefinition(
        id="tremolo", label=N_("Tremolo"), category=N_("Modulation"), manual_source=f"{_MANUAL_DIR}/tremolo.md",
        filter_class=MPVTremoloFilter, params=[
            _p("f", N_("Frequency"), "float", 5.0, (0.1, 20000.0), suffix=" Hz"),
            _p("d", N_("Depth"), "float", 0.5, (0.0, 1.0)),
        ],
    ),
    MPVEffectDefinition(
        id="vibrato", label=N_("Vibrato"), category=N_("Modulation"), manual_source=f"{_MANUAL_DIR}/vibrato.md",
        filter_class=MPVVibratoFilter, params=[
            _p("f", N_("Frequency"), "float", 5.0, (0.1, 20000.0), suffix=" Hz"),
            _p("d", N_("Depth"), "float", 0.5, (0.0, 1.0)),
        ],
    ),
    MPVEffectDefinition(
        id="pulsator", label=N_("Pulsator"), category=N_("Modulation"), manual_source=f"{_MANUAL_DIR}/apulsator.md",
        filter_class=MPVPulsatorFilter, params=[
            _p("level_in", N_("Input Level"), "float", 1.0, (0.015625, 64.0)),
            _p("level_out", N_("Output Level"), "float", 1.0, (0.015625, 64.0)),
            _p("mode", N_("Waveform"), "choice", "sine", choices=["sine", "triangle", "square", "sawup", "sawdown"]),
            _p("amount", N_("Amount"), "float", 1.0, (0.0, 1.0)),
            _p("offset_l", N_("Left Offset"), "float", 0.0, (0.0, 1.0)),
            _p("offset_r", N_("Right Offset"), "float", 0.5, (0.0, 1.0)),
            _p("width", N_("Pulse Width"), "float", 1.0, (0.0, 2.0)),
            _p("hz", N_("Rate"), "float", 2.0, (0.01, 100.0), suffix=" Hz"),
        ],
    ),
    MPVEffectDefinition(
        id="phaser", label=N_("Phaser"), category=N_("Modulation"), manual_source=f"{_MANUAL_DIR}/aphaser.md",
        filter_class=MPVPhaserFilter, params=[
            _p("in_gain", N_("Input Gain"), "float", 0.4, (0.0, 1.0)),
            _p("out_gain", N_("Output Gain"), "float", 0.74, (0.0, 4.0)),
            _p("delay", N_("Delay (ms)"), "float", 3.0, (0.0, 5.0)),
            _p("decay", N_("Decay"), "float", 0.4, (0.0, 0.99)),
            _p("speed", N_("Speed (Hz)"), "float", 0.5, (0.1, 10.0)),
            _p("type", N_("Modulation Type"), "choice", "triangular", choices=["triangular", "sinusoidal"]),
        ],
    ),
    MPVEffectDefinition(
        id="pitch_shift", label=N_("Pitch Shift"), category=N_("Pitch"), manual_source=f"{_MANUAL_DIR}/rubberband.md",
        filter_class=MPVPitchShiftFilter, params=[
            _p("pitch-scale", N_("Pitch Scale"), "float", 1.0, (0.1, 100.0)),
            _p("engine", N_("Engine"), "choice", "finer", choices=["faster", "finer"]),
        ],
    ),
    MPVEffectDefinition(
        id="tempo_scale", label=N_("Tempo Scale"), category=N_("Time-Based"), manual_source="mpv manual (scaletempo, native)",
        filter_class=MPVTempoScaleFilter, params=[
            _p("scale", N_("Scale"), "int", 1, (1, 25)),
            _p("speed", N_("Speed Mode"), "choice", "none", choices=["pitch", "none"]),
        ],
    ),
    MPVEffectDefinition(
        id="extrastereo", label=N_("Extra Stereo"), category=N_("Spatial"), manual_source=f"{_MANUAL_DIR}/extrastereo.md",
        filter_class=MPVExtraStereoFilter, params=[
            _p("m", N_("Difference Coefficient"), "float", 2.5, (-10.0, 10.0)),
            _p("c", N_("Clipping"), "choice", "true", choices=_BOOL_STR),
        ],
    ),
    MPVEffectDefinition(
        id="stereowiden", label=N_("Stereo Widen"), category=N_("Spatial"), manual_source=f"{_MANUAL_DIR}/stereowiden.md",
        filter_class=MPVStereoWidenFilter, params=[
            _p("delay", N_("Delay (ms)"), "float", 20.0, (0.0, 100.0)),
            _p("feedback", N_("Feedback"), "float", 0.3, (0.0, 0.9)),
            _p("crossfeed", N_("Crossfeed"), "float", 0.3, (0.0, 0.8)),
            _p("drymix", N_("Dry Mix"), "float", 0.8, (0.0, 1.0)),
        ],
    ),
    MPVEffectDefinition(
        id="stereotools", label=N_("Stereo Tools"), category=N_("Spatial"), manual_source=f"{_MANUAL_DIR}/stereotools.md",
        filter_class=MPVStereoToolsFilter, params=[
            _p("level_in", N_("Input Level"), "float", 1.0, (0.015625, 64.0)),
            _p("level_out", N_("Output Level"), "float", 1.0, (0.015625, 64.0)),
            _p("balance_in", N_("Input Balance"), "float", 0.0, (-1.0, 1.0)),
            _p("balance_out", N_("Output Balance"), "float", 0.0, (-1.0, 1.0)),
            _p("mode", N_("Mode"), "choice", "lr>lr", choices=[
                "lr>lr", "lr>ms", "ms>lr", "lr>ll", "lr>rr", "lr>l+r", "lr>rl",
                "ms>ll", "ms>rr", "ms>rl", "lr>l-r",
            ]),
            _p("base", N_("Stereo Base"), "float", 0.0, (-1.0, 1.0)),
            _p("phase", N_("Phase (deg)"), "float", 0.0, (0.0, 360.0)),
        ],
    ),
    MPVEffectDefinition(
        id="haas", label=N_("Haas"), category=N_("Spatial"), manual_source=f"{_MANUAL_DIR}/haas.md",
        filter_class=MPVHaasFilter, params=[
            _p("level_in", N_("Input Level"), "float", 1.0, (0.0, 2.0)),
            _p("level_out", N_("Output Level"), "float", 1.0, (0.0, 2.0)),
            _p("side_gain", N_("Side Gain"), "float", 1.0, (0.0, 2.0)),
            _p("middle_source", N_("Middle Source"), "choice", "mid", choices=["left", "right", "mid", "side"]),
            _p("left_delay", N_("Left Delay (ms)"), "float", 2.05, (0.0, 40.0)),
            _p("right_delay", N_("Right Delay (ms)"), "float", 2.12, (0.0, 40.0)),
        ],
    ),
    MPVEffectDefinition(
        id="bs2b", label=N_("Binaural (bs2b)"), category=N_("Spatial"), manual_source=f"{_MANUAL_DIR}/bs2b.md",
        filter_class=MPVBS2BFilter, params=[
            _p("profile", N_("Profile"), "choice", "default", choices=["default", "cmoy", "jmeier"]),
            _p("fcut", N_("Cut Frequency (Hz)"), "int", 700, (300, 2000)),
            _p("feed", N_("Feed Level"), "int", 50, (10, 150)),
        ],
    ),
    MPVEffectDefinition(
        id="crossfeed", label=N_("Crossfeed"), category=N_("Spatial"), manual_source=f"{_MANUAL_DIR}/crossfeed.md",
        filter_class=MPVCrossfeedFilter, params=[
            _p("strength", N_("Strength"), "float", 0.2, (0.0, 1.0)),
            _p("range", N_("Soundstage Width"), "float", 0.5, (0.0, 1.0)),
            _p("slope", N_("Slope"), "float", 0.5, (0.01, 1.0)),
            _p("level_in", N_("Input Level"), "float", 0.9, (0.0, 2.0)),
            _p("level_out", N_("Output Level"), "float", 1.0, (0.0, 2.0)),
        ],
    ),
    MPVEffectDefinition(
        id="earwax", label=N_("Earwax"), category=N_("Spatial"), manual_source=f"{_MANUAL_DIR}/earwax.md",
        filter_class=MPVEarwaxFilter, params=[],
    ),
    MPVEffectDefinition(
        id="denoise_fft", label=N_("Noise Reduction (FFT)"), category=N_("Noise Reduction"),
        manual_source=f"{_MANUAL_DIR}/afftdn.md", filter_class=MPVDenoiseFFTFilter, params=[
            _p("nr", N_("Noise Reduction"), "float", 12.0, (0.01, 97.0), suffix=" dB"),
            _p("nf", N_("Noise Floor"), "float", -50.0, (-80.0, -20.0), suffix=" dB"),
            _p("nt", N_("Noise Type"), "choice", "white", choices=["white", "vinyl", "shellac", "custom"]),
            _p("tn", N_("Track Noise Floor"), "choice", "false", choices=_BOOL_STR),
        ],
    ),
    MPVEffectDefinition(
        id="denoise_nlm", label=N_("Noise Reduction (NLM)"), category=N_("Noise Reduction"),
        manual_source=f"{_MANUAL_DIR}/anlmdn.md", filter_class=MPVDenoiseNLMFilter, params=[
            _p("s", N_("Strength"), "float", 0.00001, (0.00001, 10000.0)),
            _p("p", N_("Patch Radius (ms)"), "float", 2.0, (1.0, 100.0)),
            _p("r", N_("Research Radius (ms)"), "float", 6.0, (2.0, 300.0)),
            _p("m", N_("Smooth Factor"), "float", 11.0, (1.0, 1000.0)),
        ],
    ),
    MPVEffectDefinition(
        id="crystalizer", label=N_("Crystalizer"), category=N_("Character"), manual_source=f"{_MANUAL_DIR}/crystalizer.md",
        filter_class=MPVCrystalizerFilter, params=[
            _p("i", N_("Intensity"), "float", 2.0, (-10.0, 10.0)),
            _p("c", N_("Clipping"), "choice", "true", choices=_BOOL_STR),
        ],
    ),
    MPVEffectDefinition(
        id="exciter", label=N_("Exciter"), category=N_("Character"), manual_source=f"{_MANUAL_DIR}/aexciter.md",
        filter_class=MPVExciterFilter, params=[
            _p("level_in", N_("Input Level"), "float", 1.0, (0.0, 64.0)),
            _p("level_out", N_("Output Level"), "float", 1.0, (0.0, 64.0)),
            _p("amount", N_("Amount"), "float", 1.0, (0.0, 64.0)),
            _p("drive", N_("Drive"), "float", 8.5, (0.1, 10.0)),
            _p("blend", N_("Blend (Octave)"), "float", 0.0, (-10.0, 10.0)),
            _p("freq", N_("Lower Frequency Limit"), "float", 7500.0, (2000.0, 12000.0), suffix=" Hz"),
            _p("ceil", N_("Upper Frequency Limit"), "float", 9999.0, (9999.0, 20000.0), suffix=" Hz"),
        ],
    ),
    MPVEffectDefinition(
        id="equalizer", label=N_("Equalizer"), category=N_("EQ"), manual_source=f"{_MANUAL_DIR}/equalizer.md",
        filter_class=MPVEqualizerFilter, params=[
            _p("preamp", N_("Preamp"), "float", 0.0, (-20.0, 20.0), suffix=" dB"),
        ] + [
            MPVEffectParam(f"band_{i}", N_("Band {band}"), "float", 0.0, (-20.0, 20.0), suffix=" dB", band=i)
            for i in range(len(MPVEqualizerFilter.BAND_FREQUENCIES))
        ],
    ),
]

MPV_EFFECTS_BY_ID: dict[str, MPVEffectDefinition] = {effect.id: effect for effect in MPV_EFFECTS}


def get_mpv_effect(effect_id: str) -> Optional[MPVEffectDefinition]:
    return MPV_EFFECTS_BY_ID.get(effect_id)


def categories() -> list[str]:
    seen: list[str] = []
    for effect in MPV_EFFECTS:
        if effect.category not in seen:
            seen.append(effect.category)
    return seen


def effects_for_category(category: str) -> list[MPVEffectDefinition]:
    return [effect for effect in MPV_EFFECTS if effect.category == category]

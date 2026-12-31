"""Localized display text for FFmpeg and mpv parameter values."""
from utilities.i18n import N_


def parameter_label(param) -> str:
    """Resolve catalog labels after the user's language has been loaded."""
    label = _(param.label)
    if getattr(param, "band", None) is not None:
        return label.format(band=param.band)
    return label


# The values stored in presets and passed to filters must stay untranslated.
_CHOICE_LABELS = {
    "increase": N_("Increase"), "decrease": N_("Decrease"), "multiply": N_("Multiply"),
    "start_end": N_("Start and end"), "start_duration": N_("Start and duration"),
    "true": N_("Yes"), "false": N_("No"), "on": N_("On"), "off": N_("Off"),
    "constrained": N_("Constrained"), "lowdelay": N_("Low delay"), "audio": N_("Audio"),
    "voip": "VoIP", "peak": N_("Peak"), "rms": "RMS", "auto": N_("Automatic"),
    "downward": N_("Downward"), "upward": N_("Upward"),
    "average": N_("Average"), "maximum": N_("Maximum"),
    "sinusoidal": N_("Sinusoidal"), "triangular": N_("Triangular"),
    "linear": N_("Linear"), "quadratic": N_("Quadratic"),
    "sine": N_("Sine"), "triangle": N_("Triangle"), "square": N_("Square"),
    "sawup": N_("Rising sawtooth"), "sawdown": N_("Falling sawtooth"),
    "faster": N_("Faster"), "finer": N_("Finer"), "pitch": N_("Pitch"),
    "none": N_("None"), "left": N_("Left"), "right": N_("Right"),
    "mid": N_("Mid"), "side": N_("Side"), "default": N_("Default"),
    "white": N_("White noise"), "vinyl": N_("Vinyl"), "shellac": N_("Shellac"),
    "custom": N_("Custom"), "fast": N_("Fast"), "fixed": N_("Fixed"),
    "indep": N_("Independent"), "left_side": N_("Left/side"), "right_side": N_("Right/side"),
    "mid_side": N_("Mid/side"), "stereo": N_("Stereo"), "mono": N_("Mono"),
    "joint_stereo": N_("Joint Stereo"), "dual_channel": N_("Dual channel"),
}


def choice_label(value):
    return _(_CHOICE_LABELS[value]) if value in _CHOICE_LABELS else str(value)


def parameter_summary(param, value):
    if param.kind == "choice":
        value = choice_label(value)
    elif param.kind == "bool":
        value = _("Yes") if value else _("No")
    return f"{parameter_label(param)} {value}{param.suffix}"

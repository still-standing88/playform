from copy import deepcopy
from math import isfinite

from utilities.i18n import N_


ACTION_LABELS = {
    "disabled": N_("Disabled"),
    "toggle_controls": N_("Show/hide controls"),
    "play_pause": N_("Play/Pause"),
    "seek_backward": N_("Seek backward"),
    "seek_forward": N_("Seek forward"),
    "previous": N_("Previous track"),
    "next": N_("Next track"),
    "mute": N_("Mute/Unmute"),
    "fullscreen": N_("Enter/exit fullscreen"),
    "bookmark": N_("Add bookmark"),
    "loop_start": N_("Set repeat loop start"),
    "loop_end": N_("Set repeat loop end"),
    "clear_loop": N_("Clear repeat loop"),
    "menu": N_("Show playback menu"),
    "subtitles": N_("Show/hide subtitles"),
    "screenshot": N_("Take screenshot"),
    "playlist": N_("Show playlist"),
    "queue": N_("Show queue"),
    "temporary_speed": N_("Temporary fast playback while held"),
    "seek": N_("Scrub playback position"),
    "volume": N_("Adjust volume"),
    "brightness": N_("Adjust video brightness"),
    "zoom": N_("Zoom video"),
    "pan": N_("Pan video"),
}
TAP_ACTIONS = tuple(list(ACTION_LABELS)[:18])
GESTURES = {
    "tap": (N_("Taps and holds"), N_("Single tap"), TAP_ACTIONS),
    "double_tap_left": (N_("Taps and holds"), N_("Double tap: left third"), TAP_ACTIONS),
    "double_tap_center": (N_("Taps and holds"), N_("Double tap: centre third"), TAP_ACTIONS),
    "double_tap_right": (N_("Taps and holds"), N_("Double tap: right third"), TAP_ACTIONS),
    "long_press": (N_("Taps and holds"), N_("Long press"), TAP_ACTIONS + ("temporary_speed",)),
    "horizontal_drag": (N_("One-finger swipes"), N_("Horizontal swipe"), ("disabled", "seek")),
    "vertical_drag_left": (N_("One-finger swipes"), N_("Vertical swipe: left half"), ("disabled", "volume", "brightness")),
    "vertical_drag_right": (N_("One-finger swipes"), N_("Vertical swipe: right half"), ("disabled", "volume", "brightness")),
    "pinch": (N_("Two-finger gestures"), N_("Pinch"), ("disabled", "zoom")),
    "two_finger_drag": (N_("Two-finger gestures"), N_("Two-finger drag"), ("disabled", "pan")),
}
DEFAULT_SETTINGS = {
    "enabled": True,
    "fullscreen_only": False,
    "feedback": True,
    "seek_backward_seconds": 10,
    "seek_forward_seconds": 10,
    "scrub_seconds": 120,
    "sensitivity": 1.0,
    "volume_limit": 150,
    "hold_ms": 600,
    "double_tap_ms": 300,
    "drag_threshold": 20,
    "hold_speed": 2.0,
    "bindings": {
        "tap": "toggle_controls",
        "double_tap_left": "seek_backward",
        "double_tap_center": "play_pause",
        "double_tap_right": "seek_forward",
        "long_press": "menu",
        "horizontal_drag": "seek",
        "vertical_drag_left": "brightness",
        "vertical_drag_right": "volume",
        "pinch": "zoom",
        "two_finger_drag": "pan",
    },
}
SETTING_RANGES = {
    "seek_backward_seconds": (1, 600), "seek_forward_seconds": (1, 600),
    "scrub_seconds": (10, 3600), "sensitivity": (0.25, 3.0),
    "volume_limit": (10, 300), "hold_ms": (300, 2000),
    "double_tap_ms": (150, 700), "drag_threshold": (8, 80),
    "hold_speed": (0.25, 3.0),
}


def default_settings(preset="video"):
    settings = deepcopy(DEFAULT_SETTINGS)
    if preset == "audio":
        settings["seek_backward_seconds"] = 10
        settings["seek_forward_seconds"] = 30
        settings["bindings"].update({
            "long_press": "bookmark", "vertical_drag_left": "disabled",
            "pinch": "disabled", "two_finger_drag": "disabled",
        })
    return settings


def normalize_settings(value):
    settings = default_settings()
    if not isinstance(value, dict):
        return settings
    for key in ("enabled", "fullscreen_only", "feedback"):
        if isinstance(value.get(key), bool):
            settings[key] = value[key]
    for key, (low, high) in SETTING_RANGES.items():
        number = value.get(key)
        if isinstance(number, (int, float)) and not isinstance(number, bool) and isfinite(number):
            number = max(low, min(high, number))
            settings[key] = float(number) if isinstance(settings[key], float) else int(number)
    bindings = value.get("bindings")
    if isinstance(bindings, dict):
        for gesture, (_, _, actions) in GESTURES.items():
            if bindings.get(gesture) in actions:
                settings["bindings"][gesture] = bindings[gesture]
    return settings

import os

from utilities.i18n import N_

title_lngs ={
  "en-US": N_("English (United States)"),
  "en-GB": N_("English (United Kingdom)"),
  "fr-FR": N_("French (France)"),
  "es-ES": N_("Spanish (Spain)"),
  "de-DE": N_("German (Germany)"),
  "it-IT": N_("Italian (Italy)"),
  "pt-PT": N_("Portuguese (Portugal)"),
  "pt-BR": N_("Portuguese (Brazil)"),
  "ru-RU": N_("Russian (Russia)"),
  "zh-CN": N_("Chinese (Simplified, China)"),
  "zh-TW": N_("Chinese (Traditional, Taiwan)"),
  "ja-JP": N_("Japanese (Japan)"),
  "ko-KR": N_("Korean (South Korea)"),
  "ar-SA": N_("Arabic (Saudi Arabia)"),
  "hi-IN": N_("Hindi (India)"),
  "he-IL": N_("Hebrew (Israel)"),
  "nl-NL": N_("Dutch (Netherlands)"),
  "sv-SE": N_("Swedish (Sweden)"),
  "da-DK": N_("Danish (Denmark)"),
  "fi-FI": N_("Finnish (Finland)"),
  "no-NO": N_("Norwegian (Norway)"),
  "pl-PL": N_("Polish (Poland)"),
  "tr-TR": N_("Turkish (Turkey)"),
  "cs-CZ": N_("Czech (Czech Republic)"),
  "el-GR": N_("Greek (Greece)"),
  "hu-HU": N_("Hungarian (Hungary)"),
  "ro-RO": N_("Romanian (Romania)"),
  "sk-SK": N_("Slovak (Slovakia)"),
  "uk-UA": N_("Ukrainian (Ukraine)"),
  "vi-VN": N_("Vietnamese (Vietnam)")
}

video_resolutions = {
    "X600-480": {"width": 600, "height": 480},
    "X800-600": {"width": 800, "height": 600},
    "X1024-720": {"width": 1024, "height": 720},
    "X1280-720": {"width": 1280, "height": 720},
    "X1280-800": {"width": 1280, "height": 800},
    "X1600-900": {"width": 1600, "height": 900},
    "X1920-1080": {"width": 1920, "height": 1080},
}

video_speeds = [0.25, 0.50, 0.75, 1.0,1.25, 1.5,1.75,2.0,2.5,3.0]

video_rotations = [0, 90, 180, 270]

video_aspect_ratios = [
    "16:9",
    "4:3",
    "1:1",
    "16:10",
    "5:4",
    "21:9",
    "32:9",
    "2.35:1",
    "2.39:1",
]

video_scales = [
    "0.25",
    "0.5",
    "1",
    "1.5",
    "2",
    "2.5",
    "3",
    "4",
    "5"
]

screenshot_formats = ["jpg", "png", "tiff"]
app_languages = ["EN - English", "FR - Français", "AR - العربية", "ES - Español"]

# Video quality/decode options for the player's More Options > Video Quality
# submenu. Each list is (label, mpv value); values verified accepted by the
# bundled libmpv build, so an unlisted one means that build rejects it.
video_hwdec_modes = [
    (N_("Automatic (safe)"), "auto-safe"),
    (N_("Automatic (any)"), "auto"),
    (N_("Disabled"), "no"),
    ("D3D11 VA", "d3d11va"),
    ("DXVA2", "dxva2"),
    ("NVDEC", "nvdec"),
    ("Vulkan", "vulkan"),
]

video_scalers = [
    (N_("Bilinear (fastest)"), "bilinear"),
    ("Spline36", "spline36"),
    ("Lanczos", "lanczos"),
    (N_("EWA Lanczos Sharp (best)"), "ewa_lanczossharp"),
    (N_("Nearest neighbour"), "nearest"),
]

video_downscalers = [
    ("Mitchell", "mitchell"),
    (N_("Bilinear"), "bilinear"),
    ("Catmull-Rom", "catmull_rom"),
]

video_interpolation_scalers = [
    (N_("Oversample"), "oversample"),
    ("Mitchell", "mitchell"),
    (N_("Linear"), "linear"),
]

video_framedrop_modes = [
    (N_("Disabled"), "no"),
    (N_("Output only"), "vo"),
    (N_("Decoder only"), "decoder"),
    (N_("Decoder and output"), "decoder+vo"),
]

video_tone_mapping_modes = [
    (N_("Automatic"), "auto"),
    ("BT.2390", "bt.2390"),
    ("Reinhard", "reinhard"),
    ("Hable", "hable"),
    ("Mobius", "mobius"),
    (N_("Clip"), "clip"),
    ("Spline", "spline"),
]

video_sync_modes = [
    (N_("Audio clock"), "audio"),
    (N_("Display (resample audio)"), "display-resample"),
    (N_("Display (drop frames)"), "display-vdrop"),
    (N_("Desynchronized"), "desync"),
]

# How mpv treats an ASS/SSA subtitle's own embedded styling. Without "force",
# the app's font/colour/size settings are ignored for those formats.
subtitle_ass_override_modes = [
    (N_("Keep subtitle styling, scale only"), "scale"),
    (N_("Keep subtitle styling"), "no"),
    (N_("Override with app settings"), "force"),
    (N_("Override, keeping positions"), "yes"),
    (N_("Strip all styling"), "strip"),
]

"""Pinned model catalog; downloads never add Python ML dependencies."""
from dataclasses import dataclass
from pathlib import Path
import json

from utilities.functions import get_app_path
from utilities.i18n import N_


# Whisper's language names/codes, including large-v3's Cantonese support.
LANGUAGES = {
    "en": N_("English"), "zh": N_("Chinese"), "de": N_("German"),
    "es": N_("Spanish"), "ru": N_("Russian"), "ko": N_("Korean"),
    "fr": N_("French"), "ja": N_("Japanese"), "pt": N_("Portuguese"),
    "tr": N_("Turkish"), "pl": N_("Polish"), "ca": N_("Catalan"),
    "nl": N_("Dutch"), "ar": N_("Arabic"), "sv": N_("Swedish"),
    "it": N_("Italian"), "id": N_("Indonesian"), "hi": N_("Hindi"),
    "fi": N_("Finnish"), "vi": N_("Vietnamese"), "he": N_("Hebrew"),
    "uk": N_("Ukrainian"), "el": N_("Greek"), "ms": N_("Malay"),
    "cs": N_("Czech"), "ro": N_("Romanian"), "da": N_("Danish"),
    "hu": N_("Hungarian"), "ta": N_("Tamil"), "no": N_("Norwegian"),
    "th": N_("Thai"), "ur": N_("Urdu"), "hr": N_("Croatian"),
    "bg": N_("Bulgarian"), "lt": N_("Lithuanian"), "la": N_("Latin"),
    "mi": N_("Maori"), "ml": N_("Malayalam"), "cy": N_("Welsh"),
    "sk": N_("Slovak"), "te": N_("Telugu"), "fa": N_("Persian"),
    "lv": N_("Latvian"), "bn": N_("Bengali"), "sr": N_("Serbian"),
    "az": N_("Azerbaijani"), "sl": N_("Slovenian"), "kn": N_("Kannada"),
    "et": N_("Estonian"), "mk": N_("Macedonian"), "br": N_("Breton"),
    "eu": N_("Basque"), "is": N_("Icelandic"), "hy": N_("Armenian"),
    "ne": N_("Nepali"), "mn": N_("Mongolian"), "bs": N_("Bosnian"),
    "kk": N_("Kazakh"), "sq": N_("Albanian"), "sw": N_("Swahili"),
    "gl": N_("Galician"), "mr": N_("Marathi"), "pa": N_("Punjabi"),
    "si": N_("Sinhala"), "km": N_("Khmer"), "sn": N_("Shona"),
    "yo": N_("Yoruba"), "so": N_("Somali"), "af": N_("Afrikaans"),
    "oc": N_("Occitan"), "ka": N_("Georgian"), "be": N_("Belarusian"),
    "tg": N_("Tajik"), "sd": N_("Sindhi"), "gu": N_("Gujarati"),
    "am": N_("Amharic"), "yi": N_("Yiddish"), "lo": N_("Lao"),
    "uz": N_("Uzbek"), "fo": N_("Faroese"), "ht": N_("Haitian Creole"),
    "ps": N_("Pashto"), "tk": N_("Turkmen"), "nn": N_("Nynorsk"),
    "mt": N_("Maltese"), "sa": N_("Sanskrit"), "lb": N_("Luxembourgish"),
    "my": N_("Myanmar"), "bo": N_("Tibetan"), "tl": N_("Tagalog"),
    "mg": N_("Malagasy"), "as": N_("Assamese"), "tt": N_("Tatar"),
    "haw": N_("Hawaiian"), "ln": N_("Lingala"), "ha": N_("Hausa"),
    "ba": N_("Bashkir"), "jw": N_("Javanese"), "su": N_("Sundanese"),
    "yue": N_("Cantonese"),
}


@dataclass(frozen=True)
class Model:
    id: str
    label: str
    filename: str
    size: int
    sha256: str
    memory_mb: int
    english_only: bool

    @property
    def languages(self):
        if self.english_only:
            return {"en": LANGUAGES["en"]}
        return {k: v for k, v in LANGUAGES.items() if k != "yue" or "v3" in self.id}

    @property
    def path(self):
        return models_dir() / self.filename

    @property
    def url(self):
        return f"https://huggingface.co/ggerganov/whisper.cpp/resolve/{REVISION}/{self.filename}"

    def installed(self):
        return self.path.is_file() and self.path.stat().st_size == self.size

    def description(self):
        if self.english_only:
            purpose = _("Optimized for English speech. Language selection is automatic.")
        elif "turbo" in self.id:
            purpose = _("Faster multilingual transcription. English translation is unavailable.")
        else:
            purpose = _("Detects the spoken language or uses your selection. Can translate to English.")
        return "\n".join((
            self.label,
            purpose,
            _("Download size: {size:.1f} MiB").format(size=self.size / 1024**2),
            _("Estimated RAM for the unquantized model: {ram} MB").format(ram=self.memory_mb),
            _("Transcribes offline on the CPU with whisper.cpp. Quantized models use less disk space. "
              "Larger models are usually more accurate but need more memory and time."),
            _("Segment timestamps and confidence colors are available. The colors show estimates, not measured accuracy."),
            _("Supported languages: {languages}").format(languages=", ".join(sorted(map(_, self.languages.values())))),
            _("License: MIT"),
            "https://huggingface.co/ggerganov/whisper.cpp",
        ))


def models_dir():
    return Path(get_app_path()) / "models" / "whisper"


_MANIFEST = json.loads(Path(__file__).with_name("models.json").read_text(encoding="utf-8"))
REVISION = _MANIFEST["revision"]
MODELS = tuple(Model(**entry) for entry in _MANIFEST["models"])

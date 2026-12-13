"""Pinned model catalog; downloads never add Python ML dependencies."""
from dataclasses import dataclass
from pathlib import Path
import json

from utilities.functions import get_app_path


# Whisper's language names/codes, including large-v3's Cantonese support.
LANGUAGES = dict(entry.split(":", 1) for entry in (
    "en:English zh:Chinese de:German es:Spanish ru:Russian ko:Korean fr:French "
    "ja:Japanese pt:Portuguese tr:Turkish pl:Polish ca:Catalan nl:Dutch ar:Arabic "
    "sv:Swedish it:Italian id:Indonesian hi:Hindi fi:Finnish vi:Vietnamese he:Hebrew "
    "uk:Ukrainian el:Greek ms:Malay cs:Czech ro:Romanian da:Danish hu:Hungarian "
    "ta:Tamil no:Norwegian th:Thai ur:Urdu hr:Croatian bg:Bulgarian lt:Lithuanian "
    "la:Latin mi:Maori ml:Malayalam cy:Welsh sk:Slovak te:Telugu fa:Persian "
    "lv:Latvian bn:Bengali sr:Serbian az:Azerbaijani sl:Slovenian kn:Kannada "
    "et:Estonian mk:Macedonian br:Breton eu:Basque is:Icelandic hy:Armenian "
    "ne:Nepali mn:Mongolian bs:Bosnian kk:Kazakh sq:Albanian sw:Swahili gl:Galician "
    "mr:Marathi pa:Punjabi si:Sinhala km:Khmer sn:Shona yo:Yoruba so:Somali "
    "af:Afrikaans oc:Occitan ka:Georgian be:Belarusian tg:Tajik sd:Sindhi "
    "gu:Gujarati am:Amharic yi:Yiddish lo:Lao uz:Uzbek fo:Faroese ht:Haitian_Creole "
    "ps:Pashto tk:Turkmen nn:Nynorsk mt:Maltese sa:Sanskrit lb:Luxembourgish "
    "my:Myanmar bo:Tibetan tl:Tagalog mg:Malagasy as:Assamese tt:Tatar "
    "haw:Hawaiian ln:Lingala ha:Hausa ba:Bashkir jw:Javanese su:Sundanese yue:Cantonese"
).split())
LANGUAGES = {code: name.replace("_", " ") for code, name in LANGUAGES.items()}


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
        return (f"{self.label}\n{purpose}\nDownload: {self.size / 1024**2:.1f} MiB\n"
                f"Approximate RAM guidance (unquantized baseline): {self.memory_mb} MB\n"
                "Offline CPU transcription with whisper.cpp. Quantized weights reduce disk use. "
                "Larger models generally improve accuracy and require more memory/time.\n"
                "Supports segment timestamps and confidence colors. Probabilities are estimates, "
                "not calibrated accuracy scores.\nSupported languages: "
                + ", ".join(self.languages.values()) + "\nLicense: MIT\n"
                "https://huggingface.co/ggerganov/whisper.cpp")


def models_dir():
    return Path(get_app_path()) / "models" / "whisper"


_MANIFEST = json.loads(Path(__file__).with_name("models.json").read_text(encoding="utf-8"))
REVISION = _MANIFEST["revision"]
MODELS = tuple(Model(**entry) for entry in _MANIFEST["models"])

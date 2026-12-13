import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from utilities.functions import get_cache_dir
from .catalog import Model


@dataclass(frozen=True)
class Settings:
    model: Model
    runtime: str
    language: str = "auto"
    timestamps: bool = False
    colors: bool = False
    translate: bool = False


class TranscriptionJob(QThread):
    progress = Signal(int, int, str)
    detail = Signal(str)
    log = Signal(str)
    result_ready = Signal(str, list, str)

    def __init__(self, files, settings, ffmpeg, parent=None):
        super().__init__(parent)
        self.files = tuple(files)
        self.settings = settings
        self.ffmpeg = ffmpeg
        self.cancelled = False
        self._process = None

    def stop(self):
        self.cancelled = True
        process = self._process
        if process and process.poll() is None:
            process.kill()

    def _execute(self, args):
        if self.cancelled:
            raise InterruptedError
        with subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            text=True, encoding="utf-8", errors="replace",
        ) as process:
            self._process = process
            try:
                if self.cancelled:
                    process.kill()
                for line in process.stdout:
                    line = line.strip()
                    if line:
                        self.log.emit(line)
                    match = re.search(r"progress\s*=\s*(\d+%)", line)
                    if match:
                        self.detail.emit(match[1])
                code = process.wait()
            finally:
                self._process = None
        if self.cancelled:
            raise InterruptedError
        if code:
            raise RuntimeError(_("{name} exited with code {code}. See Output for details.").format(
                name=Path(args[0]).name, code=code))

    def _transcribe(self, source, folder):
        if not source.is_file():
            raise FileNotFoundError(str(source))
        audio = source
        if source.suffix.lower() not in (".wav", ".mp3", ".flac", ".ogg"):
            if not self.ffmpeg or not shutil.which(self.ffmpeg):
                raise RuntimeError(_("FFmpeg is required to extract audio from this file."))
            self.detail.emit(_("Extracting audio"))
            audio = folder / "audio.wav"
            self._execute([self.ffmpeg, "-nostdin", "-loglevel", "error", "-i", source,
                           "-map", "0:a:0", "-vn", "-ar", "16000", "-ac", "1",
                           "-c:a", "pcm_s16le", audio])
        options = self.settings
        language = "en" if options.model.english_only else options.language
        self.detail.emit(_("Transcribing"))
        output = folder / "transcript"
        args = [options.runtime, "-m", options.model.path, "-f", audio, "-l", language,
                "-pp", "-ng", "-of", output, "-ojf" if options.colors else "-oj"]
        if options.translate:
            args.append("-tr")
        self._execute(args)
        report = json.loads(output.with_suffix(".json").read_text(encoding="utf-8", errors="replace"))
        return report["transcription"]

    def run(self):
        for index, path in enumerate(self.files):
            if self.cancelled:
                break
            self.progress.emit(index, len(self.files), Path(path).name)
            self.log.emit(path)
            try:
                cache = Path(get_cache_dir()) / "transcription"
                cache.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(dir=cache) as folder:
                    segments = self._transcribe(Path(path), Path(folder))
            except Exception as exc:
                if self.cancelled:
                    break
                error = str(exc) or type(exc).__name__
                self.log.emit(f"{path}: {error}")
                self.result_ready.emit(path, [], error)
            else:
                self.result_ready.emit(path, segments, "")
            self.progress.emit(index + 1, len(self.files), "")

"""Verified optional downloads and runtime discovery."""
import hashlib
import os
import platform
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from utilities.functions import get_app_path, get_parent_dir, get_cache_dir

RUNTIME_VERSION = "v1.8.3"
RUNTIME_SHA256 = "d824b1e37599f882b396e73f1ee0bfd5d0529f700314c48311dcbd00b803321d"


def runtime_dir():
    return Path(get_app_path()) / "bin" / "whisper" / RUNTIME_VERSION


def find_runtime():
    name = "whisper-cli.exe" if os.name == "nt" else "whisper-cli"
    candidates = [runtime_dir() / name, Path(get_parent_dir()) / "bin" / name]
    return next((str(p) for p in candidates if p.is_file()), shutil.which(name) or "")


def can_download_runtime():
    return os.name == "nt" and platform.machine().lower() in ("amd64", "x86_64", "arm64", "aarch64")


class DownloadCancelled(Exception):
    pass


class ModelDownloadJob(QThread):
    progress = Signal(str, int, int)
    message = Signal(str)
    completed = Signal(bool)

    def __init__(self, models, include_runtime=True, parent=None):
        super().__init__(parent)
        self.models = tuple(models)
        self.include_runtime = include_runtime

    def _check_cancel(self):
        if self.isInterruptionRequested():
            raise DownloadCancelled("Download cancelled")

    def _download(self, url, destination, digest, expected_size=0):
        destination.parent.mkdir(parents=True, exist_ok=True)
        part = destination.with_suffix(destination.suffix + ".part")
        self._check_cancel()
        try:
            sha = hashlib.sha256()
            received = 0
            req = urllib.request.Request(url, headers={"User-Agent": "PlayForm"})
            with urllib.request.urlopen(req, timeout=30) as response, part.open("wb") as out:
                total = expected_size or int(response.headers.get("Content-Length", 0))
                if total and shutil.disk_usage(destination.parent).free < total + 16 * 1024**2:
                    raise OSError("Insufficient disk space for download")
                while chunk := response.read(256 * 1024):
                    self._check_cancel()
                    out.write(chunk)
                    sha.update(chunk)
                    received += len(chunk)
                    self.progress.emit(destination.name, received, total)
            if expected_size and received != expected_size:
                raise ValueError("Downloaded model size does not match catalog")
            if sha.hexdigest() != digest:
                raise ValueError("SHA256 verification failed; download was not installed")
            self._check_cancel()
            os.replace(part, destination)
        finally:
            part.unlink(missing_ok=True)

    def _install_runtime(self):
        if find_runtime():
            return
        if not can_download_runtime():
            raise RuntimeError("Install whisper-cli for your platform and add it to PATH, or select it in transcription settings. Upstream supplies downloadable CLI archives for Windows only.")
        cache = Path(get_cache_dir()) / "transcription"
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as directory:
            archive = Path(directory) / "whisper-bin-x64.zip"
            self._download(f"https://github.com/ggml-org/whisper.cpp/releases/download/{RUNTIME_VERSION}/{archive.name}", archive, RUNTIME_SHA256)
            extracted = Path(directory) / "runtime"
            with zipfile.ZipFile(archive) as zf:
                # Only regular runtime files are needed; never extract arbitrary paths.
                for info in zf.infolist():
                    self._check_cancel()
                    if info.is_dir():
                        continue
                    if Path(info.filename).suffix.lower() not in (".exe", ".dll", ".txt", ".md"):
                        continue
                    target = extracted / Path(info.filename).name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info) as source, target.open("wb") as out:
                        shutil.copyfileobj(source, out)
            if not (extracted / "whisper-cli.exe").is_file():
                raise RuntimeError("whisper-cli.exe missing from runtime archive")
            runtime_dir().parent.mkdir(parents=True, exist_ok=True)
            if runtime_dir().exists():
                raise RuntimeError("Runtime directory already exists; remove the incomplete runtime before retrying")
            shutil.move(str(extracted), str(runtime_dir()))
        self.message.emit("Whisper CPU runtime installed (MIT): https://github.com/ggml-org/whisper.cpp")

    def run(self):
        errors = []
        for model in self.models:
            if self.isInterruptionRequested():
                break
            try:
                if model.installed():
                    continue
                self.message.emit(f"Downloading {model.label}")
                self._download(model.url, model.path, model.sha256, model.size)
            except Exception as exc:
                errors.append(f"{model.label}: {exc}")
        if self.include_runtime and not self.isInterruptionRequested():
            try:
                self.message.emit("Downloading the whisper.cpp runtime...")
                self._install_runtime()
            except Exception as exc:
                errors.append(f"whisper.cpp: {exc}")
        if self.isInterruptionRequested():
            self.message.emit("Download cancelled")
        elif errors:
            self.message.emit("\n".join(errors))
        else:
            self.message.emit("Downloads verified and installed.")
        self.completed.emit(not errors and not self.isInterruptionRequested())

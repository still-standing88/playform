"""Verified optional downloads and runtime discovery."""
import hashlib
import os
import platform
import shutil
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from utilities.functions import get_app_path, get_parent_dir, get_cache_dir

RUNTIME_VERSION = "v1.8.3"
RUNTIME_REPOSITORY = "still-standing88/whisper-cli-runtime"
RUNTIME_BUILDS = {
    ("windows", "x64"): ("zip", "97974b171b3b1fb560c91a5845b75f8e5551cad3039940e4968aed19b7861b75"),
    ("linux", "x64"): ("tar.gz", "54792bfad0c535b1a6d25aae3c4b39a6033b1ff2f857f25c3cb363e0aa91b2a9"),
    ("linux", "arm64"): ("tar.gz", "2b34e55e5249b3077876cb2142bb22079a6fc3ad541ef2420bbf7f28591671de"),
    ("macos", "x64"): ("tar.gz", "f2bc4b5a1f80c825a7ed1a8ed04ae310600ab7add1577babf2447b8266e9bb56"),
    ("macos", "arm64"): ("tar.gz", "bbfc046e38c0881093cf6739b8a71220352e9501397ad53ee8e157ba6fd7694d"),
}


def runtime_dir():
    return Path(get_app_path()) / "bin" / "whisper" / RUNTIME_VERSION


def find_runtime():
    name = "whisper-cli.exe" if os.name == "nt" else "whisper-cli"
    candidates = [runtime_dir() / name, Path(get_parent_dir()) / "bin" / name]
    return next((str(p) for p in candidates if p.is_file()), shutil.which(name) or "")


def can_download_runtime():
    return _runtime_target() in RUNTIME_BUILDS


def _runtime_target():
    system = platform.system().lower()
    if system == "windows":
        system = "windows"
    elif system == "darwin":
        system = "macos"
    elif system == "linux":
        system = "linux"
    else:
        return None
    machine = platform.machine().lower()
    # Windows on ARM64 can run x64 applications through its built-in emulation.
    if system == "windows" and machine in ("arm64", "aarch64"):
        return "windows", "x64"
    if machine in ("amd64", "x86_64", "x64"):
        arch = "x64"
    elif machine in ("arm64", "aarch64"):
        arch = "arm64"
    else:
        return None
    return system, arch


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
            raise DownloadCancelled(_("Download cancelled"))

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
                    raise OSError(_("Insufficient disk space for download"))
                while chunk := response.read(256 * 1024):
                    self._check_cancel()
                    out.write(chunk)
                    sha.update(chunk)
                    received += len(chunk)
                    self.progress.emit(destination.name, received, total)
            if expected_size and received != expected_size:
                raise ValueError(_("Downloaded model size does not match catalog"))
            if sha.hexdigest() != digest:
                raise ValueError(_("SHA256 verification failed; download was not installed"))
            self._check_cancel()
            os.replace(part, destination)
        finally:
            part.unlink(missing_ok=True)

    def _install_runtime(self):
        if find_runtime():
            return
        target = _runtime_target()
        if target not in RUNTIME_BUILDS:
            raise RuntimeError(_("No bundled whisper-cli runtime is available for this platform. Select an installed whisper-cli in Transcription Settings."))
        archive_type, digest = RUNTIME_BUILDS[target]
        system, arch = target
        name = f"whisper-cli-{RUNTIME_VERSION}-{system}-{arch}.{archive_type}"
        url = f"https://github.com/{RUNTIME_REPOSITORY}/releases/download/{RUNTIME_VERSION}/{name}"
        cache = Path(get_cache_dir()) / "transcription"
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as directory:
            archive = Path(directory) / name
            self._download(url, archive, digest)
            executable = "whisper-cli.exe" if system == "windows" else "whisper-cli"
            extracted = Path(directory) / "runtime"
            extracted.mkdir()
            if archive_type == "zip":
                with zipfile.ZipFile(archive) as package:
                    member = package.open(f"package/{executable}")
                    with member, (extracted / executable).open("wb") as out:
                        shutil.copyfileobj(member, out)
                    with package.open("package/LICENSE") as source, (extracted / "LICENSE").open("wb") as out:
                        shutil.copyfileobj(source, out)
            else:
                with tarfile.open(archive, "r:gz") as package:
                    for member_name in (executable, "LICENSE"):
                        self._check_cancel()
                        member = package.extractfile(member_name)
                        if member is None:
                            raise RuntimeError(_("{file} missing from runtime archive").format(file=member_name))
                        with member, (extracted / member_name).open("wb") as out:
                            shutil.copyfileobj(member, out)
                (extracted / executable).chmod(0o755)
            if not (extracted / executable).is_file():
                raise RuntimeError(_("{file} missing from runtime archive").format(file=executable))
            destination = runtime_dir()
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                raise RuntimeError(_("Runtime directory already exists; remove the incomplete runtime before retrying"))
            shutil.move(str(extracted), str(destination))
        self.message.emit(_("Whisper CPU runtime installed (MIT): {url}").format(url=f"https://github.com/{RUNTIME_REPOSITORY}"))

    def run(self):
        errors = []
        for model in self.models:
            if self.isInterruptionRequested():
                break
            try:
                if model.installed():
                    continue
                self.message.emit(_("Downloading {name}").format(name=model.label))
                self._download(model.url, model.path, model.sha256, model.size)
            except Exception as exc:
                errors.append(f"{model.label}: {exc}")
        if self.include_runtime and not self.isInterruptionRequested():
            try:
                self.message.emit(_("Downloading the whisper.cpp runtime..."))
                self._install_runtime()
            except Exception as exc:
                errors.append(f"whisper.cpp: {exc}")
        if self.isInterruptionRequested():
            self.message.emit(_("Download cancelled"))
        elif errors:
            self.message.emit("\n".join(errors))
        else:
            self.message.emit(_("Downloads verified and installed."))
        self.completed.emit(not errors and not self.isInterruptionRequested())

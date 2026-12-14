import os
import sys
import json
import platform as _platform_mod
import subprocess
import shutil
import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, Signal, Slot, QTimer, QUrl, Qt
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTextEdit, QListWidget, QListWidgetItem,
    QApplication, QMessageBox, QProgressBar, QWidget,
)


_12H_MS = 12 * 60 * 60 * 1000
_CHECK_DELAY_MS = 3_000


def _current_platform() -> str:
    system_name = _platform_mod.system().lower()
    return "macos" if system_name == "darwin" else ("windows" if system_name == "windows" else "linux")


def _current_arch() -> str:
    machine = _platform_mod.machine().lower()
    if machine in ("amd64", "x86_64"):
        return "x64"
    elif machine in ("arm64", "aarch64"):
        return "arm64"
    elif machine in ("i386", "i686", "x86"):
        return "x86"
    return machine if machine else "unknown"


def _strip_v(tag: str) -> str:
    return tag.lstrip("vV")


def _is_newer(remote_tag: str, local_version: str) -> bool:
    try:
        remote = tuple(int(x) for x in _strip_v(remote_tag).split("."))
        local = tuple(int(x) for x in _strip_v(local_version).split("."))
        return remote > local
    except Exception:
        return False


def _is_frozen() -> bool:
    from utilities.functions import is_frozen

    return is_frozen()


def _get_app_path() -> str:
    from utilities.functions import get_app_path

    return get_app_path()


class UpdateAvailableDialog(QDialog):
    download_now = Signal(dict)
    download_later = Signal()

    def __init__(self, release: dict, parent=None, dev_mode: bool = False):
        super().__init__(parent)
        self._release = release
        self._dev_mode = dev_mode
        tag = release.get("tag_name", "")
        title = release.get("name") or tag
        self.setWindowTitle(_("Update Available - {title}").format(title=title))
        self.setWindowFlag(Qt.WindowType.WindowMinimizeButtonHint)
        self.setModal(True)
        self.setMinimumSize(560, 420)
        self.resize(640, 500)
        self._build_ui(release, tag)

    def _build_ui(self, release: dict, tag: str):
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(16, 12, 16, 12)

        current = os.environ.get("APP_VERSION", "")
        header = QLabel(
            _(
                "<b>A new version of {app} is available!</b><br>"
                "Your version: <b>{current}</b> -> New version: <b>{new}</b>"
            ).format(
                app=os.environ.get("APP_NAME", "PlayForm"),
                current=current,
                new=_strip_v(tag),
            )
        )
        header.setWordWrap(True)
        layout.addWidget(header)

        notes_label = QLabel(_("<b>Release notes:</b>"))
        layout.addWidget(notes_label)

        notes = QTextEdit()
        notes.setReadOnly(True)
        notes.setTabChangesFocus(True)
        notes.setMarkdown(release.get("body") or _("No release notes provided."))
        notes.setMinimumHeight(160)
        layout.addWidget(notes, 1)

        assets = release.get("assets", [])
        if assets:
            files_label = QLabel(_("<b>Release files ({count}):</b>").format(count=len(assets)))
            layout.addWidget(files_label)

            files_list = QListWidget()
            files_list.setMaximumHeight(100)
            for asset in assets:
                size_mb = asset.get("size", 0) / (1024 * 1024)
                item = QListWidgetItem(_("{name}  ({size:.2f} MB)").format(name=asset['name'], size=size_mb))
                files_list.addItem(item)
            layout.addWidget(files_list)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        later_btn = QPushButton(_("Download Later"))
        later_btn.setFixedWidth(120)
        later_btn.clicked.connect(self._on_later)
        btn_row.addWidget(later_btn)

        now_btn = QPushButton(_("Download Now"))
        now_btn.setFixedWidth(120)
        now_btn.setDefault(not self._dev_mode)
        now_btn.clicked.connect(self._on_now)
        if self._dev_mode:
            now_btn.setEnabled(False)
            now_btn.setToolTip(
                _(
                    "Automatic download is not available in developer mode.\n"
                    "Please download the update manually from the releases page."
                )
            )
        btn_row.addWidget(now_btn)

        layout.addLayout(btn_row)

    def _on_now(self):
        self.accept()
        self.download_now.emit(self._release)

    def _on_later(self):
        self.download_later.emit()
        self.reject()


class _DownloadProgressDialog(QDialog):
    cancelled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(_("Downloading Update"))
        self.setWindowFlag(Qt.WindowType.WindowMinimizeButtonHint)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        self._label = QLabel()
        self._label.setWordWrap(True)
        layout.addWidget(self._label)
        self._progress = QProgressBar()
        self._progress.setAccessibleName(_("Update download progress"))
        layout.addWidget(self._progress)

        minimize_btn = QPushButton(_("Minimize"))
        minimize_btn.clicked.connect(self.showMinimized)
        cancel_btn = QPushButton(_("Cancel"))
        cancel_btn.clicked.connect(self.reject)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_row.addWidget(minimize_btn)
        btn_row.addWidget(cancel_btn)
        layout.addLayout(btn_row)

    def set_progress(self, items, completed):
        received = sum(item.downloaded_size for item in items)
        totals = [item.total_size or item.metadata.get("asset_size", 0) for item in items]
        total = sum(totals) if all(totals) else 0
        self._progress.setRange(0, 100 if total else 0)
        title = _("Downloading Update")
        if total:
            title += f" ({min(100, received * 100 // total)}%)"
        self.setWindowTitle(title)
        if total:
            self._progress.setValue(min(100, received * 100 // total))
        self._label.setText(
            _("Downloaded {size:.1f} MB · {finished} of {expected} files").format(
                size=received / (1024 * 1024), finished=completed, expected=len(items)
            )
        )

    def reject(self):
        self.cancelled.emit()


class UpdateChecker(QObject):
    update_available = Signal(dict)
    no_update = Signal()
    check_error = Signal(str)
    download_ready = Signal(str, str)

    _singleton = None

    @classmethod
    def instance(cls, parent=None) -> "UpdateChecker":
        if cls._singleton is None:
            cls._singleton = cls(parent)
        return cls._singleton

    def __init__(self, parent=None):
        super().__init__(parent)

        self._repo = os.environ.get("APP_GITHUB_REPO", "")
        self._version = os.environ.get("APP_VERSION", "0.0.0")
        self._platform = _current_platform()
        self._arch = _current_arch()
        self._parent_widget: QWidget | None = parent

        self._nam = QNetworkAccessManager(self)
        self._reply: QNetworkReply | None = None

        self._update_downloader = None
        self._progress_dialog: _DownloadProgressDialog | None = None
        self._download_items = []
        self._pending_temp_dir: Path | None = None
        self._pending_zip_name = ""
        self._ready_to_install = False

        self._timer = QTimer(self)
        self._timer.setInterval(_12H_MS)
        self._timer.timeout.connect(self.check_now)
        self._timer.start()

        QTimer.singleShot(_CHECK_DELAY_MS, self.check_now)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._cancel_update_download)

    def check_now(self, *, silent: bool = True):
        if silent:
            from app_config import prefs
            if not prefs.prefs["auto_check_for_updates"]:
                return
        if self._progress_dialog is not None:
            if not silent:
                self._progress_dialog.showNormal()
                self._progress_dialog.raise_()
                self._progress_dialog.activateWindow()
            return
        if self._ready_to_install:
            if not silent:
                self._ask_to_restart()
            return
        if not self._repo:
            return
        if self._reply and not self._reply.isFinished():
            if not silent:
                self._silent = False
            return

        self._silent = silent
        url = f"https://api.github.com/repos/{self._repo}/releases/latest"
        request = QNetworkRequest(QUrl(url))
        request.setHeader(
            QNetworkRequest.KnownHeaders.UserAgentHeader,
            f"{os.environ.get('APP_NAME', 'App')}/{self._version}",
        )
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        self._reply = self._nam.get(request)
        self._reply.finished.connect(self._on_api_reply)

    @Slot()
    def _on_api_reply(self):
        reply = self._reply
        if reply is None:
            return

        try:
            http_status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            data = bytes(reply.readAll()).decode("utf-8", errors="replace")

            try:
                release = json.loads(data)
            except json.JSONDecodeError:
                release = {}

            if http_status == 404 or (
                reply.error() != QNetworkReply.NetworkError.NoError
                and http_status is not None
                and http_status >= 400
            ):
                self.check_error.emit(
                    release.get("message", _("HTTP {status}").format(status=http_status))
                )
                if not getattr(self, "_silent", True):
                    QMessageBox.information(
                        self._parent_widget,
                        _("No Releases Found"),
                        _("No releases have been published for this application yet."),
                    )
                return

            if reply.error() != QNetworkReply.NetworkError.NoError:
                err = reply.errorString()
                self.check_error.emit(err)
                if not getattr(self, "_silent", True):
                    QMessageBox.warning(
                        self._parent_widget,
                        _("Update Check Failed"),
                        _("Could not reach the update server:\n{error}").format(error=err),
                    )
                return

            if not release or "tag_name" not in release:
                if not getattr(self, "_silent", True):
                    QMessageBox.information(
                        self._parent_widget,
                        _("No Releases Found"),
                        _("No releases have been published for this application yet."),
                    )
                return

            tag = release["tag_name"]
            if _is_newer(tag, self._version):
                self.update_available.emit(release)
                if (not self._silent or self._parent_widget is None
                        or self._parent_widget.isVisible()):
                    self._show_update_dialog(release)
            else:
                self.no_update.emit()
                if not getattr(self, "_silent", True):
                    QMessageBox.information(
                        self._parent_widget,
                        _("No Update Available"),
                        _("{app} is up to date (version {version}).").format(
                            app=os.environ.get("APP_NAME", "PlayForm"),
                            version=self._version,
                        ),
                    )
        finally:
            reply.deleteLater()
            self._reply = None

    def _show_update_dialog(self, release: dict):
        dlg = UpdateAvailableDialog(release, self._parent_widget, dev_mode=_is_frozen() is False)
        dlg.download_now.connect(self._start_download)
        dlg.exec()

    @Slot(dict)
    def _start_download(self, release: dict):
        if not _is_frozen() or self._progress_dialog is not None or self._ready_to_install:
            return

        assets = release.get("assets", [])
        if not assets:
            QMessageBox.warning(
                self._parent_widget,
                _("Update Error"),
                _("No downloadable assets found in this release."),
            )
            return

        manifest_name = f"{self._platform}-{self._arch}-manifest.json"
        manifest_asset = next((a for a in assets if a["name"] == manifest_name), None)
        if manifest_asset is None:
            QMessageBox.warning(
                self._parent_widget,
                _("Update Error"),
                _("No platform manifest found for '{platform}' in this release.").format(
                    platform=self._platform
                ),
            )
            return

        zip_asset = next(
            (a for a in assets if a["name"].endswith(".zip") and self._platform in a["name"].lower()),
            None,
        )
        if zip_asset is None:
            zip_asset = next((a for a in assets if a["name"].endswith(".zip")), None)
        if zip_asset is None:
            QMessageBox.warning(
                self._parent_widget,
                _("Update Error"),
                _("No zip archive found in this release."),
            )
            return

        from downloader.downloader import Downloader

        files = [manifest_asset, zip_asset]
        signature = next((asset for asset in assets if asset["name"] == zip_asset["name"] + ".sig"), None)
        if signature:
            files.append(signature)
        try:
            staging = Path(_get_app_path()) / "update_temp"
            staging.mkdir(parents=True, exist_ok=True)
            self._pending_temp_dir = Path(tempfile.mkdtemp(prefix="download-", dir=staging))
            self._pending_zip_name = zip_asset["name"]
            self._update_downloader = Downloader(destination=self._pending_temp_dir, max_concurrent=2, persist=False)
            self._update_downloader.pause_queue()
            for asset in files:
                item = self._update_downloader.add_download(
                    asset["browser_download_url"], filename=asset["name"],
                    metadata={"asset_size": asset.get("size") or 0},
                    progress_callback=self._update_progress,
                )
                item.max_retries = 0
                item.status_changed.connect(self._on_update_status_changed, Qt.ConnectionType.QueuedConnection)
                self._download_items.append(item)
        except OSError as error:
            self._finish_download(success=False, error=str(error))
            return

        self._progress_dialog = _DownloadProgressDialog(self._parent_widget)
        self._progress_dialog.cancelled.connect(self._cancel_update_download)
        self._update_progress()
        self._progress_dialog.show()
        self._update_downloader.resume_queue()

    def _update_progress(self, *_progress):
        from downloader.downloader import DownloadStatus

        if self._progress_dialog is not None:
            completed = sum(item.status == DownloadStatus.COMPLETED for item in self._download_items)
            self._progress_dialog.set_progress(self._download_items, completed)

    @Slot(object)
    def _on_update_status_changed(self, _status):
        from downloader.downloader import DownloadStatus

        if self._update_downloader is None:
            return
        statuses = {item.status for item in self._download_items}
        if DownloadStatus.FAILED in statuses:
            self._finish_download(success=False)
        elif statuses == {DownloadStatus.COMPLETED}:
            self._finish_download(success=True)
        else:
            self._update_progress()

    def _finish_download(self, *, success: bool, cancelled=False, error=""):
        downloader, self._update_downloader = self._update_downloader, None
        if downloader is not None:
            downloader.pause_queue()
            downloads = downloader.get_all_downloads()
            for item in list(downloads["active"]):
                downloader.pause_download(item)
            for item in list(downloads["paused"] + downloads["queue"]):
                downloader.cancel_download(item)
            downloader.deleteLater()
        self._download_items.clear()
        if self._progress_dialog is not None:
            dialog, self._progress_dialog = self._progress_dialog, None
            dialog.accept()
            dialog.deleteLater()

        if success:
            self._ready_to_install = True
            self.download_ready.emit(str(self._pending_temp_dir), self._pending_zip_name)
            self._ask_to_restart()
        else:
            if self._pending_temp_dir is not None:
                shutil.rmtree(self._pending_temp_dir, ignore_errors=True)
                self._pending_temp_dir = None
            if not cancelled:
                QMessageBox.critical(
                    self._parent_widget, _("Update Failed"),
                    error or _("One or more update files failed to download. Please try again later."),
                )

    def _ask_to_restart(self):
        if self._parent_widget is not None and (
            not self._parent_widget.isVisible() or self._parent_widget.isMinimized()
        ):
            self._parent_widget.bring_to_front()
        app_name = os.environ.get("APP_NAME", "PlayForm")
        reply = QMessageBox.question(
            self._parent_widget,
            _("Update Ready"),
            _("The update has been downloaded. Restart {app_name} to apply it?").format(app_name=app_name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._apply_update_and_restart()

    def _cancel_update_download(self):
        if self._pending_temp_dir is not None:
            self._ready_to_install = False
            self._finish_download(success=False, cancelled=True)

    def _apply_update_and_restart(self):
        from utilities.functions import get_parent_dir
        app_path = Path(get_parent_dir())
        temp_dir = str(self._pending_temp_dir)
        zip_name = self._pending_zip_name
        if self._parent_widget is not None and not self._parent_widget.confirm_close_with_active_tools():
            return

        if sys.platform == "win32":
            updater_exe = app_path / "updater.exe"
        else:
            updater_exe = app_path / "updater"

        if not updater_exe.exists():
            QMessageBox.critical(
                self._parent_widget,
                _("Updater Not Found"),
                _(
                    "The updater binary was not found at:\n{path}\n\nPlease update manually."
                ).format(path=updater_exe),
            )
            return

        app_name = os.environ.get("APP_NAME", "PlayForm")
        if sys.platform == "win32":
            app_exe = app_path / f"{app_name}.exe"
        else:
            app_exe = app_path / app_name

        args = [
            str(updater_exe),
            "--temp",
            temp_dir,
            "--zip",
            zip_name,
            "--install-dir",
            str(app_path),
            "--launch",
            str(app_exe),
        ]

        try:
            if sys.platform == "win32":
                subprocess.Popen(args, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                subprocess.Popen(args)
        except Exception as e:
            QMessageBox.critical(
                self._parent_widget,
                _("Update Error"),
                _("Failed to launch the updater:\n{error}").format(error=e),
            )
            return

        self._pending_temp_dir = None  # The updater owns the staged files now.
        if self._parent_widget is not None:
            self._parent_widget.close_application(confirm=False)
        else:
            QApplication.quit()

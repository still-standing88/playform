import shutil

from PySide6.QtWidgets import QApplication, QHBoxLayout, QMessageBox, QPushButton, QTabWidget, QVBoxLayout, QWidget

from .files import FilesTab
from .job import TranscriptionJob
from .results import ResultsDialog
from .settings import SettingsTab


class TranscriptionUI(QWidget):
    def __init__(self):
        super().__init__()
        self.thread = None
        self.progress_dialog = None
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.files = FilesTab()
        self.settings = SettingsTab()
        self.tabs.addTab(self.files, _("Files"))
        self.tabs.addTab(self.settings, _("Settings"))
        layout.addWidget(self.tabs)
        row = QHBoxLayout()
        row.addStretch()
        self.begin = QPushButton(_("Transcribe"))
        self.begin.setProperty("primary", True)
        self.begin.setEnabled(False)
        self.files.changed.connect(self._update_begin)
        self.begin.clicked.connect(self._start)
        self.view_results = QPushButton(_("View Results"))
        self.view_results.hide()
        self.view_results.clicked.connect(self._view_results)
        row.addWidget(self.view_results)
        row.addWidget(self.begin)
        layout.addLayout(row)
        QApplication.instance().aboutToQuit.connect(self.shutdown)

    def _update_begin(self):
        self.begin.setEnabled(bool(self.files.files.count()) and
                              (self.thread is None or not self.thread.isRunning()))

    def _view_results(self):
        self.progress_dialog.tabs.setCurrentIndex(2)
        self.progress_dialog.show()

    def _start(self):
        options = self.settings.options()
        if not options.model or not options.model.installed():
            self.tabs.setCurrentWidget(self.settings)
            self.settings.refresh()
            QMessageBox.information(self, _("Model required"), _("Download a transcription model and select it first."))
            return
        if not shutil.which(options.runtime):
            self.tabs.setCurrentWidget(self.settings)
            QMessageBox.information(self, _("Whisper required"), _("Download the runtime or select whisper-cli."))
            return
        from tools.ffmpeg_handler import FFmpegHandler
        ffmpeg, _probe = FFmpegHandler.get_ffmpeg_binary()
        if self.progress_dialog:
            self.progress_dialog.deleteLater()
            self.thread.deleteLater()
        self.thread = TranscriptionJob(self.files.paths(), options, ffmpeg, self)
        self.progress_dialog = ResultsDialog(self.thread, self)
        self.thread.finished.connect(self._update_begin)
        self.thread.finished.connect(self.view_results.show)
        self.view_results.hide()
        self.begin.setEnabled(False)
        self.progress_dialog.show()
        self.thread.start()

    def shutdown(self):
        if self.thread and self.thread.isRunning():
            self.thread.stop()
            self.thread.wait()

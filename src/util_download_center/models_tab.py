from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QPlainTextEdit, QProgressBar, QPushButton,
    QVBoxLayout, QWidget,
)

from tools.transcription.catalog import LANGUAGES, MODELS
from tools.transcription.downloads import ModelDownloadJob, can_download_runtime, find_runtime


class ModelsTab(QWidget):
    def __init__(self):
        super().__init__()
        self.job = None
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.language = QComboBox()
        self.language.addItem(_("All languages"), "")
        for code, name in sorted(LANGUAGES.items(), key=lambda pair: _(pair[1]).casefold()):
            self.language.addItem(_(name), code)
        form.addRow(_("&Language:"), self.language)
        layout.addLayout(form)
        self.models = QListWidget()
        self.models.setAccessibleName(_("Available transcription models"))
        self.description = QPlainTextEdit()
        self.description.setAccessibleName(_("Model specifications and languages"))
        self.description.setReadOnly(True)
        self.description.setTabChangesFocus(True)
        layout.addWidget(self.models)
        layout.addWidget(self.description)
        self.runtime = QCheckBox(_("Include the whisper.cpp CPU runtime"))
        self.runtime.setChecked(can_download_runtime() and not find_runtime())
        self.runtime.setVisible(self.runtime.isChecked())
        layout.addWidget(self.runtime)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        if not can_download_runtime() and not find_runtime():
            self.status.setText(_("Install whisper-cli and add it to PATH or select it in Transcription Settings."))
        layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setAccessibleName(_("Model download progress"))
        self.progress.hide()
        layout.addWidget(self.progress)
        row = QHBoxLayout()
        self.download = QPushButton(_("Download"))
        self.cancel = QPushButton(_("Cancel Download"))
        self.cancel.hide()
        row.addStretch()
        row.addWidget(self.cancel)
        row.addWidget(self.download)
        layout.addLayout(row)
        self.language.currentIndexChanged.connect(self._populate)
        self.models.currentRowChanged.connect(self._describe)
        self.models.itemChanged.connect(self._update_button)
        self.runtime.toggled.connect(self._update_button)
        self.download.clicked.connect(self._start)
        self.cancel.clicked.connect(self.cancel_download)
        QApplication.instance().aboutToQuit.connect(self._shutdown)
        self._populate()

    def _populate(self):
        self.models.clear()
        language = self.language.currentData()
        for model in MODELS:
            if language and language not in model.languages:
                continue
            label = f"{model.label} ({model.size / 1024**2:.1f} MiB)"
            installed = model.installed()
            item = QListWidgetItem(label + (_(" — downloaded") if installed else ""))
            item.setData(Qt.ItemDataRole.UserRole, model)
            if installed:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            else:
                item.setCheckState(Qt.CheckState.Unchecked)
            self.models.addItem(item)
        self.models.setCurrentRow(0)
        self._update_button()

    def _describe(self, row):
        item = self.models.item(row)
        self.description.setPlainText(item.data(Qt.ItemDataRole.UserRole).description() if item else "")

    def _selected(self):
        return [item.data(Qt.ItemDataRole.UserRole) for i in range(self.models.count())
                if (item := self.models.item(i)).checkState() == Qt.CheckState.Checked]

    def _update_button(self):
        self.download.setEnabled(not self.busy() and (self.runtime.isChecked() or bool(self._selected())))

    def busy(self):
        return self.job is not None and self.job.isRunning()

    def _start(self):
        self.job = ModelDownloadJob(self._selected(), self.runtime.isChecked(), self)
        self.job.message.connect(self.status.setText)
        self.job.progress.connect(self._progress)
        self.job.finished.connect(self._finished)
        self.download.setEnabled(False)
        self.progress.setRange(0, 0)
        self.progress.show()
        self.cancel.setEnabled(True)
        self.cancel.show()
        for control in (self.models, self.language, self.runtime):
            control.setEnabled(False)
        self.status.setText(_("Starting download..."))
        self.job.start()

    def _progress(self, name, received, total):
        self.progress.setRange(0, 100 if total else 0)
        if total:
            self.progress.setValue(min(100, received * 100 // total))
        self.status.setText(_("{name} — {size:.1f} MiB downloaded").format(
            name=name, size=received / 1024**2))

    def _finished(self):
        self.progress.hide()
        self.cancel.hide()
        for control in (self.models, self.language, self.runtime):
            control.setEnabled(True)
        if find_runtime():
            self.runtime.setChecked(False)
            self.runtime.hide()
        self.job.deleteLater()
        self.job = None
        self._populate()

    def cancel_download(self):
        if self.busy():
            self.job.requestInterruption()
            self.cancel.setEnabled(False)
            self.status.setText(_("Cancelling download..."))

    def _shutdown(self):
        if self.busy():
            self.cancel_download()
            self.job.wait()

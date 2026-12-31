from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QWidget,
)

from .catalog import MODELS
from .downloads import find_runtime
from .job import Settings


class SettingsTab(QWidget):
    def __init__(self):
        super().__init__()
        layout = QFormLayout(self)
        self.model = QComboBox()
        layout.addRow(_("&Model:"), self.model)
        manage = QPushButton(_("Download Models..."))
        manage.clicked.connect(self._manage)
        layout.addRow(manage)
        self.language = QComboBox()
        layout.addRow(_("&Spoken language:"), self.language)
        self.translate = QCheckBox(_("Translate speech to English"))
        self.timestamps = QCheckBox(_("Include segment timestamps"))
        self.colors = QCheckBox(_("Show confidence colors"))
        for option in (self.translate, self.timestamps, self.colors):
            layout.addRow(option)
        self.runtime = QLineEdit(find_runtime())
        self.runtime.setPlaceholderText(_("Select whisper-cli or download the runtime"))
        browse = QPushButton(_("Browse..."))
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.runtime)
        row.addWidget(browse)
        label = QLabel(_("Whisper &executable:"))
        label.setBuddy(self.runtime)
        layout.addRow(label, row)
        self.model.currentIndexChanged.connect(self._languages)
        self.refresh()

    def refresh(self):
        previous = self.model.currentData()
        self.model.clear()
        for model in MODELS:
            if model.installed():
                self.model.addItem(model.label, model)
                if model == previous:
                    self.model.setCurrentIndex(self.model.count() - 1)
        if not self.model.count():
            self.model.addItem(_("No models downloaded"))
        if not self.runtime.text():
            self.runtime.setText(find_runtime())

    def _languages(self):
        model = self.model.currentData()
        self.language.clear()
        self.language.addItem(_("Auto"), "auto")
        multilingual = bool(model and not model.english_only)
        self.language.setEnabled(multilingual)
        if multilingual:
            for code, name in sorted(model.languages.items(), key=lambda item: _(item[1]).casefold()):
                self.language.addItem(_(name), code)
        self.translate.setEnabled(multilingual and "turbo" not in model.id)
        if not self.translate.isEnabled():
            self.translate.setChecked(False)

    def _manage(self):
        from util_download_center import UtilityDownloadDialog
        dialog = UtilityDownloadDialog(parent=self)
        dialog.tabs.setCurrentWidget(dialog.models)
        dialog.exec()
        self.refresh()
        dialog.deleteLater()

    def _browse(self):
        path, _filter = QFileDialog.getOpenFileName(self, _("Select whisper-cli"))
        if path:
            self.runtime.setText(path)

    def options(self):
        return Settings(self.model.currentData(), self.runtime.text().strip(),
                        self.language.currentData(), self.timestamps.isChecked(),
                        self.colors.isChecked(), self.translate.isChecked())

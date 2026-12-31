import os

from gui_controls.tool_layout import scrollable_page

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTabWidget, QPushButton, QComboBox,
    QLabel, QMessageBox, QInputDialog, QApplication, QSystemTrayIcon
)

from tools.ffmpeg.batch_converter.source_tab import SourceTab
from tools.ffmpeg.batch_converter.convert_tab import ConvertTab
from tools.ffmpeg.batch_converter.processing_tab import ProcessingTab
from tools.ffmpeg.batch_converter.destination_tab import DestinationTab
from tools.ffmpeg.batch_converter.job import BatchConverterJob, resolve_files_from_entries
from gui_controls.job_progress_dialog import JobProgressDialog, NOTIFY_SYSTEM
from tools.ffmpeg.batch_converter import presets
from tools.ffmpeg.batch_converter.recipes.recipe_bar import RecipeBar
from utilities import signal_manager
from utilities.announcement_categories import AnnouncementCategory


def _announce(text):
    signal_manager.announce(text, AnnouncementCategory.TOOLS)


class BatchConverterUI(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job: BatchConverterJob | None = None
        self.progress_dialog: JobProgressDialog | None = None
        self._build_ui()
        self._reload_presets()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        preset_row = QHBoxLayout()
        preset_label = QLabel(_("Preset"))
        preset_row.addWidget(preset_label)
        self.preset_combo = QComboBox(self)
        self.preset_combo.setEditable(True)
        preset_label.setBuddy(self.preset_combo)
        self.preset_combo.lineEdit().setPlaceholderText(_("Choose a preset or enter a name to save one"))
        self.preset_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.preset_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        preset_row.addWidget(self.preset_combo, stretch=1)
        self.save_preset_button = QPushButton(_("Save"), self)
        self.delete_preset_button = QPushButton(_("Delete"), self)
        preset_row.addWidget(self.save_preset_button)
        preset_row.addWidget(self.delete_preset_button)
        layout.addLayout(preset_row)

        self.tabs = QTabWidget(self)
        self.source_tab = SourceTab(self)
        self.convert_tab = ConvertTab(self)
        self.processing_tab = ProcessingTab(self)
        self.destination_tab = DestinationTab(self)
        self.tabs.addTab(self.source_tab, _("Source"))
        self.tabs.addTab(scrollable_page(self.convert_tab), _("Convert"))
        self.tabs.addTab(self.processing_tab, _("Processing"))
        self.destination_page = scrollable_page(self.destination_tab)
        self.tabs.addTab(self.destination_page, _("Destination"))
        self.begin_button = QPushButton(self)
        self.begin_button.setProperty("primary", True)
        self.recipe_bar = RecipeBar(self)
        layout.addWidget(self.recipe_bar)
        layout.addWidget(self.tabs)

        button_row = QHBoxLayout()
        button_row.addStretch()
        button_row.addWidget(self.begin_button)
        layout.addLayout(button_row)

        self.begin_button.clicked.connect(self._on_begin)
        self.save_preset_button.clicked.connect(self._on_save_preset)
        self.delete_preset_button.clicked.connect(self._on_delete_preset)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_selected)
        self.preset_combo.currentTextChanged.connect(self._update_delete_button)

    def _update_delete_button(self, name):
        self.delete_preset_button.setEnabled(bool(name) and self.preset_combo.findText(name) >= 0)

    def _reload_presets(self):
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        self.preset_combo.addItems(presets.list_presets())
        self.preset_combo.setCurrentIndex(-1)
        self.preset_combo.blockSignals(False)
        self._update_delete_button("")

    def _on_preset_selected(self, index: int):
        name = self.preset_combo.itemText(index)
        if not name:
            return
        try:
            data = presets.load_preset(name)
        except OSError:
            return
        self.recipe_bar.detach()
        self.convert_tab.load_options(data.get("convert"))
        self.processing_tab.load_applied_effects(data.get("processing") or [])

    def _on_save_preset(self):
        name = self.preset_combo.currentText().strip()
        if not name:
            name, ok = QInputDialog.getText(self, _("Save Preset"), _("Preset name:"))
            if not ok or not name.strip():
                return
            name = name.strip()

        if name in presets.list_presets() and QMessageBox.question(
                self, _("Replace preset"), _("Replace the saved preset “{name}”?").format(name=name)
        ) != QMessageBox.StandardButton.Yes:
            return
        presets.save_preset(name, self.convert_tab.selected_options(), self.processing_tab.applied_effects())
        self._reload_presets()
        index = self.preset_combo.findText(name)
        if index >= 0 and not self.recipe_bar.active:
            self.preset_combo.setCurrentIndex(index)

    def _on_delete_preset(self):
        name = self.preset_combo.currentText().strip()
        if not name:
            return
        if QMessageBox.question(
                self, _("Delete preset"), _("Delete the saved preset “{name}”?").format(name=name)
        ) != QMessageBox.StandardButton.Yes:
            return
        presets.delete_preset(name)
        self._reload_presets()

    def _on_begin(self):
        if not self.source_tab.has_sources():
            self.tabs.setCurrentWidget(self.source_tab)
            self.source_tab.add_files_button.setFocus()
            QMessageBox.warning(self, _("No Sources"), _("Add at least one file or folder in the Source tab."))
            return

        destination_options = self.destination_tab.selected_options()
        if not destination_options["store_in_original_folder"] and not destination_options["target_folder"]:
            self.tabs.setCurrentWidget(self.destination_page)
            self.destination_tab.target_path_edit.setFocus()
            QMessageBox.warning(self, _("No Destination"), _("Choose a destination folder."))
            return

        entries = list(self.source_tab.iter_entries())
        convert_options = self.convert_tab.selected_options()
        processing_effects = self.processing_tab.applied_effects()

        if self.recipe_bar.active:
            prepared = self.recipe_bar.prepare(entries, convert_options, destination_options)
            if not prepared:
                return
            self.job, total_files = prepared
        else:
            self.job = BatchConverterJob(entries, convert_options, processing_effects, destination_options)
            total_files = len(resolve_files_from_entries(entries))
        self.job.overall_progress.connect(self._on_overall_progress)
        self.job.file_progress.connect(self._on_file_progress)
        self.job.file_completed.connect(self._on_file_completed)
        self.job.log_line.connect(self._on_log_line)
        self.job.finished_all.connect(self._on_finished)

        self.progress_dialog = JobProgressDialog(total_files, self, title=_("Batch Conversion Progress"))
        self.progress_dialog.cancel_requested.connect(self._on_cancel)
        self.progress_dialog.pause_toggled.connect(self._on_pause_toggled)

        self.recipe_bar.setEnabled(False)
        self.begin_button.setEnabled(False)
        self.job.start()
        self.progress_dialog.show()
        _announce(_("Batch conversion started"))

    def _on_cancel(self):
        if self.job:
            self.job.stop()

    def _on_pause_toggled(self, paused: bool):
        if not self.job:
            return
        if paused:
            self.job.pause()
        else:
            self.job.resume()

    def _on_overall_progress(self, current: int, total: int, filename: str):
        if self.progress_dialog:
            self.progress_dialog.set_overall_progress(current, total, filename)

    def _on_file_progress(self, text: str):
        if self.progress_dialog:
            self.progress_dialog.set_file_progress_detail(text)

    def _on_file_completed(self, path: str, success: bool, message: str):
        if self.progress_dialog:
            self.progress_dialog.append_file_result(message)
        if not success:
            _announce(
                _("Failed: {filename} — {message}").format(filename=os.path.basename(path), message=message)
            )

    def _on_log_line(self, line: str):
        if self.progress_dialog:
            self.progress_dialog.append_live_log(line)

    def _on_finished(self, completed: bool):
        self.recipe_bar.setEnabled(True)
        self.begin_button.setEnabled(True)
        if self.progress_dialog:
            self.progress_dialog.mark_finished(completed)
            if completed:
                self._notify_finished()

        _announce(
            _("Batch conversion finished") if completed else _("Batch conversion cancelled")
        )

    def _notify_finished(self):
        if not self.progress_dialog or self.progress_dialog.notify_preference() != NOTIFY_SYSTEM:
            return

        tray_icon = getattr(QApplication.instance(), "_tray_icon", None)
        if tray_icon is not None and hasattr(tray_icon, "showMessage"):
            tray_icon.showMessage(
                _("Batch Conversion Finished"),
                _("The batch conversion job has finished."),
                QSystemTrayIcon.MessageIcon.Information,
                5000,
            )

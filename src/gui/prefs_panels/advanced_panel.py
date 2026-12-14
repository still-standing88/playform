from PySide6.QtWidgets import (QWidget, QVBoxLayout, QFormLayout, QCheckBox,
                               QSpinBox, QTextEdit, QLineEdit, QPushButton,
                               QHBoxLayout, QFileDialog, QMessageBox, QGroupBox, QLabel,
                               QDialog, QDialogButtonBox, QListWidget, QListWidgetItem)
from PySide6.QtCore import Qt
from utilities.functions import is_valid_mpv_options

class AdvancedPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._utility_paths = {}
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)

        mpv_group = QGroupBox(_("MPV Settings"))
        mpv_group.setObjectName("mpvGroupBox")
        mpv_layout = QFormLayout(mpv_group)

        self.mpv_logging_check = QCheckBox(_("Enable MPV Logging"))
        self.mpv_logging_check.toggled.connect(self.toggle_mpv_logging_options)
        mpv_layout.addRow(_("MPV Logging:"), self.mpv_logging_check)

        self.debug_level_spin = QSpinBox()
        self.debug_level_spin.setRange(0, 2)
        mpv_layout.addRow(_("Debug Level:"), self.debug_level_spin)
        self.debug_level_row = mpv_layout.rowCount() - 1

        self.mpv_options_edit = QTextEdit()
        self.mpv_options_edit.setMaximumHeight(100)
        self.mpv_options_edit.setTabChangesFocus(True)

        original_focus_out = self.mpv_options_edit.focusOutEvent
        def custom_focus_out(e):
            self.validate_mpv_options()
            original_focus_out(e)
        self.mpv_options_edit.focusOutEvent = custom_focus_out

        mpv_layout.addRow(_("Extra MPV Options:"), self.mpv_options_edit)

        layout.addWidget(mpv_group)

        ytdlp_group = QGroupBox(_("yt-dlp Settings"))
        self.ytdlp_layout = QFormLayout(ytdlp_group)

        cookies_row = QHBoxLayout()
        self.cookies_edit = QLineEdit()
        self.cookies_edit.setAccessibleName(_("YouTube Cookies File"))
        cookies_btn = QPushButton(_("Browse"))
        cookies_btn.clicked.connect(self.browse_cookies_file)
        cookies_row.addWidget(self.cookies_edit)
        cookies_row.addWidget(cookies_btn)
        cookies_label = QLabel(_("YouTube Cookies File:"))
        cookies_label.setBuddy(self.cookies_edit)
        self.ytdlp_layout.addRow(cookies_label, cookies_row)

        self.ytdlp_logging_check = QCheckBox(_("Enable yt-dlp Logging"))
        self.ytdlp_logging_check.toggled.connect(self.toggle_ytdlp_logging_options)
        self.ytdlp_layout.addRow(_("yt-dlp Logging:"), self.ytdlp_logging_check)

        self.ytdlp_verbose_check = QCheckBox(_("Enable Verbose Output"))
        self.ytdlp_layout.addRow(_("Verbose Output:"), self.ytdlp_verbose_check)
        self.ytdlp_verbose_row = self.ytdlp_layout.rowCount() - 1

        layout.addWidget(ytdlp_group)
        paths_btn = QPushButton(_("Utility Paths..."))
        paths_btn.clicked.connect(self.open_utility_paths)
        layout.addWidget(paths_btn)
        layout.addStretch()

    def toggle_mpv_logging_options(self, checked):
        mpv_group = self.findChild(QGroupBox, "mpvGroupBox")
        if mpv_group:
            mpv_layout = mpv_group.findChild(QFormLayout)
            if mpv_layout:
                label_item = mpv_layout.itemAt(self.debug_level_row, QFormLayout.ItemRole.LabelRole)
                field_item = mpv_layout.itemAt(self.debug_level_row, QFormLayout.ItemRole.FieldRole)
                if label_item and label_item.widget():
                    label_item.widget().setVisible(checked)
                if field_item and field_item.widget():
                    field_item.widget().setVisible(checked)

    def toggle_ytdlp_logging_options(self, checked):
        label_item = self.ytdlp_layout.itemAt(self.ytdlp_verbose_row, QFormLayout.ItemRole.LabelRole)
        field_item = self.ytdlp_layout.itemAt(self.ytdlp_verbose_row, QFormLayout.ItemRole.FieldRole)
        if label_item and label_item.widget():
            label_item.widget().setVisible(checked)
        if field_item and field_item.widget():
            field_item.widget().setVisible(checked)

    def validate_mpv_options(self):
        text = self.mpv_options_edit.toPlainText().strip()
        if text and not is_valid_mpv_options(text):
            QMessageBox.warning(self, _("Invalid MPV Options"),
                              _("The MPV options are not valid. Please check the syntax."))
            self.mpv_options_edit.setFocus()
            return False
        return True

    def browse_cookies_file(self):
        path, _selected_filter = QFileDialog.getOpenFileName(
            self, _("Select Cookies File"), self.cookies_edit.text(),
            _("Text Files (*.txt);;All Files (*)")
        )
        if path:
            self.cookies_edit.setText(path)

    def open_utility_paths(self):
        dialog = UtilityPathsDialog(self._utility_paths, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._utility_paths = dialog.paths

    def load_settings(self, prefs):
        self.mpv_logging_check.setChecked(prefs["mpv_logging"])
        self.debug_level_spin.setValue(prefs["debug_level"])
        self.mpv_options_edit.setPlainText(prefs["mpv_extra_options"])

        self.cookies_edit.setText(prefs.get("youtube_cookies", ""))
        self._utility_paths = {key: prefs.get(key, "") for key in UtilityPathsDialog.PATH_KEYS}

        self.ytdlp_logging_check.setChecked(prefs["yt-dlp_logging"])
        self.ytdlp_verbose_check.setChecked(prefs["yt-dlp_verbose_output"])

        self.toggle_mpv_logging_options(prefs["mpv_logging"])
        self.toggle_ytdlp_logging_options(prefs["yt-dlp_logging"])

    def save_settings(self, prefs):
        prefs["mpv_logging"] = self.mpv_logging_check.isChecked()
        prefs["debug_level"] = self.debug_level_spin.value()
        prefs["mpv_extra_options"] = self.mpv_options_edit.toPlainText().strip()
        prefs["youtube_cookies"] = self.cookies_edit.text().strip()
        for key, value in self._utility_paths.items():
            if value != prefs.get(key):
                prefs[key.replace("_path", "_binary")] = ""
            prefs[key] = value
        prefs["yt-dlp_logging"] = self.ytdlp_logging_check.isChecked()
        prefs["yt-dlp_verbose_output"] = self.ytdlp_verbose_check.isChecked()


class UtilityPathsDialog(QDialog):
    PATH_KEYS = ("ffmpeg_path", "deno_path", "yt-dlp_path", "mediacap_path")

    def __init__(self, paths, parent=None):
        super().__init__(parent)
        self.paths = paths.copy()
        self.setWindowTitle(_("Utility Paths"))
        self.resize(540, 240)

        layout = QFormLayout(self)
        self.path_list = QListWidget()
        self.path_list.setAccessibleName(_("Utility"))
        for key, label in zip(self.PATH_KEYS, (_("FFmpeg"), _("Deno"), _("yt-dlp"), _("MediaCap"))):
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.path_list.addItem(item)
        layout.addRow(_("Utility:"), self.path_list)

        path_row = QHBoxLayout()
        self.path_value_edit = QLineEdit()
        self.path_value_edit.setAccessibleName(_("Utility path"))
        self.path_value_edit.textEdited.connect(self._path_edited)
        browse_btn = QPushButton(_("Browse"))
        browse_btn.clicked.connect(self.browse_selected_path)
        self.path_check_btn = QPushButton(_("Check"))
        self.path_check_btn.clicked.connect(self.check_selected_path)
        path_row.addWidget(self.path_value_edit)
        path_row.addWidget(browse_btn)
        path_row.addWidget(self.path_check_btn)
        path_label = QLabel(_("Path:"))
        path_label.setBuddy(self.path_value_edit)
        layout.addRow(path_label, path_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

        self.path_list.currentItemChanged.connect(self._on_path_selection_changed)
        self.path_list.setCurrentRow(0)

    def _selected_path_key(self):
        item = self.path_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _on_path_selection_changed(self, current, previous):
        key = self._selected_path_key()
        self.path_value_edit.setText(self.paths.get(key, ""))
        self.path_check_btn.setVisible(key in ("deno_path", "mediacap_path"))

    def _path_edited(self, path):
        key = self._selected_path_key()
        if key is not None:
            self.paths[key] = path.strip()

    def browse_selected_path(self):
        path = QFileDialog.getExistingDirectory(self, _("Select Directory"), self.path_value_edit.text())
        if path:
            self.path_value_edit.setText(path)
            self._path_edited(path)

    def check_selected_path(self):
        from utilities.cli_binaries import check_deno, check_mediacap
        from player.util.utilities import show_binary_check_result
        from app_config import prefs

        key = self._selected_path_key()
        check = {"deno_path": check_deno, "mediacap_path": check_mediacap}.get(key)
        if check is None:
            return
        values = prefs.prefs | self.paths
        values.pop(key.replace("_path", "_binary"), None)
        show_binary_check_result(self, check(values))

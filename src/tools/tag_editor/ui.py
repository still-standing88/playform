import os
import music_tag
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QLineEdit,
    QFileDialog, QListWidget, QGridLayout, QMessageBox, QTextEdit
)
from utilities import signal_manager
from utilities.announcement_categories import AnnouncementCategory


def _announce(text):
    signal_manager.announce(text, AnnouncementCategory.TOOLS)

class TagEditorUI(QWidget):
    def __init__(self):
        super().__init__()
        self.opened_files = {}
        self.current_file = None
        self.current_path = None
        self.dirty_flags = {}
        self.updating_ui = False

        self.main_layout = QHBoxLayout(self)

        left_panel = QVBoxLayout()
        self.file_list = QListWidget()
        self.file_list.setAccessibleName(_("Audio files"))
        self.file_list.currentItemChanged.connect(self.display_tags)
        left_panel.addWidget(self.file_list)

        button_layout = QHBoxLayout()
        self.add_button = QPushButton(_("Add files…"))
        self.add_button.clicked.connect(self.add_files)
        self.remove_button = QPushButton(_("Remove"))
        self.remove_button.clicked.connect(self.remove_file)
        button_layout.addWidget(self.add_button)
        button_layout.addWidget(self.remove_button)
        left_panel.addLayout(button_layout)

        self.save_button = QPushButton(_("Save Current File"))
        self.save_button.setProperty("primary", True)
        self.save_button.setEnabled(False)
        self.save_button.clicked.connect(self.save_current)
        self.save_all_button = QPushButton(_("Save All Files"))
        self.save_all_button.setEnabled(False)
        self.save_all_button.clicked.connect(self.save_all)
        left_panel.addWidget(self.save_button)
        left_panel.addWidget(self.save_all_button)

        right_panel = QVBoxLayout()
        self.grid_layout = QGridLayout()
        self.tag_widgets = {}
        
        tags_to_display = [
            ('tracktitle', _("Track title")),
            ('artist', _("Artist")),
            ('album', _("Album")),
            ('albumartist', _("Album artist")),
            ('composer', _("Composer")),
            ('tracknumber', _("Track number")),
            ('totaltracks', _("Total tracks")),
            ('discnumber', _("Disc number")),
            ('totaldiscs', _("Total discs")),
            ('genre', _("Genre")),
            ('year', _("Year")),
            ('comment', _("Comment")),
        ]

        row = 0
        for tag, display_name in tags_to_display:
            label = QLabel(f"{display_name}:")
            edit = QLineEdit()
            edit.setAccessibleName(_("{tag} tag editor").format(tag=display_name))
            label.setBuddy(edit)
            self.grid_layout.addWidget(label, row, 0)
            self.grid_layout.addWidget(edit, row, 1)
            self.tag_widgets[tag] = edit
            edit.textChanged.connect(self.update_tag_data)
            row += 1

        self.lyrics_edit = QTextEdit()
        self.lyrics_edit.setTabChangesFocus(True)
        self.lyrics_edit.setAccessibleName(_("Lyrics tag editor"))
        lyrics_label = QLabel(_("Lyrics:"))
        # The box is the only row that grows, so a default-aligned label ends up
        # centred against a 275px field instead of beside its first line.
        lyrics_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.grid_layout.addWidget(lyrics_label, row, 0)
        self.grid_layout.addWidget(self.lyrics_edit, row, 1)
        self.tag_widgets['lyrics'] = self.lyrics_edit
        self.lyrics_edit.textChanged.connect(self.update_tag_data)

        right_panel.addLayout(self.grid_layout)
        self.grid_layout.setRowStretch(row, 1)

        self.main_layout.addLayout(left_panel, 1)
        self.main_layout.addLayout(right_panel, 2)
        self.update_buttons_state()

    def add_files(self):
        files, selected_filter = QFileDialog.getOpenFileNames(self, _("Select Audio Files"),
            filter=_("Audio Files (*.mp3 *.flac *.m4a *.aac *.aiff *.dsf *.ogg *.opus *.wav *.wv)"))
        for file_path in files:
            if file_path not in self.opened_files:
                try:
                    self.opened_files[file_path] = music_tag.load_file(file_path)
                    self.dirty_flags[file_path] = False
                    self.file_list.addItem(os.path.basename(file_path))
                except Exception as e:
                    QMessageBox.warning(self, _("Error"), _("Could not load {file}: {error}").format(file=file_path, error=e))
        self.update_buttons_state()
        if files:
            _announce(
                _("Loaded {count} file(s) for tag editing").format(count=len(files))
            )

    def remove_file(self):
        current_item = self.file_list.currentItem()
        if current_item:
            file_path_to_remove = self.get_path_from_item(current_item)
            if file_path_to_remove in self.opened_files:
                del self.opened_files[file_path_to_remove]
            if file_path_to_remove in self.dirty_flags:
                del self.dirty_flags[file_path_to_remove]
            self.file_list.takeItem(self.file_list.row(current_item))
            self.clear_display()
        self.update_buttons_state()

    def get_path_from_item(self, item):
        if not item:
            return None
        filename = item.text()
        for path, file_obj in self.opened_files.items():
            if os.path.basename(path) == filename:
                return path
        return None

    def display_tags(self, current_item, previous_item):
        if not current_item:
            self.clear_display()
            return
            
        file_path = self.get_path_from_item(current_item)
        if file_path:
            self.current_path = file_path
            self.current_file = self.opened_files[file_path]
            self.updating_ui = True
            for tag, widget in self.tag_widgets.items():
                if self.current_file.get(tag):
                    value = self.current_file[tag].value
                    if isinstance(widget, QLineEdit):
                        widget.setText(str(value))
                    elif isinstance(widget, QTextEdit):
                        widget.setPlainText(str(value))
                else:
                    if isinstance(widget, QLineEdit):
                        widget.clear()
                    elif isinstance(widget, QTextEdit):
                        widget.clear()
            self.updating_ui = False
            self.update_buttons_state()

    def clear_display(self):
        self.current_file = None
        self.current_path = None
        self.updating_ui = True
        for widget in self.tag_widgets.values():
            if isinstance(widget, QLineEdit):
                widget.clear()
            elif isinstance(widget, QTextEdit):
                widget.clear()
        self.updating_ui = False
        self.update_buttons_state()
    
    def update_tag_data(self):
        if not self.current_file or self.updating_ui:
            return

        sender = self.sender()
        for tag, widget in self.tag_widgets.items():
            if widget is sender:
                if isinstance(widget, QLineEdit):
                    self.current_file[tag] = widget.text()
                elif isinstance(widget, QTextEdit):
                    self.current_file[tag] = widget.toPlainText()
                if self.current_path:
                    self.dirty_flags[self.current_path] = True
                break

    def save_current(self):
        if not self.current_file or not self.current_path:
            return
        if not self.dirty_flags.get(self.current_path, False):
            QMessageBox.information(self, _("Info"), _("No changes to save."))
            return
        try:
            self.current_file.save()
            self.dirty_flags[self.current_path] = False
            QMessageBox.information(self, _("Success"), _("Tags saved successfully."))
            _announce(
                _("Tags saved for {filename}").format(filename=os.path.basename(self.current_path))
            )
        except Exception as e:
            QMessageBox.critical(self, _("Error"), _("Failed to save tags: {error}").format(error=e))
            _announce(_("Failed to save tags"))

    def save_all(self):
        try:
            to_save = [p for p, d in self.dirty_flags.items() if d and p in self.opened_files]
            if not to_save:
                QMessageBox.information(self, _("Info"), _("No changes to save."))
                return
            for p in to_save:
                self.opened_files[p].save()
                self.dirty_flags[p] = False
            if len(to_save) == 1:
                QMessageBox.information(self, _("Success"), _("1 file saved."))
            else:
                QMessageBox.information(self, _("Success"), _("{count} files saved.").format(count=len(to_save)))
            _announce(
                _("Tags saved for {count} file(s)").format(count=len(to_save))
            )
        except Exception as e:
            QMessageBox.critical(self, _("Error"), _("An error occurred while saving all files: {error}").format(error=e))
            _announce(_("Failed to save tags"))

    def update_buttons_state(self):
        has_files = self.file_list.count() > 0
        self.remove_button.setEnabled(self.file_list.currentItem() is not None)
        self.save_all_button.setEnabled(has_files)
        self.save_button.setEnabled(self.current_file is not None)

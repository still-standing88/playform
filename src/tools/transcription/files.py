import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QListWidget, QPushButton, QWidget

from utilities.formats import media_extensions


class FilesTab(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        layout = QHBoxLayout(self)
        self.files = QListWidget()
        self.files.setAccessibleName(_("Files to transcribe"))
        self.files.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.files.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        layout.addWidget(self.files)
        add = QAction(_("Add Files..."), self.files)
        add.triggered.connect(self._pick)
        self.files.addAction(add)
        remove = QAction(_("Remove Selected Files"), self.files)
        remove.setShortcut(QKeySequence.StandardKey.Delete)
        remove.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        remove.triggered.connect(self._remove)
        self.files.addAction(remove)
        self.files.itemSelectionChanged.connect(lambda: remove.setEnabled(bool(self.files.selectedItems())))
        remove.setEnabled(False)
        button = QPushButton(add.text())
        button.clicked.connect(self._pick)
        layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignTop)

    def paths(self):
        return [self.files.item(i).text() for i in range(self.files.count())]

    def add_files(self, paths):
        existing = {os.path.normcase(p) for p in self.paths()}
        for path in paths:
            path = os.path.abspath(path)
            key = os.path.normcase(path)
            if key not in existing:
                self.files.addItem(path)
                existing.add(key)
        self.changed.emit()

    def _pick(self):
        patterns = " ".join("*" + ext for ext in sorted(media_extensions))
        paths, _filter = QFileDialog.getOpenFileNames(
            self, _("Add audio or video"), "", _("Audio and video ({patterns})").format(patterns=patterns))
        self.add_files(paths)

    def _remove(self):
        for item in self.files.selectedItems():
            self.files.takeItem(self.files.row(item))
        self.changed.emit()

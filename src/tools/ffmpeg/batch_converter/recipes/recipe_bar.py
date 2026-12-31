"""The host's Processing list remains the authority for the actual run."""
from copy import deepcopy
from uuid import uuid4

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLabel, QPushButton, QComboBox, QMenu, QMessageBox, QFileDialog,
)
from tools.ffmpeg_handler import FFmpegHandler
from .compiler import compile_recipe
from .editor_dialog import RecipeEditor
from .job_adapter import RecipeJob
from .preflight_dialog import confirm_run
from .repository import Repository, export_file, import_file
from .schema import capture, step
from .validation import validate


RECIPE_STEP_ROLE = Qt.ItemDataRole.UserRole + 2


def binaries():
    ff, probe = FFmpegHandler.get_ffmpeg_binary()
    if not ff:
        raise ValueError(_("Configure FFmpeg before using recipes."))
    return str(ff), str(probe or "ffprobe")


class RecipeBar(QWidget):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.repo = Repository()
        self.active = None
        self.previous = None
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        label = QLabel(_("Recipe"))
        row.addWidget(label)
        self.combo = QComboBox()
        label.setBuddy(self.combo)
        self.combo.setAccessibleDescription(_("Select a recipe to review its steps before applying it."))
        self.combo.setMinimumContentsLength(8)
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        row.addWidget(self.combo, 1)
        self.combo.activated.connect(lambda i: self.guard(self.choose))
        self.edit_button = QPushButton()
        self.edit_button.setToolTip(_("Open the current effects in the recipe editor."))
        self.edit_button.clicked.connect(lambda: self.guard(lambda: self.edit(self.current())))
        row.addWidget(self.edit_button)
        self.preview_button = QPushButton(_("Preview…"))
        self.preview_button.clicked.connect(lambda: self.guard(lambda: self.listen(self, self.current())))
        row.addWidget(self.preview_button)
        host.source_tab.tree.paths_changed.connect(self._update_preview)
        self._update_preview()
        more = QPushButton(_("More"))
        more.setAccessibleName(_("More recipe actions"))
        menu = QMenu(more)
        for label, action in (
                (_("Start with a blank recipe…"), lambda: self.edit(capture(_("New recipe"), []))),
                (_("Create from current effects…"), lambda: self.edit(self.capture())),
                (_("Duplicate recipe…"), self.duplicate),
                (_("Import recipe…"), self.read), (_("Export recipe…"), self.write)):
            action_item = menu.addAction(label)
            action_item.triggered.connect(lambda checked=False, fn=action: self.guard(fn))
        self.delete_action = menu.addAction(_("Delete saved recipe…"), lambda: self.guard(self.delete))
        menu.addSeparator()
        self.restore_action = menu.addAction(_("Turn off and restore previous settings"), lambda: self.guard(self.restore))
        more.setMenu(menu)
        row.addWidget(more)
        self.reload()

    def _update_preview(self):
        available = self.host.source_tab.has_sources()
        self.preview_button.setEnabled(available)
        self.preview_button.setToolTip(_("Compare the first 15 seconds with and without effects.")
                                       if available else _("Add a file or folder to preview the effects."))

    def guard(self, fn):
        try:
            fn()
        except Exception as error:
            QMessageBox.warning(self, _("Recipe"), str(error))
            self.reload()

    def reload(self):
        self.combo.clear()
        self.combo.addItem(_("No recipe"))
        self.edit_button.setText(_("Edit recipe…") if self.active else _("Create recipe…"))
        self.restore_action.setEnabled(self.previous is not None)
        self.host.begin_button.setText(_("Review batch…") if self.active else _("Start conversion"))
        names = self.repo.names()
        self.delete_action.setEnabled(bool(names))
        for name in names:
            self.combo.addItem(name, name)
        if self.active:
            self.combo.insertItem(1, _("In use: {name}").format(name=self.active["name"]))
            self.combo.setCurrentIndex(1)

    def capture(self):
        return capture(_("New recipe"), self.host.processing_tab.applied_effects())

    def current(self):
        if not self.active:
            return self.capture()
        data = deepcopy(self.active)
        if data.get("convert") is not None:
            data["convert"] = self.host.convert_tab.selected_options()
        # Preserve disabled steps and notes when rows move. Identity lives on
        # the QListWidgetItem, so duplicate effects remain distinguishable.
        by_id = {s["id"]: s for s in data["steps"] if s["enabled"]}
        widget = self.host.processing_tab.applied_list
        rows = []
        for i, (key, values) in enumerate(self.host.processing_tab.applied_effects()):
            old = by_id.get(widget.item(i).data(RECIPE_STEP_ROLE))
            if old is None:
                old = step(key, values)
                if not widget.item(i).data(RECIPE_STEP_ROLE):
                    widget.item(i).setData(RECIPE_STEP_ROLE, old["id"])
            old["params"] = values
            old["id"] = widget.item(i).data(RECIPE_STEP_ROLE)
            rows.append(old)
        for i, item in enumerate(data["steps"]):
            if not item["enabled"]:
                rows.insert(i, item)
        data["steps"] = rows
        return data

    def choose(self):
        if self.combo.currentIndex() == 0:
            self.restore()
        elif self.combo.currentData():
            self.edit(self.repo.load(self.combo.currentData()))
        else:
            self.edit(self.current())
        self.reload()

    def edit(self, data):
        dialog = RecipeEditor(self, data, self.host.convert_tab.selected_options(), self.save, self.listen,
                              can_preview=self.host.source_tab.has_sources())
        if dialog.exec():
            self.apply(dialog.data)
        dialog.deleteLater()

    def apply(self, data):
        chain = validate(data)
        if self.previous is None:
            self.previous = (self.host.processing_tab.applied_effects(), self.host.convert_tab.selected_options())
        if data.get("convert") is not None:
            self.host.convert_tab.load_options(data["convert"])
        self.host.processing_tab.load_applied_effects(chain)
        enabled = (s for s in data["steps"] if s["enabled"])
        for i, item in enumerate(enabled):
            self.host.processing_tab.applied_list.item(i).setData(RECIPE_STEP_ROLE, item["id"])
        self.host.preset_combo.setCurrentIndex(-1)
        self.active = data
        self.reload()
        self.host.tabs.setCurrentWidget(self.host.processing_tab)

    def restore(self):
        if self.previous is not None:
            if QMessageBox.question(self, _("Turn off recipe"),
                                    _("Turn off this recipe and restore the previous effects and output format?")) != QMessageBox.Yes:
                self.reload()
                return
            chain, convert = self.previous
            self.host.processing_tab.load_applied_effects(chain)
            self.host.convert_tab.load_options(convert)
        self.detach()

    def detach(self):
        self.active = self.previous = None
        self.reload()

    def save(self, data):
        replace = data["name"] in self.repo.names()
        if replace and QMessageBox.question(self, _("Replace recipe"), _("Replace the saved recipe “{name}”?").format(name=data["name"])) != QMessageBox.Yes:
            return None
        return self.repo.save(data, replace=replace)

    def duplicate(self):
        data = self.current()
        data.update(id=uuid4().hex, name=_("Copy of ") + data["name"])
        self.edit(data)

    def read(self):
        path, unused = QFileDialog.getOpenFileName(self, _("Import recipe"), "", "*.json")
        if path:
            data = import_file(path)
            if any(item["effect"] == "convolution_reverb" for item in data["steps"]):
                QMessageBox.information(self, _("Relink audio"), _("Edit each convolution step to choose its impulse response."))
            self.edit(data)

    def write(self):
        path, unused = QFileDialog.getSaveFileName(self, _("Export as a new file"), "recipe.json", "*.json",
                                                   options=QFileDialog.Option.DontConfirmOverwrite)
        if path:
            export_file(path, self.current())

    def delete(self):
        from PySide6.QtWidgets import QInputDialog
        names = self.repo.names()
        if not names:
            raise ValueError(_("No saved recipes."))
        name, ok = QInputDialog.getItem(self, _("Delete recipe"), _("Recipe"), names, 0, False)
        if ok and QMessageBox.question(self, _("Delete recipe"), _("Delete the saved recipe “{name}”?").format(name=name)) == QMessageBox.Yes:
            self.repo.delete(name)
            self.reload()

    def listen(self, parent, data):
        from .preview import preview
        plan = compile_recipe(data, data.get("convert") or self.host.convert_tab.selected_options())
        preview(parent, list(self.host.source_tab.iter_entries()), plan, binaries())

    def prepare(self, entries, convert, dest):
        try:
            plan = compile_recipe(self.current(), convert)
            tools = binaries()
            files = confirm_run(self, entries, convert, dest, plan, tools)
            if files:
                return RecipeJob(files, plan, dest, tools), len(files)
        except Exception as error:
            QMessageBox.warning(self, _("Cannot start recipe"), str(error))

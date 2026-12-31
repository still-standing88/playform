from copy import deepcopy
from uuid import uuid4

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QLabel, QPlainTextEdit, QLineEdit, QComboBox, QGroupBox, QMenu,
    QWidget, QFormLayout, QHBoxLayout,
    QInputDialog, QMessageBox, QPushButton, QVBoxLayout,
)
from utilities.parameter_labels import parameter_summary
from gui_controls.tool_layout import ToolList, scrollable_page
from gui_controls.effect_dialogs import EffectEditDialog
from media_core.ffmpeg.effects_catalog import EFFECTS, EFFECTS_BY_ID
from .compiler import CHANGES_TIME, compile_recipe
from .schema import step
from .validation import validate


class RecipeEditor(QDialog):
    """Changes remain private until Apply or Save and apply."""

    def __init__(self, parent, data, convert, save, preview, *, can_preview=True):
        super().__init__(parent)
        self.setWindowTitle(_("Edit recipe"))
        self.resize(680, 580)
        self.data = deepcopy(data)
        self.convert = convert
        self.save = save
        self.preview = preview
        self.history = []
        layout = QVBoxLayout(self)
        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(scrollable_page(content), 1)

        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        body.addLayout(form)
        self.name = QLineEdit(data["name"])
        self.name.setMaxLength(120)
        self.name.selectAll()
        self.description = QLineEdit(data["description"])
        self.description.setMaxLength(2000)
        self.description.setPlaceholderText(_("Optional"))
        form.addRow(_("Recipe &name"), self.name)
        form.addRow(_("&Description"), self.description)
        self.output = QComboBox()
        self.output.addItem(_("Keep the format selected in Convert"), None)
        if data.get("convert") is not None:
            self.output.addItem(_("Saved format: ") + self.format_name(data["convert"]), data["convert"])
            self.output.setCurrentIndex(1)
        self.output.addItem(_("Include current format: ") + self.format_name(convert), convert)
        form.addRow(_("Output &format"), self.output)

        effects = QGroupBox(_("Add an effect"))
        controls = QVBoxLayout(effects)
        body.addWidget(effects)
        search = QHBoxLayout()
        controls.addLayout(search)
        self.category = QComboBox()
        self.category.setAccessibleName(_("Effect category"))
        self.category.addItem(_("All categories"))
        for category in sorted({e.category for e in EFFECTS}, key=_):
            self.category.addItem(_(category), category)
        self.find = QLineEdit()
        self.find.setClearButtonEnabled(True)
        self.find.setPlaceholderText(_("Search effects"))
        self.find.setAccessibleName(_("Search effects"))
        search.addWidget(self.category)
        search.addWidget(self.find, 1)
        self.category.currentIndexChanged.connect(self.populate)
        self.find.textChanged.connect(self.populate)
        catalog = QHBoxLayout()
        controls.addLayout(catalog)
        self.picker = QComboBox()
        for combo in (self.output, self.picker):
            combo.setMinimumContentsLength(10)
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.picker.currentIndexChanged.connect(self._update_add_button)
        self.picker.setAccessibleName(_("Matching edits and filters"))
        catalog.addWidget(self.picker, 1)
        self.add_button = self.button(catalog, _("&Add step…"), self.add)
        self.populate()
        steps_box = QGroupBox(_("Processing order"))
        steps_layout = QVBoxLayout(steps_box)
        body.addWidget(steps_box, 1)
        self.listing = ToolList()
        self.listing.setAccessibleName(_("Recipe steps"))
        self.listing.setAccessibleDescription(_("Press Enter to edit a step that has settings."))
        self.listing.setWordWrap(True)
        self.listing.setAlternatingRowColors(True)
        self.listing.itemActivated.connect(lambda item: self.edit())
        self.listing.currentRowChanged.connect(self.update_actions)
        steps_layout.addWidget(self.listing, 1)
        row = QHBoxLayout()
        steps_layout.addLayout(row)
        self.edit_button = self.button(row, _("Edit…"), self.edit)
        self.toggle_button = self.button(row, _("Disable"), self.toggle)
        self.up = self.button(row, _("Move up"), lambda: self.move(-1))
        self.down = self.button(row, _("Move down"), lambda: self.move(1))
        self.remove_button = self.button(row, _("Remove"), self.remove)
        self.more = QPushButton(_("More"))
        self.more.setAutoDefault(False)
        self.more.setAccessibleName(_("More step actions"))
        self.menu = QMenu(self.more)
        self.note_action = self.menu.addAction(_("Edit note…"), self.note)
        self.duplicate_action = self.menu.addAction(_("Duplicate"), self.duplicate)
        self.menu.addSeparator()
        self.clear_action = self.menu.addAction(_("Clear all steps"), self.clear_steps)
        self.more.setMenu(self.menu)
        row.addWidget(self.more)
        row.addStretch()

        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        summary = QHBoxLayout()
        summary.addWidget(self.status, 1)
        self.undo_button = self.button(summary, _("Undo"), self.undo)
        self.undo_button.setAccessibleName(_("Undo last step change"))
        self.button(summary, _("Details…"), self.details)
        body.addLayout(summary)
        row = QHBoxLayout()
        layout.addLayout(row)
        preview_button = self.button(row, _("Preview…"), lambda: self.finish("preview"))
        preview_button.setEnabled(can_preview)
        if not can_preview:
            preview_button.setToolTip(_("Add a file or folder on the Source tab to preview effects."))
        row.addStretch()
        self.apply_button = self.button(row, _("Apply once"), lambda: self.finish("apply"))
        self.save_button = self.button(row, _("Save and apply"), lambda: self.finish("save"))
        self.save_button.setProperty("primary", True)
        self.button(row, _("Cancel"), self.reject)
        self.output.currentIndexChanged.connect(self.check)
        self.name.textChanged.connect(self.check)
        self.refresh(0, focus=False)

    def draft(self):
        return dict(self.data, name=self.name.text().strip(), description=self.description.text(),
                    convert=self.output.currentData())

    def check(self):
        data = self.draft()
        try:
            chain = validate(data)
        except ValueError as error:
            self.status.setText(str(error) if data["name"] else _("Enter a recipe name."))
            self.apply_button.setEnabled(False)
            self.save_button.setEnabled(False)
            return
        self.apply_button.setEnabled(True)
        self.save_button.setEnabled(True)
        state = data["convert"] or self.convert
        if not self.steps:
            message = _("Choose an effect above to add the first step.")
        elif not chain:
            message = _("All steps are disabled. No effects will be applied.")
        else:
            message = _("Enabled steps: {count}    Output: {format}").format(
                count=len(chain), format=self.format_name(state))
        if state["mode"] == "video" and any(key in CHANGES_TIME for key, _values in chain):
            message += " — " + _("Audio length may change. Video timing stays unchanged.")
        self.status.setText(message)

    def details(self):
        data = self.draft()
        try:
            plan = compile_recipe(data, data["convert"] or self.convert)
        except ValueError as error:
            QMessageBox.warning(self, _("Check recipe"), str(error))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(_("Processing and output details"))
        layout = QVBoxLayout(dialog)
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setAccessibleName(dialog.windowTitle())
        details.setPlainText("\n".join([self.status.text(), *plan.describe(), "",
                                        *(f"{k} = {v}" for k, v in plan.options)]))
        layout.addWidget(details)
        self.button(layout, _("Close"), dialog.accept)
        dialog.resize(540, 340)
        dialog.exec()
        dialog.deleteLater()

    @staticmethod
    def format_name(state):
        return state.get("format_label") or state.get("format_id", "").upper()

    @property
    def steps(self):
        return self.data["steps"]

    def button(self, layout, text, action):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(lambda checked=False: action())
        layout.addWidget(button)
        return button

    def populate(self):
        self.picker.clear()
        text = self.find.text().strip().casefold()
        for effect in EFFECTS:
            if self.category.currentIndex() and effect.category != self.category.currentData():
                continue
            label = f"{_(effect.category)} — {_(effect.label)}"
            if text in f"{label} {effect.category} {effect.label} {effect.id}".casefold():
                self.picker.addItem(label, effect.id)
        available = bool(self.picker.count())
        if not available:
            self.picker.addItem(_("No matching effects"))
        self.picker.setEnabled(available)
        self.add_button.setEnabled(available)

    def _update_add_button(self):
        effect = EFFECTS_BY_ID.get(self.picker.currentData())
        self.add_button.setText(_("&Add step…") if effect and effect.params else _("&Add step"))

    def update_actions(self, index):
        selected = 0 <= index < len(self.steps)
        enabled = selected and self.steps[index]["enabled"]
        self.toggle_button.setText(_("Disable") if enabled or not selected else _("Enable"))
        for action in (self.toggle_button, self.remove_button, self.note_action, self.duplicate_action):
            action.setEnabled(selected)
        effect = EFFECTS_BY_ID.get(self.steps[index]["effect"]) if selected else None
        self.edit_button.setEnabled(bool(effect and effect.params))
        self.up.setEnabled(index > 0)
        self.down.setEnabled(selected and index < len(self.steps) - 1)
        self.clear_action.setEnabled(bool(self.steps))
        self.more.setEnabled(bool(self.steps))

    def refresh(self, index, focus=True):
        self.listing.clear()
        for i, item in enumerate(self.steps, 1):
            effect = EFFECTS_BY_ID.get(item["effect"])
            name = _(effect.label) if effect else _("Unavailable: ") + item["effect"]
            if not item["enabled"]:
                name = _("Disabled: ") + name
            values = ", ".join(
                parameter_summary(p, item["params"][p.key]) for p in effect.params
                if item["params"].get(p.key) is not None
            ) if effect else ""
            self.listing.addItem(" · ".join(filter(None, (f"{i}. {name}", values, item.get("note")))))
        self.listing.setCurrentRow(min(index, len(self.steps) - 1))
        self.update_actions(self.listing.currentRow())
        self.undo_button.setEnabled(bool(self.history))
        self.check()
        if focus:
            self.listing.setFocus()

    def snapshot(self):
        self.history.append((deepcopy(self.steps), self.listing.currentRow()))
        self.history = self.history[-25:]

    def undo(self):
        if self.history:
            self.data["steps"], index = self.history.pop()
            self.refresh(index)

    def add(self):
        if not self.picker.currentData():
            return
        effect = EFFECTS_BY_ID[self.picker.currentData()]
        item = step(effect.id, {p.key: p.default for p in effect.params})
        if effect.params:
            dialog = EffectEditDialog(effect, item["params"], parent=self, title=_(effect.label))
            if not dialog.exec():
                return
            item["params"] = dialog.current_values()
        self.snapshot()
        self.steps.append(item)
        self.refresh(len(self.steps) - 1)

    def edit(self):
        i = self.listing.currentRow()
        if i < 0:
            return
        item = self.steps[i]
        effect = EFFECTS_BY_ID.get(item["effect"])
        if not effect:
            QMessageBox.warning(self, _("Unknown step"), _("Disable or remove this step to continue."))
            return
        if not effect.params:
            return
        dialog = EffectEditDialog(effect, item["params"], parent=self, title=_(effect.label))
        if dialog.exec():
            self.snapshot()
            item["params"] = dialog.current_values()
            self.refresh(i)

    def move(self, offset):
        i = self.listing.currentRow()
        if i >= 0 and 0 <= i + offset < len(self.steps):
            self.snapshot()
            self.steps.insert(i + offset, self.steps.pop(i))
            self.refresh(i + offset)

    def toggle(self):
        i = self.listing.currentRow()
        if i >= 0:
            self.snapshot()
            self.steps[i]["enabled"] = not self.steps[i]["enabled"]
            self.refresh(i)

    def duplicate(self):
        i = self.listing.currentRow()
        if i >= 0:
            self.snapshot()
            self.steps.insert(i + 1, dict(deepcopy(self.steps[i]), id=uuid4().hex))
            self.refresh(i + 1)

    def note(self):
        i = self.listing.currentRow()
        if i >= 0:
            value, ok = QInputDialog.getText(self, _("Step note"), _("Note"), text=self.steps[i].get("note", ""))
            if ok:
                self.snapshot()
                self.steps[i]["note"] = value
                self.refresh(i)

    def remove(self):
        i = self.listing.currentRow()
        if i >= 0:
            self.snapshot()
            self.steps.pop(i)
            self.refresh(i)

    def clear_steps(self):
        if self.steps:
            self.snapshot()
            self.steps.clear()
            self.refresh(0)

    def finish(self, action):
        try:
            self.data = self.draft()
            validate(self.data)
            if action == "preview":
                self.preview(self, self.data)
                return
            if action == "save":
                saved = self.save(self.data)
                if saved is None:
                    return
                self.data = saved
            self.accept()
        except Exception as error:
            QMessageBox.warning(self, _("Check recipe"), str(error))

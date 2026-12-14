from copy import deepcopy
from uuid import uuid4

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QLabel, QPlainTextEdit, QLineEdit, QComboBox, QCheckBox, QFormLayout, QHBoxLayout,
    QInputDialog, QListWidget, QMessageBox, QPushButton, QVBoxLayout,
)
from gui_controls.effect_dialogs import EffectEditDialog
from media_core.ffmpeg.effects_catalog import EFFECTS, EFFECTS_BY_ID
from .compiler import CHANGES_TIME, compile_recipe
from .schema import step
from .validation import validate


class RecipeEditor(QDialog):
    """Changes remain private until Apply or Save and apply."""

    def __init__(self, parent, data, convert, save, preview):
        super().__init__(parent)
        self.setWindowTitle(_("Edit recipe"))
        self.resize(620, 450)
        self.data = deepcopy(data)
        self.convert = convert
        self.save = save
        self.preview = preview
        self.history = []
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.name = QLineEdit(data["name"])
        self.name.setMaxLength(120)
        self.description = QLineEdit(data["description"])
        self.description.setMaxLength(2000)
        form.addRow(_("Recipe &name"), self.name)
        form.addRow(_("&Description"), self.description)
        self.output = QComboBox()
        self.output.addItem(_("Processing only — leave Convert unchanged"), None)
        if data.get("convert") is not None:
            self.output.addItem(_("Saved format — ") + self.format_name(data["convert"]), data["convert"])
            self.output.setCurrentIndex(1)
        self.output.addItem(_("Current Convert settings — ") + self.format_name(convert), convert)
        form.addRow(_("&Include"), self.output)

        search = QHBoxLayout()
        layout.addLayout(search)
        self.category = QComboBox()
        self.category.setAccessibleName(_("Effect category"))
        self.category.addItem(_("All categories"))
        self.category.addItems(sorted({e.category for e in EFFECTS}))
        self.find = QLineEdit()
        self.find.setPlaceholderText(_("Find an edit or filter"))
        self.find.setAccessibleName(_("Find an edit or filter"))
        search.addWidget(self.category)
        search.addWidget(self.find, 1)
        self.category.currentIndexChanged.connect(self.populate)
        self.find.textChanged.connect(self.populate)
        catalog = QHBoxLayout()
        layout.addLayout(catalog)
        self.picker = QComboBox()
        for combo in (self.output, self.category, self.picker):
            combo.setMinimumContentsLength(16)
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.picker.setAccessibleName(_("Matching edits and filters"))
        catalog.addWidget(self.picker, 1)
        self.add_button = self.button(catalog, _("&Add step…"), self.add)
        self.populate()
        self.listing = QListWidget()
        self.listing.setAccessibleName(_("Ordered steps. Activate to edit."))
        self.listing.itemActivated.connect(lambda item: self.edit())
        layout.addWidget(self.listing, 1)
        row = QHBoxLayout()
        layout.addLayout(row)
        for label, action in ((_("Edit…"), self.edit), (_("On / off"), self.toggle),
                              (_("Note…"), self.note),
                              (_("Move up"), lambda: self.move(-1)), (_("Move down"), lambda: self.move(1))):
            self.button(row, label, action)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.button(row, _("Duplicate"), self.duplicate)
        self.button(row, _("Remove"), self.remove)
        self.button(row, _("Clear steps"), self.clear_steps)
        self.undo_button = self.button(row, _("Undo step change"), self.undo)
        row.addStretch()
        row = QHBoxLayout()
        layout.addLayout(row)
        self.button(row, _("Details…"), self.details)
        self.button(row, _("Preview…"), lambda: self.finish("preview"))
        row = QHBoxLayout()
        layout.addLayout(row)
        row.addStretch()
        self.button(row, _("Apply once"), lambda: self.finish("apply"))
        self.button(row, _("Save and apply"), lambda: self.finish("save"))
        self.button(row, _("Cancel"), self.reject)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.insertWidget(layout.count() - 1, self.status)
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
            self.status.setText(str(error))
            return
        state = data["convert"] or self.convert
        message = _("{count} active steps • {format}").format(count=len(chain), format=self.format_name(state))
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
        text = self.find.text().casefold()
        for effect in EFFECTS:
            if self.category.currentIndex() and effect.category != self.category.currentText():
                continue
            label = f"{effect.category} — {effect.label}"
            if text in (label + " " + effect.id).casefold():
                self.picker.addItem(label, effect.id)
        self.add_button.setEnabled(bool(self.picker.count()))

    def refresh(self, index, focus=True):
        self.listing.clear()
        for i, item in enumerate(self.steps, 1):
            effect = EFFECTS_BY_ID.get(item["effect"])
            name = f"{effect.category} — {effect.label}" if effect else _("Unavailable — ") + item["effect"]
            if not item["enabled"]:
                name = _("Off — ") + name
            values = ", ".join(
                f"{p.label} {item['params'][p.key]}{p.suffix}" for p in effect.params
                if item["params"].get(p.key) is not None
            ) if effect else ""
            self.listing.addItem(" · ".join(filter(None, (f"{i}. {name}", values, item.get("note")))))
        self.listing.setCurrentRow(min(index, len(self.steps) - 1))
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
        effect = EFFECTS_BY_ID[self.picker.currentData()]
        item = step(effect.id, {p.key: p.default for p in effect.params})
        if effect.params:
            dialog = EffectEditDialog(effect, item["params"], parent=self, title=effect.label)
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
        dialog = EffectEditDialog(effect, item["params"], parent=self, title=effect.label)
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

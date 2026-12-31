from copy import deepcopy

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QFrame, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
    QSpinBox, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from app_config.touch_config import touch_config
from app_constance.touch_gestures import ACTION_LABELS, GESTURES, SETTING_RANGES, default_settings
from gui_controls.tool_layout import scrollable_page
from gui_controls.touch_gesture_controller import TouchGestureController


class PracticeSurface(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setMinimumHeight(self.fontMetrics().height() * 6)
        self.setAccessibleName(_("Touch gesture practice area"))
        self.setAccessibleDescription(_("Use touchscreen gestures here. Playback is not changed."))

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setPen(QPen(self.palette().color(QPalette.ColorRole.Mid)))
        for x in (self.width() // 3, self.width() * 2 // 3):
            painter.drawLine(x, 12, x, self.height() - 12)
        painter.setPen(self.palette().color(QPalette.ColorRole.Text))
        for i, text in enumerate((_("Left"), _("Centre"), _("Right"))):
            painter.drawText(i * self.width() // 3, 0, self.width() // 3, self.height(), Qt.AlignmentFlag.AlignCenter, text)


class TouchGesturesDialog(QDialog):
    applied = Signal()

    def __init__(self, parent=None, config=None):
        super().__init__(parent)
        self.config = config or touch_config
        self._draft = self.config.snapshot()
        self._saved = deepcopy(self._draft)
        self._custom = None
        self._loading = False
        self.setWindowTitle(_("Touch gestures"))
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.resize(700, 650)
        self._setup_ui()
        self._load_draft()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        self.enabled_check = QCheckBox(_("Enable gestures on the video"))
        self.enabled_check.setMinimumHeight(32)
        self.enabled_check.toggled.connect(lambda value: self._set_option("enabled", value))
        layout.addWidget(self.enabled_check)

        preset_row = QHBoxLayout()
        preset_label = QLabel(_("Preset:"))
        self.preset_combo = QComboBox()
        self.preset_combo.setMinimumHeight(32)
        for text, key in ((_("Custom"), "custom"), (_("Video (default)"), "video"), (_("Audiobooks and podcasts"), "audio")):
            self.preset_combo.addItem(text, key)
        preset_label.setBuddy(self.preset_combo)
        self.preset_combo.setAccessibleName(_("Gesture preset"))
        self.preset_combo.activated.connect(self._select_preset)
        preset_row.addWidget(preset_label)
        preset_row.addWidget(self.preset_combo, 1)
        layout.addLayout(preset_row)

        tabs = QTabWidget()
        layout.addWidget(tabs, 1)
        mappings = QWidget()
        mappings_layout = QVBoxLayout(mappings)
        self.search_edit = QLineEdit()
        self.search_edit.setMinimumHeight(32)
        self.search_edit.setPlaceholderText(_("Search gestures or actions"))
        self.search_edit.setAccessibleName(_("Search gestures or actions"))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._filter)
        mappings_layout.addWidget(self.search_edit)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([_("Gesture"), _("Action")])
        self.tree.setAccessibleName(_("Touch gesture mappings"))
        self.tree.setAlternatingRowColors(True)
        self.tree.setStyleSheet("QTreeView::item { padding-top: 4px; padding-bottom: 4px; }")
        self.tree.setEditTriggers(QTreeWidget.EditTrigger.NoEditTriggers)
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tree.currentItemChanged.connect(self._select_gesture)
        self.tree.itemActivated.connect(self._activate_row)
        self.tree.setWordWrap(True)
        self.tree.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.no_results = QLabel(_("No matching gestures. Try a different search."))
        self.no_results.setWordWrap(True)
        self.no_results.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mappings_layout.addWidget(self.no_results, 1)
        mappings_layout.addWidget(self.tree, 1)
        self.rows = {}
        categories = {}
        for key, (category, label, actions) in GESTURES.items():
            if category not in categories:
                categories[category] = QTreeWidgetItem(self.tree, [_(category)])
                categories[category].setExpanded(True)
            row = QTreeWidgetItem(categories[category], [_(label), ""])
            row.setData(0, Qt.ItemDataRole.UserRole, key)
            self.rows[key] = row
        self.edit_label = QLabel()
        self.edit_label.setWordWrap(True)
        self.action_combo = QComboBox()
        self.action_combo.setMinimumHeight(32)
        self.action_combo.setAccessibleName(_("Action for selected gesture"))
        self.edit_label.setBuddy(self.action_combo)
        self.action_combo.currentIndexChanged.connect(self._change_binding)
        mappings_layout.addWidget(self.edit_label)
        mappings_layout.addWidget(self.action_combo)
        tabs.addTab(mappings, _("Gestures"))

        behavior = QWidget()
        options = QVBoxLayout(behavior)
        self.fullscreen_check = QCheckBox(_("Use gestures only in full screen"))
        self.fullscreen_check.toggled.connect(lambda value: self._set_option("fullscreen_only", value))
        self.feedback_check = QCheckBox(_("Show gesture feedback on the video"))
        self.feedback_check.toggled.connect(lambda value: self._set_option("feedback", value))
        options.addWidget(self.fullscreen_check)
        options.addWidget(self.feedback_check)
        self.option_fields = {}
        for key, text, suffix in (
            ("seek_backward_seconds", _("Skip back"), " s"),
            ("seek_forward_seconds", _("Skip forward"), " s"),
            ("scrub_seconds", _("Seek distance for a full swipe"), " s"),
            ("volume_limit", _("Maximum volume"), "%"),
            ("hold_speed", _("Speed while holding"), "×"),
            ("sensitivity", _("Swipe and zoom sensitivity"), "×"),
            ("hold_ms", _("Long press duration"), " ms"),
            ("double_tap_ms", _("Time between taps"), " ms"),
            ("drag_threshold", _("Minimum swipe distance"), " px"),
        ):
            if key in ("seek_backward_seconds", "sensitivity"):
                group = QGroupBox(_("Playback") if key == "seek_backward_seconds" else _("Gesture recognition"))
                form = QFormLayout(group)
                form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
                options.addWidget(group)
            field = QDoubleSpinBox() if key in ("sensitivity", "hold_speed") else QSpinBox()
            field.setRange(*SETTING_RANGES[key])
            field.setMinimumHeight(32)
            if isinstance(field, QDoubleSpinBox):
                field.setDecimals(2)
                field.setSingleStep(0.25)
            field.setSuffix(suffix)
            field.setAccessibleName(text)
            field.valueChanged.connect(lambda value, name=key: self._set_option(name, value))
            label = QLabel(text)
            label.setBuddy(field)
            form.addRow(label, field)
            self.option_fields[key] = field
        help_label = QLabel(_("For finer control while seeking, slide your finger up or down. Brightness adjustments affect only the video."))
        help_label.setWordWrap(True)
        options.addWidget(help_label)
        options.addStretch()
        tabs.addTab(scrollable_page(behavior), _("Behavior"))

        practice = QWidget()
        practice_layout = QVBoxLayout(practice)
        explanation = QLabel(_("Try gestures here without affecting playback."))
        explanation.setWordWrap(True)
        practice_layout.addWidget(explanation)
        self.practice_surface = PracticeSurface()
        practice_layout.addWidget(self.practice_surface, 1)
        self.practice_result = QLabel()
        self.practice_result.setWordWrap(True)
        self.practice_result.setAccessibleName(_("Recognized gesture"))
        practice_layout.addWidget(self.practice_result)
        self.practice_controller = TouchGestureController(self.practice_surface, self._draft)
        self.practice_controller.triggered.connect(lambda key, point: self._practice_result(key))
        self.practice_controller.started.connect(self._practice_result)
        self.practice_controller.finished.connect(lambda key, cancelled: self.practice_result.setText(_("Gesture cancelled")) if cancelled else None)
        tabs.addTab(practice, _("Practice"))

        buttons = QHBoxLayout()
        reset = QPushButton(_("Restore defaults"))
        reset.clicked.connect(self.reset_defaults)
        self.apply_button = QPushButton(_("Apply"))
        self.apply_button.clicked.connect(self.apply_changes)
        ok = QPushButton(_("OK"))
        ok.setProperty("primary", True)
        ok.clicked.connect(self.accept)
        cancel = QPushButton(_("Cancel"))
        cancel.clicked.connect(self.reject)
        for button in (reset, self.apply_button, ok, cancel):
            button.setAutoDefault(False)
            button.setMinimumHeight(36)
        buttons.addWidget(reset)
        buttons.addStretch()
        buttons.addWidget(ok)
        buttons.addWidget(cancel)
        buttons.addWidget(self.apply_button)
        layout.addLayout(buttons)

    def _load_draft(self):
        self._loading = True
        self.enabled_check.setChecked(self._draft["enabled"])
        self.fullscreen_check.setChecked(self._draft["fullscreen_only"])
        self.feedback_check.setChecked(self._draft["feedback"])
        for key, field in self.option_fields.items():
            field.setValue(self._draft[key])
        for key in self.rows:
            self._refresh_row(key)
        self._loading = False
        if self.tree.currentItem() is None:
            self.tree.setCurrentItem(self.rows["tap"])
        else:
            self._select_gesture(self.tree.currentItem(), None)
        self._update_draft_state()
        self._filter(self.search_edit.text())

    def _refresh_row(self, key):
        row = self.rows[key]
        label = _(GESTURES[key][1])
        action = _(ACTION_LABELS[self._draft["bindings"][key]])
        row.setText(1, action)
        for column in (0, 1):
            row.setData(column, Qt.ItemDataRole.AccessibleTextRole, label if column == 0 else action)
            row.setData(column, Qt.ItemDataRole.AccessibleDescriptionRole,
                        _("{gesture}, action: {action}").format(gesture=label, action=action))

    def _activate_row(self, item, column):
        if item.data(0, Qt.ItemDataRole.UserRole) in GESTURES:
            self.action_combo.setFocus()
            self.action_combo.showPopup()

    def _select_gesture(self, current, previous):
        self.action_combo.blockSignals(True)
        self.action_combo.clear()
        key = current.data(0, Qt.ItemDataRole.UserRole) if current else None
        self.action_combo.setEnabled(key in GESTURES)
        if key in GESTURES:
            label = _("Action for {gesture}").format(gesture=_(GESTURES[key][1]))
            self.edit_label.setText(label)
            self.action_combo.setAccessibleName(label)
            for action in GESTURES[key][2]:
                self.action_combo.addItem(_(ACTION_LABELS[action]), action)
            self.action_combo.setCurrentIndex(self.action_combo.findData(self._draft["bindings"][key]))
        else:
            self.edit_label.setText(_("Select a gesture to change its action."))
            self.action_combo.setAccessibleName(_("Gesture action"))
        self.action_combo.blockSignals(False)

    def _change_binding(self, index):
        current = self.tree.currentItem()
        key = current.data(0, Qt.ItemDataRole.UserRole) if current else None
        if self._loading or key not in GESTURES or index < 0:
            return
        self._draft["bindings"][key] = self.action_combo.currentData()
        self._refresh_row(key)
        self._update_draft_state()
        self._filter(self.search_edit.text())

    def _set_option(self, key, value):
        if self._loading:
            return
        self._draft[key] = value
        self._update_draft_state()

    def _update_draft_state(self):
        # Presets change gesture behavior without turning gestures back on.
        enabled = self._draft["enabled"]
        preset = "custom"
        for key in ("video", "audio"):
            if self._draft == dict(default_settings(key), enabled=enabled):
                preset = key
                break
        if preset == "custom":
            self._custom = deepcopy(self._draft)
        self.preset_combo.setCurrentIndex(self.preset_combo.findData(preset))
        self.preset_combo.model().item(0).setEnabled(self._custom is not None)
        self.apply_button.setEnabled(self._draft != self._saved)
        self.practice_controller.set_settings(dict(self._draft, enabled=True))
        self.practice_result.setText(_("Waiting for a gesture…"))

    def _select_preset(self, index):
        preset = self.preset_combo.itemData(index)
        settings = deepcopy(self._custom) if preset == "custom" and self._custom else default_settings(preset)
        settings["enabled"] = self._draft["enabled"]
        self._draft = settings
        self._load_draft()

    def reset_defaults(self):
        self._draft = default_settings()
        self._load_draft()

    def _filter(self, text):
        text = text.casefold().strip()
        matches = []
        for row in self.rows.values():
            searchable = " ".join((row.parent().text(0), row.text(0), row.text(1)))
            match = text in searchable.casefold()
            row.setHidden(not match)
            if match:
                matches.append(row)
        for index in range(self.tree.topLevelItemCount()):
            category = self.tree.topLevelItem(index)
            category.setHidden(all(category.child(i).isHidden() for i in range(category.childCount())))
            if text and not category.isHidden():
                category.setExpanded(True)
        if self.tree.currentItem() not in matches:
            self.tree.setCurrentItem(matches[0] if matches else None)
        self.no_results.setVisible(not matches)
        for widget in (self.tree, self.edit_label, self.action_combo):
            widget.setVisible(bool(matches))

    def _practice_result(self, key):
        self.practice_result.setText(_("{gesture}: {action}").format(
            gesture=_(GESTURES[key][1]), action=_(ACTION_LABELS[self._draft["bindings"][key]])))

    def apply_changes(self):
        if self._draft == self._saved:
            return True
        if not self.config.save(self._draft):
            QMessageBox.warning(self, _("Could not save gestures"), _("Your changes are still here. Try saving again."))
            return False
        self._saved = deepcopy(self._draft)
        self.apply_button.setEnabled(False)
        self.applied.emit()
        return True

    def accept(self):
        if self.apply_changes():
            super().accept()

    def done(self, result):
        self.practice_controller.cancel()
        super().done(result)

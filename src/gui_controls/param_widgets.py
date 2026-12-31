from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox,
    QCheckBox, QPushButton, QFileDialog
)

from utilities.parameter_labels import choice_label


def make_param_widget(parent, kind: str, choices=None, value_range=None, default=None, suffix: str = "",
                       default_dir: str = ""):
    if kind == "choice":
        combo = QComboBox(parent)
        for choice in choices or []:
            combo.addItem(choice_label(choice), choice)
        index = combo.findData(default)
        combo.setCurrentIndex(index if index >= 0 else 0)
        return combo

    if kind == "bool":
        check = QCheckBox(parent)
        check.setChecked(bool(default))
        return check

    if kind == "int":
        spin = QSpinBox(parent)
        low, high = value_range or (-1000000, 1000000)
        spin.setRange(int(low), int(high))
        spin.setSuffix(suffix)
        spin.setValue(int(default) if default is not None else int(low))
        return spin

    if kind == "float":
        spin = QDoubleSpinBox(parent)
        low, high = value_range or (-1000000.0, 1000000.0)
        spin.setRange(float(low), float(high))
        spin.setDecimals(3)
        spin.setSuffix(suffix)
        spin.setValue(float(default) if default is not None else float(low))
        return spin

    if kind == "file":
        container = QWidget(parent)
        row = QHBoxLayout(container)
        row.setContentsMargins(0, 0, 0, 0)
        edit = QLineEdit(container)
        edit.setText(str(default or ""))
        browse = QPushButton(_("Browse..."), container)

        def _browse():
            start_dir = edit.text() or default_dir
            path, _filter = QFileDialog.getOpenFileName(container, _("Select File"), start_dir)
            if path:
                edit.setText(path)

        browse.clicked.connect(_browse)
        row.addWidget(edit)
        row.addWidget(browse)
        container._value_edit = edit
        return container

    edit = QLineEdit(parent)
    edit.setText(str(default) if default is not None else "")
    return edit


def read_param_widget(widget):
    if isinstance(widget, QComboBox):
        return widget.currentData()
    if isinstance(widget, QCheckBox):
        return widget.isChecked()
    if isinstance(widget, (QSpinBox, QDoubleSpinBox)):
        return widget.value()
    if hasattr(widget, "_value_edit"):
        return widget._value_edit.text()
    if isinstance(widget, QLineEdit):
        return widget.text()
    return None


def write_param_widget(widget, value):
    """Push value into an existing make_param_widget()-built widget, the
    inverse of read_param_widget. Lets a caller re-point a whole form at a
    new set of values (e.g. loading an effect preset) *without* tearing the
    widgets down and rebuilding them -- a rebuild destroys whatever widget
    currently has focus, which bounces keyboard/screen-reader focus out of
    the control the user was working in."""
    if isinstance(widget, QComboBox):
        index = widget.findData(value)
        if index < 0:
            index = widget.findText(str(value))
        if index >= 0:
            widget.setCurrentIndex(index)
    elif isinstance(widget, QCheckBox):
        widget.setChecked(bool(value))
    elif isinstance(widget, QSpinBox):
        widget.setValue(int(value) if value is not None else widget.minimum())
    elif isinstance(widget, QDoubleSpinBox):
        widget.setValue(float(value) if value is not None else widget.minimum())
    elif hasattr(widget, "_value_edit"):
        widget._value_edit.setText(str(value or ""))
    elif isinstance(widget, QLineEdit):
        widget.setText(str(value) if value is not None else "")


def connect_param_widget_changed(widget, callback):
    """Wire callback() to fire on every live value change of a
    make_param_widget()-built widget -- for callers (e.g. the live player's
    effect editor) that want real-time feedback as the user drags/types,
    not just a final value read on dialog-accept. callback takes no
    arguments; read the new value with read_param_widget(widget) inside it.
    """
    if isinstance(widget, QComboBox):
        widget.currentIndexChanged.connect(lambda _index: callback())
    elif isinstance(widget, QCheckBox):
        widget.toggled.connect(lambda _checked: callback())
    elif isinstance(widget, (QSpinBox, QDoubleSpinBox)):
        widget.valueChanged.connect(lambda _value: callback())
    elif hasattr(widget, "_value_edit"):
        # "file" kind: the Browse... dialog is the primary way this value
        # changes; editingFinished also covers manually typing/pasting a path.
        widget._value_edit.editingFinished.connect(callback)
    elif isinstance(widget, QLineEdit):
        widget.editingFinished.connect(callback)

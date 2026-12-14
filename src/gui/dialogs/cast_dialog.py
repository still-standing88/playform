import asyncio
import threading

from PySide6.QtCore import Signal, Slot, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFormLayout, QLabel, QListWidget, QPushButton, QVBoxLayout)


class CastDialog(QDialog):
    results = Signal(object, object)

    def __init__(self, parent, current_screen):
        super().__init__(parent)
        self.setWindowTitle(_("Cast to TV"))
        self.resize(490, 410)
        self.current_screen = current_screen
        self.targets = []
        layout = QVBoxLayout(self)
        self.list = QListWidget()
        self.list.setAccessibleName(_("Available TVs and connected displays"))
        layout.addWidget(self.list)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        form = QFormLayout()
        self.mode = QComboBox()
        self.mode.addItem(_("Automatic"), "auto")
        self.mode.addItem(_("Original media or direct URL"), "direct")
        self.mode.addItem(_("Convert for compatibility"), "convert")
        form.addRow(_("&Network playback"), self.mode)
        self.captions = QCheckBox(_("Send loaded text subtitles to Google Cast"))
        self.captions.setChecked(True)
        form.addRow(self.captions)
        layout.addLayout(form)
        self.help = QLabel()
        self.help.setWordWrap(True)
        layout.addWidget(self.help)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.refresh = buttons.addButton(_("&Refresh"), QDialogButtonBox.ButtonRole.ActionRole)
        self.connect_button = buttons.addButton(_("&Connect"), QDialogButtonBox.ButtonRole.AcceptRole)
        self.connect_button.setDefault(True)
        layout.addWidget(buttons)
        self.refresh.clicked.connect(self.search)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.list.itemActivated.connect(lambda item: self.accept())
        self.list.currentRowChanged.connect(self.selection)
        self.results.connect(self.populate)
        self.search()

    @property
    def target(self):
        row = self.list.currentRow()
        return self.targets[row] if 0 <= row < len(self.targets) else None

    def selection(self):
        device = self.target
        self.connect_button.setEnabled(device is not None)
        kind = getattr(device, "kind", None)
        self.mode.setEnabled(bool(kind))
        self.captions.setEnabled(kind == "Google Cast")
        self.help.setText(
            _("Use trusted TVs only. Direct online playback shares the media URL. "
              "Conversion takes time and temporary disk space. Reconnect to apply changed effects.")
            if kind else _("Connect HDMI or a wireless display in Extend mode for full mpv effects. "
                            "Select TV audio in PlayForm’s audio device settings."))

    def search(self):
        self.list.clear()
        self.targets = []
        for screen in QGuiApplication.screens():
            if screen != self.current_screen:
                self.targets.append(screen)
                self.list.addItem(_("Connected display — {name}").format(name=screen.name()))
        if self.targets:
            self.list.setCurrentRow(0)
        self.selection()
        self.refresh.setEnabled(False)
        self.status.setText(_("Looking for Google Cast and DLNA TVs…"))

        def scan():
            try:
                from media_core.casting.discovery import discover
                result = asyncio.run(discover())
            except Exception:
                result = [], ["Google Cast", "DLNA"]
            try:
                self.results.emit(*result)
            except RuntimeError:
                pass  # The dialog closed before discovery completed.

        threading.Thread(target=scan, daemon=True, name="TV-discovery").start()

    @Slot(object, object)
    def populate(self, devices, unavailable):
        for device in devices:
            self.targets.append(device)
            self.list.addItem(f"{device.name} — {device.kind} ({device.host})")
        if self.targets and self.list.currentRow() < 0:
            self.list.setCurrentRow(0)
        message = (_("Select a device and choose Connect.") if self.targets else
                   _("No devices found. Check that your TV is on the same network."))
        if unavailable:
            message += " " + _("Unavailable providers — {names}").format(names=", ".join(unavailable))
        self.status.setText(message)
        self.list.setAccessibleDescription(message)
        self.refresh.setEnabled(True)
        self.selection()

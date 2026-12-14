from PySide6.QtWidgets import QWidget, QFormLayout, QComboBox, QSpinBox, QCheckBox

class MediaPanel(QWidget):
    def __init__(self, parent=None, audio_devices=None):
        super().__init__(parent)
        self.audio_devices = audio_devices or []
        self.setup_ui()
        
    def setup_ui(self):
        layout = QFormLayout(self)
        
        self.volume_offset_spin = QSpinBox()
        self.volume_offset_spin.setRange(1, 20)
        layout.addRow(_("Volume Offset:"), self.volume_offset_spin)
        
        self.seek_offset_spin = QSpinBox()
        self.seek_offset_spin.setRange(1, 60)
        layout.addRow(_("Seek Offset:"), self.seek_offset_spin)
        
        self.audio_device_combo = QComboBox()
        self.audio_device_combo.addItems(self.audio_devices)
        layout.addRow(_("Audio Device:"), self.audio_device_combo)

        self.load_last_media_check = QCheckBox(_("Load last played media on startup"))
        layout.addRow(self.load_last_media_check)
        
    def load_settings(self, prefs):
        self.load_last_media_check.setChecked(prefs["load_last_media_on_startup"])
        self.volume_offset_spin.setValue(prefs["offset"]["volume"])
        self.seek_offset_spin.setValue(prefs["offset"]["seek"])

        if len(self.audio_devices) > 0:
            saved_name = prefs.get("device_name", "")
            if saved_name and saved_name in self.audio_devices:
                self.audio_device_combo.setCurrentIndex(self.audio_devices.index(saved_name))
            elif 0 <= prefs.get("device", 0) < len(self.audio_devices):
                self.audio_device_combo.setCurrentIndex(prefs["device"])

    def save_settings(self, prefs):
        prefs["load_last_media_on_startup"] = self.load_last_media_check.isChecked()
        prefs["offset"]["volume"] = self.volume_offset_spin.value()
        prefs["offset"]["seek"] = self.seek_offset_spin.value()
        idx = self.audio_device_combo.currentIndex()
        if 0 <= idx < len(self.audio_devices):
            prefs["device"] = idx
            prefs["device_name"] = self.audio_devices[idx]

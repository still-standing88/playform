import os
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QLineEdit,
    QFileDialog, QComboBox, QSpinBox, QDoubleSpinBox, QProgressDialog, QMessageBox
)
from PySide6.QtCore import Qt, QThread, Signal
from tools.ffmpeg_handler import FFmpegHandler
from media_core.ffmpeg import FFmpegError, Progress
from utilities import signal_manager
from utilities.announcement_categories import AnnouncementCategory


def _announce(text):
    signal_manager.announce(text, AnnouncementCategory.TOOLS)

class FFmpegTaskThread(QThread):
    progress = Signal(Progress)
    finished = Signal(bytes)
    error = Signal(str)

    def __init__(self, ffmpeg_instance):
        super().__init__()
        self.ffmpeg = ffmpeg_instance

    def run(self):
        try:
            @self.ffmpeg.on("progress")
            def on_progress(prog: Progress):
                self.progress.emit(prog)

            output = self.ffmpeg.execute()
            self.finished.emit(output)
        except FFmpegError as e:
            self.error.emit(e.message)
        except Exception as e:
            self.error.emit(str(e))

class ThumbnailGeneratorUI(QWidget):
    def __init__(self):
        super().__init__()
        self.thread: FFmpegTaskThread | None = None
        self.progress_dialog: QProgressDialog | None = None

        self.main_layout = QVBoxLayout(self)

        self.input_path = QLineEdit()
        self.input_path.setAccessibleName(_("Video file input path"))
        self.input_path.textChanged.connect(self.update_action_buttons)
        self.browse_button = QPushButton(_("Browse…"))
        self.browse_button.clicked.connect(self.browse_video)
        input_layout = QHBoxLayout()
        input_layout.addWidget(QLabel(_("Video File:")))
        input_layout.addWidget(self.input_path)
        input_layout.addWidget(self.browse_button)
        self.main_layout.addLayout(input_layout)

        self.mode_combo = QComboBox()
        self.mode_combo.setAccessibleName(_("Thumbnail generation mode"))
        self.mode_combo.addItems([
            _("Choose a timestamp"),
            _("Choose a frame automatically"),
            _("Use scene changes")
        ])
        self.mode_combo.currentIndexChanged.connect(self.update_options)
        self.main_layout.addWidget(QLabel(_("Frame selection")))
        self.main_layout.addWidget(self.mode_combo)

        self.manual_options_widget = QWidget()
        manual_layout = QVBoxLayout(self.manual_options_widget)
        manual_layout.setContentsMargins(0,0,0,0)
        manual_layout.addWidget(QLabel(_("Timestamp (HH:MM:SS):")))
        self.timestamp_edit = QLineEdit("00:00:15")
        self.timestamp_edit.setAccessibleName(_("Timestamp for manual frame selection"))
        manual_layout.addWidget(self.timestamp_edit)
        self.main_layout.addWidget(self.manual_options_widget)

        self.scene_options_widget = QWidget()
        scene_layout = QVBoxLayout(self.scene_options_widget)
        scene_layout.setContentsMargins(0,0,0,0)
        scene_layout.addWidget(QLabel(_("Maximum images")))
        self.num_frames_edit = QSpinBox()
        self.num_frames_edit.setRange(1, 2147483647)
        self.num_frames_edit.setValue(5)
        self.num_frames_edit.setAccessibleName(_("Number of images to generate from scene changes"))
        scene_layout.addWidget(self.num_frames_edit)
        scene_layout.addWidget(QLabel(_("Scene change threshold (0 to 1)")))
        self.scene_threshold_edit = QDoubleSpinBox()
        self.scene_threshold_edit.setRange(0, 1)
        self.scene_threshold_edit.setDecimals(3)
        self.scene_threshold_edit.setSingleStep(0.05)
        self.scene_threshold_edit.setValue(0.4)
        self.scene_threshold_edit.setAccessibleName(_("Scene change detection threshold"))
        scene_layout.addWidget(self.scene_threshold_edit)
        self.main_layout.addWidget(self.scene_options_widget)

        self.generate_button = QPushButton()
        self.generate_button.setProperty("primary", True)
        self.generate_button.setEnabled(False)
        self.generate_button.clicked.connect(self.generate_thumbnail)
        self.main_layout.addWidget(self.generate_button)

        self.main_layout.addStretch()

        self.update_options(0)
        self.update_action_buttons()

    def browse_video(self):
        file_path, selected_filter = QFileDialog.getOpenFileName(self, _("Select Video File"))
        if file_path:
            self.input_path.setText(file_path)
            self.update_action_buttons()

    def update_options(self, index):
        self.generate_button.setText(_("Create thumbnails…") if index == 2 else _("Create thumbnail…"))
        self.manual_options_widget.setVisible(index == 0)
        self.scene_options_widget.setVisible(index == 2)

    def generate_thumbnail(self):
        input_video = self.input_path.text()
        if not input_video or not os.path.exists(input_video):
            QMessageBox.warning(self, _("Warning"), _("Please select a valid input video file."))
            return

        output_dir = QFileDialog.getExistingDirectory(self, _("Select Output Directory"))
        if not output_dir:
            return

        ffmpeg = FFmpegHandler.create_ffmpeg_instance()
        ffmpeg.option("y")

        mode = self.mode_combo.currentIndex()

        try:
            output_options = {}
            if mode == 0:
                timestamp = self.timestamp_edit.text()
                output_path = os.path.join(output_dir, "thumbnail.png")
                output_options['frames:v'] = 1
                ffmpeg.input(input_video, ss=timestamp).output(output_path, **output_options)
            elif mode == 1:
                output_path = os.path.join(output_dir, "thumbnail_auto.png")
                output_options['vf'] = "thumbnail"
                output_options['frames:v'] = 1
                ffmpeg.input(input_video).output(output_path, **output_options)
            elif mode == 2:
                num_frames = self.num_frames_edit.value()
                threshold = self.scene_threshold_edit.value()
                output_pattern = os.path.join(output_dir, "scene-%02d.png")
                output_options['vf'] = f"select=gt(scene\\,{threshold})"
                output_options['vsync'] = "vfr"
                output_options['frames:v'] = int(num_frames)
                ffmpeg.input(input_video).output(output_pattern, **output_options)

            self.progress_dialog = QProgressDialog(_("Starting generation..."), _("Cancel"), 0, 0, self)
            self.progress_dialog.setWindowModality(Qt.WindowModality.WindowModal)

            self.thread = FFmpegTaskThread(ffmpeg)
            self.thread.progress.connect(self.update_progress)
            self.thread.finished.connect(self.on_finished)
            self.thread.error.connect(self.on_error)
            self.progress_dialog.canceled.connect(self.thread.terminate)
            self.thread.start()
            self.progress_dialog.show()
            _announce(_("Starting thumbnail generation"))

        except Exception as e:
            QMessageBox.critical(self, _("Error"), _("Failed to start process: {error}").format(error=e))
            _announce(_("Failed to start thumbnail generation"))

    def update_progress(self, progress: Progress):
        if self.progress_dialog:
            progress_text = _("Frame: {frame} | Time: {time} | Bitrate: {bitrate:.2f} kbps | Speed: {speed:.2f}x").format(
                frame=progress.frame, time=progress.time,
                bitrate=progress.bitrate, speed=progress.speed,
            )
            self.progress_dialog.setLabelText(progress_text)

    def on_finished(self, output):
        if self.progress_dialog and not self.progress_dialog.wasCanceled():
            self.progress_dialog.close()
            QMessageBox.information(self, _("Success"), _("Thumbnails saved."))
            _announce(_("Thumbnail generation completed"))

    def on_error(self, message):
        if self.progress_dialog and not self.progress_dialog.wasCanceled():
            self.progress_dialog.close()
            QMessageBox.critical(self, _("Error"), _("An error occurred: {message}").format(message=message))
            _announce(_("Thumbnail generation failed"))

    def update_action_buttons(self):
        path = self.input_path.text()
        enabled = bool(path) and os.path.exists(path)
        self.generate_button.setEnabled(enabled)

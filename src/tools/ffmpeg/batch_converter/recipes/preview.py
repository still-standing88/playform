"""A/B playback from temporary WAV files. No destination actions are used."""
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QInputDialog, QLabel, QPushButton, QVBoxLayout,
)
from media_core.ffmpeg.conversion_job import resolve_files_from_entries
from .render import probe, render
from .tasks import run_task


def preview(parent, entries, plan, binaries):
    paths = [p for p, root in resolve_files_from_entries(entries)]
    if not paths:
        raise ValueError(_("Add a source file or folder before previewing."))
    path, ok = QInputDialog.getItem(parent, _("Preview"), _("Preview the first 15 seconds of"),
                                    paths, 0, False)
    if not ok:
        return
    with TemporaryDirectory(prefix="playform-preview-") as tmp:
        before, after = [Path(tmp) / name for name in ("before.wav", "after.wav")]

        def prepare(task):
            media = probe(binaries[1], path, watch=task.watch)
            for output in (before, after):
                render(binaries[0], path, output, plan, media.rate,
                       seconds=15, original=output == before, watch=task.watch)
            return media

        media = run_task(parent, _("Preparing audio preview…"), prepare)
        if not media:
            return
        dialog = QDialog(parent)
        dialog.setWindowTitle(_("Compare original and processed audio"))
        layout = QVBoxLayout(dialog)
        source = QLabel(f"{Path(path).name} — {media.channels} ch, {media.rate} Hz")
        source.setWordWrap(True)
        layout.addWidget(source)
        layout.addWidget(QLabel(_("Preview format: stereo WAV")))
        status = QLabel(_("First 15 seconds of each version, before final encoding."))
        status.setWordWrap(True)
        layout.addWidget(status)
        row = QHBoxLayout()
        layout.addLayout(row)
        player = QMediaPlayer(dialog)
        audio = QAudioOutput(dialog)
        player.setAudioOutput(audio)
        player.errorOccurred.connect(lambda error, message: status.setText(message))

        def play(file):
            player.stop()
            player.setSource(QUrl.fromLocalFile(str(file)))
            player.play()

        for label, file in ((_("Play original"), before), (_("Play processed"), after)):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, f=file: play(f))
            row.addWidget(button)
        stop = QPushButton(_("Stop"))
        stop.clicked.connect(player.stop)
        row.addWidget(stop)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        try:
            dialog.exec()
        finally:
            player.stop()
            player.setSource(QUrl())
            dialog.deleteLater()

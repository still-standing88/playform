from html import escape
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication, QFileDialog, QLabel, QListWidget, QMessageBox, QPushButton,
    QTextEdit, QVBoxLayout, QWidget,
)
from gui_controls.job_progress_dialog import JobProgressDialog, NOTIFY_SYSTEM


def segment_html(segment, settings, dark):
    text = segment["text"].strip()
    body = escape(text)
    if settings.colors:
        tokens = [t for t in segment.get("tokens", []) if t["id"] < 50257]
        # Preserve the decoded segment when a token splits a Unicode character.
        if tokens and "".join(t["text"] for t in tokens).strip() == text:
            colors = ("#ff9393", "#ffcf74", "#7fe19b") if dark else ("#ad1717", "#865100", "#12662e")
            parts = []
            for token in tokens:
                p = token["p"]
                color = colors[0 if p < .5 else 1 if p < .8 else 2]
                parts.append(f'<span style="color:{color}" title="{p:.0%}">{escape(token["text"])}</span>')
            body = "".join(parts)
    if settings.timestamps:
        times = segment["timestamps"]
        body = f'[{escape(times["from"])} – {escape(times["to"])}] {body}'
    return body


class ResultsDialog(JobProgressDialog):
    def __init__(self, job, parent):
        super().__init__(len(job.files), parent, _("Audio Transcription"), supports_pause=False)
        self.job = job
        self.results = []
        self.failures = 0
        self.tabs.setTabText(0, _("Status"))
        self.tabs.setTabText(1, _("Output"))
        self.live_log.setAccessibleDescription(_("Transcription messages and errors"))
        page = QWidget()
        layout = QVBoxLayout(page)
        self.files = QListWidget()
        self.files.setAccessibleName(_("Processed files"))
        self.files.currentRowChanged.connect(self._select)
        layout.addWidget(self.files)
        if job.settings.colors:
            layout.addWidget(QLabel(_("Confidence estimates: red below 50%, amber below 80%, green otherwise.")))
        self.text = QTextEdit()
        self.text.setReadOnly(True)
        self.text.setTabChangesFocus(True)
        self.text.setAccessibleName(_("Transcript"))
        layout.addWidget(self.text, 2)
        self.save = QPushButton(_("Save Transcript..."))
        self.save.setEnabled(False)
        self.save.clicked.connect(self._save)
        layout.addWidget(self.save)
        self.tabs.addTab(page, _("Results"))
        self.cancel_requested.connect(job.stop)
        job.progress.connect(self.set_overall_progress)
        job.detail.connect(self.set_file_progress_detail)
        job.log.connect(self.append_live_log)
        job.result_ready.connect(self._add_result)
        job.finished.connect(self._done)

    def _add_result(self, path, segments, error):
        self.results.append((path, segments, error))
        self.failures += bool(error)
        self.append_file_result(f"{path} — {error or _('Completed')}")
        self.files.addItem(path)
        if self.files.count() == 1:
            self.files.setCurrentRow(0)

    def _select(self, row):
        if row < 0:
            return
        path, segments, error = self.results[row]
        self.save.setEnabled(bool(segments) and not error)
        if error or not segments:
            self.text.setPlainText(error or _("No speech detected."))
            return
        dark = self.text.palette().base().color().lightness() < 128
        self.text.setHtml("<br>".join(segment_html(s, self.job.settings, dark) for s in segments))

    def _save(self):
        path = self.results[self.files.currentRow()][0]
        target, _filter = QFileDialog.getSaveFileName(
            self, _("Save Transcript"), str(Path(path).with_suffix(".txt")), _("Text files (*.txt)"))
        if target:
            try:
                Path(target).write_text(self.text.toPlainText(), encoding="utf-8")
            except OSError as exc:
                QMessageBox.warning(self, _("Save failed"), str(exc))

    def _done(self):
        self.mark_finished(not self.job.cancelled)
        if self.job.cancelled:
            return
        summary = _("Processed {count} files. Failed: {failed}.").format(
            count=len(self.results), failed=self.failures)
        self.current_file_label.setText(summary)
        tray = getattr(QApplication.instance(), "_tray_icon", None)
        if tray and self.notify_preference() == NOTIFY_SYSTEM:
            tray.showMessage(_("Transcription finished"), summary)

    def reject(self):
        if self.job.isRunning():
            if not self.job.cancelled:
                self._on_cancel_clicked()
            return
        super().reject()

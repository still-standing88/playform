"""Keep the dialog alive until its worker exits, including on cancellation."""
from threading import Event

from PySide6.QtCore import QThread, Qt
from PySide6.QtWidgets import QProgressDialog


class Task(QThread):
    def __init__(self, work):
        super().__init__()
        self.work = work
        self.cancelled = Event()
        self.result = None
        self.error = None
        self.process = None

    def watch(self, process):
        self.process = process
        if self.cancelled.is_set():
            raise InterruptedError()

    def cancel(self):
        self.cancelled.set()
        if self.process is not None:
            self.process.kill()

    def run(self):
        try:
            self.result = self.work(self)
        except Exception as error:
            self.error = error


def run_task(parent, title, work):
    task = Task(work)
    progress = QProgressDialog(title, _("Cancel"), 0, 0, parent)
    progress.setWindowModality(Qt.WindowModality.WindowModal)
    progress.setMinimumDuration(0)
    progress.canceled.connect(task.cancel)
    task.finished.connect(progress.accept)
    task.start()
    try:
        progress.exec()
    finally:
        if task.isRunning():
            task.cancel()
        task.wait()
        progress.deleteLater()
    if task.cancelled.is_set():
        return None
    if task.error:
        raise task.error
    return task.result

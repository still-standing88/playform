"""Asynchronous Qt wrapper for podcast directory search."""
from PySide6.QtCore import QThread, Signal

from media_core.podcasts.directory import search_podcasts


class PodcastDirectoryJob(QThread):
    results_ready = Signal(object)
    failed = Signal(str)

    def __init__(self, term, parent=None):
        super().__init__(parent)
        self.term = term

    def run(self):
        try:
            self.results_ready.emit(search_podcasts(self.term))
        except Exception as exc:
            self.failed.emit(str(exc))

"""Details browser that loads remote podcast artwork without blocking the UI."""
from collections import OrderedDict

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QImage, QTextDocument
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QTextBrowser


class PodcastDetailsBrowser(QTextBrowser):
    MAX_IMAGE_BYTES = 5 * 1024 * 1024
    MAX_PENDING_IMAGES = 8
    MAX_CACHED_IMAGES = 64
    MAX_IMAGE_CACHE_BYTES = 32 * 1024 * 1024
    MAX_IMAGE_PIXELS = 16_000_000
    REQUEST_TIMEOUT_MS = 10_000

    def __init__(self, parent=None):
        super().__init__(parent)
        self._network = QNetworkAccessManager(self)
        self._network.finished.connect(self._image_finished)
        self._pending_images = set()
        self._image_timers = {}
        self._image_cache = OrderedDict()
        self._image_cache_bytes = 0

    def loadResource(self, resource_type, name):
        if resource_type != QTextDocument.ResourceType.ImageResource:
            return super().loadResource(resource_type, name)
        url = name if isinstance(name, QUrl) else QUrl(str(name))
        key = url.toString()
        if key in self._image_cache:
            self._image_cache.move_to_end(key)
            return self._image_cache[key][0]
        if (url.scheme().lower() in ("http", "https") and key not in self._pending_images
                and len(self._pending_images) < self.MAX_PENDING_IMAGES):
            self._pending_images.add(key)
            request = QNetworkRequest(url)
            request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "PlayForm Podcasts/1.0")
            reply = self._network.get(request)
            reply.setProperty("podcastImageResource", key)
            timer = QTimer(reply)
            timer.setSingleShot(True)
            timer.timeout.connect(reply.abort)
            reply.downloadProgress.connect(
                lambda received, _total, current=reply: self._image_progress(current, received)
            )
            self._image_timers[reply] = timer
            timer.start(self.REQUEST_TIMEOUT_MS)
        return QImage()

    def _image_progress(self, reply, received):
        if received > self.MAX_IMAGE_BYTES:
            reply.abort()

    def _image_finished(self, reply):
        key = reply.property("podcastImageResource") or reply.url().toString()
        timer = self._image_timers.pop(reply, None)
        if timer:
            timer.stop()
        self._pending_images.discard(key)
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                return
            data = bytes(reply.readAll())
            if not data or len(data) > self.MAX_IMAGE_BYTES:
                return
            image = QImage.fromData(data)
            if (image.isNull() or image.width() * image.height() > self.MAX_IMAGE_PIXELS
                    or image.width() > 8192 or image.height() > 8192):
                return
            image_bytes = image.sizeInBytes()
            if image_bytes > self.MAX_IMAGE_CACHE_BYTES:
                return
            if key in self._image_cache:
                self._image_cache_bytes -= self._image_cache.pop(key)[1]
            self._image_cache[key] = (image, image_bytes)
            self._image_cache_bytes += image_bytes
            self._image_cache.move_to_end(key)
            while (len(self._image_cache) > self.MAX_CACHED_IMAGES
                   or self._image_cache_bytes > self.MAX_IMAGE_CACHE_BYTES):
                _old_key, (_old_image, old_bytes) = self._image_cache.popitem(last=False)
                self._image_cache_bytes -= old_bytes
            self.document().addResource(
                QTextDocument.ResourceType.ImageResource, QUrl(key), image
            )
            self.document().markContentsDirty(0, self.document().characterCount())
            self.viewport().update()
        finally:
            reply.deleteLater()

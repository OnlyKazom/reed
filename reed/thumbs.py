"""First-page thumbnails, cached on disk and generated lazily in the background."""
import hashlib
import os

import pymupdf
from PySide6.QtCore import QObject, QRectF, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap


class Thumbnails(QObject):
    """Keyed by path + mtime + size, so a changed file gets a fresh thumbnail."""
    ready = Signal(str)       # a thumbnail for this path became available

    def __init__(self, parent=None):
        super().__init__(parent)
        base = QStandardPaths.writableLocation(QStandardPaths.GenericCacheLocation)
        self.dir = os.path.join(base, "reed", "thumbs")
        os.makedirs(self.dir, exist_ok=True)
        self.memory = {}
        self._queue = []
        self._timer = QTimer(self, interval=0)
        self._timer.timeout.connect(self._next)

    def _file(self, path: str):
        try:
            st = os.stat(path)
        except OSError:
            return None
        key = f"{path}|{st.st_mtime_ns}|{st.st_size}".encode()
        return os.path.join(self.dir, hashlib.sha1(key).hexdigest() + ".png")

    def get(self, path: str):
        """The thumbnail if it's ready (memory or disk cache), else None."""
        if path in self.memory:
            return self.memory[path]
        f = self._file(path)
        if f and os.path.exists(f):
            pm = QPixmap(f)
            if not pm.isNull():
                self.memory[path] = pm
                return pm
        return None

    def request(self, paths):
        """Generate missing thumbnails one at a time without blocking the UI."""
        for p in paths:
            if p not in self._queue and self.get(p) is None and os.path.exists(p):
                self._queue.append(p)
        if self._queue and not self._timer.isActive():
            self._timer.start()

    def forget(self, path: str):
        self.memory.pop(path, None)

    def _next(self):
        if not self._queue:
            self._timer.stop()
            return
        path = self._queue.pop(0)
        f = self._file(path)
        pm = QPixmap()
        try:
            with pymupdf.open(path) as doc:
                if doc.needs_pass or doc.page_count == 0:
                    raise ValueError
                page = doc[0]
                scale = 180 / page.rect.width
                pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
                pm = QPixmap.fromImage(img)
                if f:
                    pm.save(f, "PNG")
        except Exception:
            pm = QPixmap()       # unreadable / encrypted: remembered as null so we don't retry
        self.memory[path] = pm
        self.ready.emit(path)


def paint_thumb(p: QPainter, box: QRectF, pm):
    """Draw a thumbnail fitted into box, with a small shadow; a grey sheet if none yet."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    if pm is not None and not pm.isNull():
        size = pm.size().scaled(box.size().toSize(), Qt.KeepAspectRatio)
        target = QRectF(box.center().x() - size.width() / 2, box.center().y() - size.height() / 2,
                        size.width(), size.height())
    else:
        target = QRectF(box.center().x() - box.width() * 0.38, box.top() + 1, box.width() * 0.76, box.height() - 2)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 60))
    p.drawRoundedRect(target.adjusted(-1, 0, 1, 2), 3, 3)
    if pm is not None and not pm.isNull():
        p.drawPixmap(target, pm, QRectF(pm.rect()))
    else:
        p.setBrush(QColor(70, 74, 92))
        p.drawRoundedRect(target, 2, 2)
    p.restore()

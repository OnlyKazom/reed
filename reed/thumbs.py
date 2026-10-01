"""First-page thumbnails, cached on disk and generated in a background worker process."""
import hashlib
import os

from PySide6.QtCore import QObject, QRectF, QStandardPaths, Qt, Signal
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
        self._asked = set()
        self._client = None          # started on first use

    def _worker(self):
        if self._client is None:
            from reed.renderclient import RenderClient
            self._client = RenderClient(self)
            self._client.message.connect(self._on_message)
            self._client.restarted.connect(self._asked.clear)
        return self._client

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
        """Generate missing thumbnails in the background; ready(path) fires for each."""
        for p in paths:
            if p not in self._asked and self.get(p) is None and os.path.exists(p):
                self._asked.add(p)
                self._worker().send({"op": "thumb", "path": p, "width": 180})

    def forget(self, path: str):
        self.memory.pop(path, None)
        self._asked.discard(path)

    def _on_message(self, msg):
        if msg.get("op") != "thumb":
            return
        path = msg["path"]
        pm = QPixmap()
        if msg["ok"]:
            img = QImage(msg["samples"], msg["w"], msg["h"], msg["stride"], QImage.Format_RGB888).copy()
            pm = QPixmap.fromImage(img)
            f = self._file(path)
            if f:
                pm.save(f, "PNG")
        self.memory[path] = pm       # a null pixmap means "unreadable", so we don't keep retrying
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

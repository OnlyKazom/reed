"""First-page thumbnails, cached on disk and generated in a background worker process."""
import hashlib
import os
from functools import lru_cache

from PySide6.QtCore import QObject, QRectF, QStandardPaths, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from reed import convert, outline
from reed.formats import extension, needs_conversion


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
        self._src = {}               # worker path -> library path (they differ for converted slides)
        self._placeholders = {}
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
        """A thumbnail to draw now: the real one if ready, a labelled sheet for slides not converted yet, else None."""
        return self._real(path) or self._placeholder(path)

    def _placeholder(self, path: str):
        """Slides are only converted when opened (it takes LibreOffice a few seconds), so until then
        the library shows a stand-in marked with the file type."""
        if not needs_conversion(path):
            return None
        label = extension(path).lstrip(".").upper()
        pm = self._placeholders.get(label)
        if pm is None:
            pm = QPixmap(180, 101)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            grad = QLinearGradient(0, 0, 180, 101)
            grad.setColorAt(0, QColor("#e2704a"))
            grad.setColorAt(1, QColor("#b8472b"))
            p.fillRect(pm.rect(), grad)
            font = QFont(QApplication.font().family(), 26)
            font.setWeight(QFont.Bold)
            p.setFont(font)
            outline.text(p, pm.rect(), Qt.AlignCenter, label)
            p.end()
            self._placeholders[label] = pm
        return pm

    def _real(self, path: str):
        """The generated thumbnail (memory or disk cache), else None."""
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
            if p in self._asked or not os.path.exists(p) or self._real(p) is not None:
                continue
            src = p
            if needs_conversion(p):
                src = convert.cached(p)       # slides get a real preview once they've been opened
                if src is None:
                    continue
            self._asked.add(p)
            self._src[src] = p
            self._worker().send({"op": "thumb", "path": src, "width": 180})

    def forget(self, path: str):
        self.memory.pop(path, None)
        self._asked.discard(path)

    def _on_message(self, msg):
        if msg.get("op") != "thumb":
            return
        path = self._src.pop(msg["path"], msg["path"])
        pm = QPixmap()
        if msg["ok"]:
            img = msg["image"]
            pm = QPixmap.fromImage(img)
            f = self._file(path)
            if f:
                pm.save(f, "PNG")
        self.memory[path] = pm       # a null pixmap means "unreadable", so we don't keep retrying
        self.ready.emit(path)


@lru_cache(maxsize=512)
def _shrunk(pm: QPixmap, w: int, h: int) -> QPixmap:
    """pm made w × h with every pixel of it counted (a painter skips most of them when shrinking this much: speckles)."""
    return pm.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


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
        k = p.deviceTransform().m11()                   # screen pixels per px here (the box's zoom, the screen's scale)
        w, h = max(1, round(target.width() * k)), max(1, round(target.height() * k))
        if w < pm.width():
            pm = _shrunk(pm, w, h)
        p.drawPixmap(target, pm, QRectF(pm.rect()))
    else:
        p.setBrush(QColor(226, 220, 208))
        p.drawRoundedRect(target, 2, 2)
    p.restore()

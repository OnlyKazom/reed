"""Quick zoom-and-crossfade between the library and the reader.

Works on snapshots of both views, each fully painted beforehand, so the
animation never shows a half-drawn or empty window.
"""
from PySide6.QtCore import QEasingCurve, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QWidget

DURATION = 180      # ms
ZOOM = 0.035        # how far views scale in/out


class Transition(QWidget):
    finished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.old = self.new = None
        self.forward = True
        self.t = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(DURATION)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._step)
        self._anim.finished.connect(self._done)

    def running(self) -> bool:
        return self._anim.state() == QVariantAnimation.Running

    def run(self, old: QPixmap, new: QPixmap, forward: bool):
        """forward=True zooms "into" the new view (opening a file); False zooms back out."""
        self.old, self.new, self.forward = old, new, forward
        self.t = 0.0
        self._anim.start()

    def finish_now(self):
        if self.running():
            self._anim.stop()
            self._done()

    def _step(self, value):
        self.t = value
        self.update()

    def _done(self):
        self.old = self.new = None
        self.finished.emit()

    def _draw(self, p: QPainter, pm: QPixmap, scale: float, opacity: float):
        if pm is None or opacity <= 0:
            return
        w, h = self.width() * scale, self.height() * scale
        target = QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)
        p.setOpacity(min(opacity, 1.0))
        p.drawPixmap(target, pm, QRectF(pm.rect()))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        t = self.t
        if self.forward:      # library recedes past you, the page comes up to meet you
            old_scale, new_scale = 1 + ZOOM * t, 1 - ZOOM * (1 - t)
        else:                 # the page sinks back, the library settles into place
            old_scale, new_scale = 1 - ZOOM * t, 1 + ZOOM * (1 - t)
        # the incoming view reaches full strength early and the outgoing one clears fast,
        # so there's never a muddy half-and-half frame
        self._draw(p, self.new, new_scale, t * 2.2)
        self._draw(p, self.old, old_scale, 1 - t * 2.0)

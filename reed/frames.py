"""Smooth rounded frames, in glossy black.

Qt's stylesheets draw a rounded border as separate straight edges and corner arcs; with a
see-through colour the pieces overlap and show as dots around every corner. The widgets here
paint their fill and border as one anti-aliased shape instead. Colours come from reed.theme.
"""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QMenu, QSplitter, QSplitterHandle

from reed import theme

SHINE_H = 64           # the shine across a frame's top fades out within this height (or half the frame)


def _glossy(p: QPainter, rect: QRectF, radius: float, opacity: float):
    """Glossy black: dark glass a touch lighter at the top, a soft shine over its upper part fading
    downwards, a bright hairline along the top edge and a faint light edge all round."""
    r = rect.adjusted(0.5, 0.5, -0.5, -0.5)
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    top, bottom = QColor(theme.GLOSS_TOP), QColor(theme.GLOSS_BOTTOM)
    top.setAlphaF(opacity)
    bottom.setAlphaF(opacity)
    body = QLinearGradient(r.topLeft(), r.bottomLeft())
    body.setColorAt(0, top)
    body.setColorAt(min(1.0, 160 / max(r.height(), 1)), bottom)       # deep within the first 160 px
    body.setColorAt(1, bottom)
    p.fillPath(path, body)
    shine_h = min(SHINE_H, r.height() * 0.5)
    shine = QLinearGradient(QPointF(0, r.top()), QPointF(0, r.top() + shine_h))
    shine.setColorAt(0, theme.accent(0.13))
    shine.setColorAt(0.45, theme.accent(0.05))
    shine.setColorAt(1, theme.accent(0.0))
    p.fillPath(path, shine)
    p.strokePath(path, QPen(theme.accent(0.13), 1))
    edge = QLinearGradient(QPointF(r.left(), 0), QPointF(r.right(), 0))     # brightest in the middle
    edge.setColorAt(0, theme.accent(0.0))
    edge.setColorAt(0.5, theme.accent(0.38))
    edge.setColorAt(1, theme.accent(0.0))
    p.save()
    p.setClipPath(path)
    p.setPen(QPen(edge, 1))
    p.drawLine(QPointF(r.left() + radius * 0.6, r.top() + 1), QPointF(r.right() - radius * 0.6, r.top() + 1))
    p.restore()


# kind: (corner radius, opacity) for the glossy ones; the reader's panels float over the pages, so they're
# nearly opaque; the library's columns and side panels let the frosted window show through a little
GLOSSY = {"panel": (14, 0.97), "menu": (10, 1.0), "column": (14, 0.62), "side": (16, 0.62)}


def paint(widget, kind: str):
    p = QPainter(widget)
    p.setRenderHint(QPainter.Antialiasing)
    rect = QRectF(widget.rect())
    if kind in GLOSSY:
        _glossy(p, rect, *GLOSSY[kind])
    elif kind == "group":                   # a group inside a column: just a faint lift
        path = QPainterPath()
        path.addRoundedRect(rect, 10, 10)
        p.fillPath(path, theme.accent(0.045))
    else:
        raise ValueError(kind)


class Frame(QFrame):
    """A QFrame that draws itself as a smooth rounded frame of the given kind (None: nothing)."""

    def __init__(self, kind="panel", parent=None):
        super().__init__(parent)
        self.frame_kind = kind

    def paintEvent(self, event):
        if self.frame_kind:
            paint(self, self.frame_kind)


class Splitter(QSplitter):
    """A splitter whose handle is just the gap between two panels: it shows a slim pill in the frame
    colour while you point at it or drag it."""

    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self.setHandleWidth(14)
        self.setChildrenCollapsible(False)

    def createHandle(self):
        return _SplitterHandle(self.orientation(), self)


class _SplitterHandle(QSplitterHandle):
    def __init__(self, orientation, parent):
        super().__init__(orientation, parent)
        self.setAttribute(Qt.WA_Hover)
        self._down = False

    def mousePressEvent(self, event):
        self._down = True
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self._down = False
        super().mouseReleaseEvent(event)
        self.update()

    def paintEvent(self, event):
        if not (self.underMouse() or self._down):
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(theme.accent(0.85 if self._down else 0.5))
        r = QRectF(self.rect())
        if self.orientation() == Qt.Horizontal:
            h = min(56.0, r.height())
            p.drawRoundedRect(QRectF(r.center().x() - 2, r.center().y() - h / 2, 4, h), 2, 2)
        else:
            w = min(56.0, r.width())
            p.drawRoundedRect(QRectF(r.center().x() - w / 2, r.center().y() - 2, w, 4), 2, 2)


class Menu(QMenu):
    """A popup menu with smooth rounded corners (the window itself is see-through)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("reedMenu", True)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)

    def paintEvent(self, event):
        paint(self, "menu")
        super().paintEvent(event)

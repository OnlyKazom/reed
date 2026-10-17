"""Smooth rounded frames.

Qt's stylesheets draw a rounded border as separate straight edges and corner arcs; with a
see-through colour the pieces overlap and show as dots around every corner. The widgets here
paint their fill and border as one anti-aliased shape instead. Colours come from reed.theme.
"""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QMenu, QSplitter, QSplitterHandle, QToolButton

from reed import theme


def paint_frame(p: QPainter, rect: QRectF, radius: float, fill: QColor, border: QColor = None, width: float = 0.0):
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    r = rect.adjusted(width / 2, width / 2, -width / 2, -width / 2)
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    p.fillPath(path, fill)
    if border is not None and width > 0:
        p.strokePath(path, QPen(border, width))
    p.restore()


def style(kind: str, state: str = ""):
    """(radius, fill, border, border width) for each kind of frame."""
    s = theme.secondary
    if kind == "panel":                     # the reader's floating panels, the help sheet
        return 14, theme.panel_color(), s(0.8), 2
    if kind == "column":                    # library columns and the Recently opened panel
        return 14, s(0.14), s(0.8), 2
    if kind == "side":
        return 16, s(0.14), s(0.8), 2
    if kind == "group":                     # a group inside a column
        return 10, s(0.12), None, 0
    if kind == "menu":
        return 10, QColor(theme.MENU), s(0.85), 2
    if kind == "button":                    # the reader's show-controls button
        fill = {"checked": s(0.55), "hover": s(0.45)}.get(state, theme.panel_color())
        return 11, fill, s(0.85), 2
    raise ValueError(kind)


def paint(widget, kind: str, state: str = ""):
    radius, fill, border, width = style(kind, state)
    p = QPainter(widget)
    paint_frame(p, QRectF(widget.rect()), radius, fill, border, width)


class Frame(QFrame):
    """A QFrame that draws itself as a smooth rounded frame of the given kind (None: nothing)."""

    def __init__(self, kind="panel", parent=None):
        super().__init__(parent)
        self.frame_kind = kind

    def paintEvent(self, event):
        if self.frame_kind:
            paint(self, self.frame_kind)


class FrameButton(QToolButton):
    """A tool button on a smooth rounded frame that lights up on hover and when checked."""

    def paintEvent(self, event):
        state = "checked" if self.isChecked() or self.isDown() else ("hover" if self.underMouse() else "")
        paint(self, "button", state)
        super().paintEvent(event)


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
        p.setBrush(theme.secondary(0.9 if self._down else 0.6))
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

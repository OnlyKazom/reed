"""Smooth rounded frames.

Qt's stylesheets draw a rounded border as separate straight edges and corner arcs; with a
see-through colour the pieces overlap and show as dots around every corner. The widgets here
paint their fill and border as one anti-aliased shape instead. Colours come from reed.theme.
"""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QMenu, QToolButton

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

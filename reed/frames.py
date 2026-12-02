"""Hand-drawn frames: sheets of paper with ink outlines that aren't quite straight.

Each outline is a rounded rectangle whose edge wobbles a little, smoothly, plus a second fainter pencil
line that doesn't quite follow the first, as when an outline is drawn over a sketch. The wobble is seeded
by the frame's kind and size, so a frame looks the same every time it's painted. Colours come from reed.theme.
"""
import math
import random
import zlib
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QMenu, QSplitter, QSplitterHandle

from reed import theme

WOBBLE = 1.3           # how far (px) an outline strays from the straight line: clearly sketched, not messy
STEP = 9.0             # one wobble point every this many px along the edge


@lru_cache(maxsize=256)
def _sketch(w: float, h: float, radius: float, seed: int, amount: float, phase_shift: int = 0) -> QPainterPath:
    """A closed, smoothly wobbling outline of a w × h rounded rectangle (at 0, 0)."""
    base = QPainterPath()
    base.addRoundedRect(QRectF(0, 0, w, h), radius, radius)
    rnd = random.Random(seed * 31 + phase_shift)
    waves = [(rnd.choice((2, 3, 4)), rnd.uniform(0, 2 * math.pi), 0.6), (rnd.choice((7, 9, 11)), rnd.uniform(0, 2 * math.pi), 0.4)]
    n = max(24, int(base.length() / STEP))
    pts = []
    for k in range(n):
        t = base.percentAtLength(base.length() * k / n)
        pt = base.pointAtPercent(t)
        a = math.radians(base.angleAtPercent(t))
        u = 2 * math.pi * k / n
        d = amount * sum(math.sin(f * u + ph) * wt for f, ph, wt in waves)
        pts.append(QPointF(pt.x() + math.sin(a) * d, pt.y() + math.cos(a) * d))
    path = QPainterPath(pts[0] / 2 + pts[-1] / 2)
    for k in range(n):                       # through the midpoints, curving at each point: no corners
        a, b = pts[k], pts[(k + 1) % n]
        path.quadTo(a, (a + b) / 2)
    path.closeSubpath()
    return path


def _sheet(p: QPainter, rect: QRectF, radius: float, opacity: float, seed: int, glass=None):
    """A sheet of paper with an ink outline drawn by hand. glass(p, outline) paints what's behind it, blurred,
    first: the paper is then see-through like frosted glass."""
    r = rect.adjusted(2, 2, -2, -2)          # room for the wobble
    if r.width() < 4 or r.height() < 4:
        return
    outline = _sketch(round(r.width()), round(r.height()), radius, seed, WOBBLE).translated(r.topLeft())
    pencil = _sketch(round(r.width()), round(r.height()), radius, seed, WOBBLE * 1.4, 1).translated(r.topLeft() + QPointF(0.5, 0.6))
    if glass is not None:
        glass(p, outline)
    paper = QColor(theme.SHEET)
    paper.setAlphaF(opacity)
    p.fillPath(outline, paper)
    p.strokePath(pencil, QPen(theme.accent(0.28), 0.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.strokePath(outline, QPen(theme.accent(0.88), 1.35, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))


# kind: corner radius. How solid they all are is yours to set: Settings → Panel transparency (theme.panel_opacity)
SHEETS = {"panel": 12, "menu": 9, "column": 12, "side": 14}


def paint(widget, kind: str):
    p = QPainter(widget)
    p.setRenderHint(QPainter.Antialiasing)
    rect = QRectF(widget.rect())
    if kind in SHEETS:
        # the library's panels lie on the background picture: frosted glass (the reader's float over the pages)
        backdrop = getattr(widget.window(), "backdrop", None) if kind in ("column", "side") else None
        glass = (lambda painter, clip: backdrop.paint_frost(painter, widget, clip)) if backdrop is not None else None
        _sheet(p, rect, SHEETS[kind], theme.panel_opacity, glass=glass, seed=zlib.crc32(f"{kind} {widget.width() // 7} {widget.height() // 7}".encode()) & 0xFFFF)
    elif kind == "group":                   # a group inside a column: just a faint pencil wash
        path = QPainterPath()
        path.addRoundedRect(rect.adjusted(2, 1, -2, -1), 9, 9)
        p.fillPath(path, theme.accent(0.035))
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

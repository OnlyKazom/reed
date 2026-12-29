"""Frames. In the library (and its menus, dialogs, the F1 sheet): night boxes, dark glass with a thin smooth white
edge (paint_box, NightFrame, Menu). In the reader: hand-drawn sheets of paper with ink outlines that aren't quite
straight (Frame).

Each paper outline is a rounded rectangle whose edge wobbles a little, smoothly, plus a second fainter pencil
line that doesn't quite follow the first, as when an outline is drawn over a sketch. The wobble is seeded
by the frame's kind and size, so a frame looks the same every time it's painted. Colours come from reed.theme.
"""
import math
import random
import zlib
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QMenu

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


def _sheet(p: QPainter, rect: QRectF, radius: float, opacity: float, seed: int):
    """A sheet of paper with an ink outline drawn by hand."""
    r = rect.adjusted(2, 2, -2, -2)          # room for the wobble
    if r.width() < 4 or r.height() < 4:
        return
    outline = _sketch(round(r.width()), round(r.height()), radius, seed, WOBBLE).translated(r.topLeft())
    pencil = _sketch(round(r.width()), round(r.height()), radius, seed, WOBBLE * 1.4, 1).translated(r.topLeft() + QPointF(0.5, 0.6))
    paper = QColor(theme.SHEET)
    paper.setAlphaF(opacity)
    p.fillPath(outline, paper)
    p.strokePath(pencil, QPen(theme.accent(0.28), 0.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.strokePath(outline, QPen(theme.accent(0.88), 1.35, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))


def glass_rim(p: QPainter, r: QRectF, radius: float):
    """The edge of a pane of glass: a faint shadow line around it, and a bright rim, brightest top left."""
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    outer = QPainterPath()
    outer.addRoundedRect(r.adjusted(-0.8, -0.8, 0.8, 0.8), radius + 0.8, radius + 0.8)
    p.strokePath(outer, QPen(QColor(0, 0, 0, 46), 1.0))                       # a faint shadow line around it
    rim = QLinearGradient(r.topLeft(), r.bottomRight())
    rim.setColorAt(0, theme.accent_white(0.85))
    rim.setColorAt(0.45, theme.accent_white(0.22))
    rim.setColorAt(1, theme.accent_white(0.5))
    p.strokePath(path, QPen(rim, 1.3))


# kind: corner radius. How solid they all are: theme.panel_opacity
SHEETS = {"panel": 12}


def paint_box(p: QPainter, r: QRectF, radius: float = 12):
    """A box on the night sky: dark glass (a star or two may glimmer through) with a thin smooth white edge."""
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(r.adjusted(1, 1, -1, -1), radius, radius)
    p.fillPath(path, QColor(15, 18, 23, 242))
    p.strokePath(path, QPen(QColor(255, 255, 255, 150), 1.2))


def blurred(img: QImage, radius: float) -> QImage:
    """A Gaussian blur of img (radius in its own pixels)."""
    from PIL import Image, ImageFilter
    img = img.convertToFormat(QImage.Format_RGBA8888)
    im = Image.frombuffer("RGBA", (img.width(), img.height()), bytes(img.constBits()), "raw", "RGBA", img.bytesPerLine(), 1)
    im = im.filter(ImageFilter.GaussianBlur(radius=radius))
    return QImage(im.tobytes(), img.width(), img.height(), 4 * img.width(), QImage.Format_RGBA8888).copy()


def draw_exact(p: QPainter, pm: QPixmap, dpr: float, x: int = 0, y: int = 0):
    """pm's pixels one to one on the screen's, its corner at x, y (in screen pixels) from p's own corner: a plain
    copy, many times faster than letting Qt scale it (which it does on a 120 % screen even at the right size)."""
    pm.setDevicePixelRatio(1.0)
    p.save()
    p.scale(1 / dpr, 1 / dpr)
    p.drawPixmap(x, y, pm)
    p.restore()


def paint(widget, kind: str):
    p = QPainter(widget)
    p.setRenderHint(QPainter.Antialiasing)
    rect = QRectF(widget.rect())
    if kind in SHEETS:
        # (the reader's bars show the page blurred behind them: their paper is a little thinner)
        _sheet(p, rect, SHEETS[kind], theme.panel_opacity * getattr(widget, "paper_factor", 1.0), seed=zlib.crc32(f"{kind} {widget.width() // 7} {widget.height() // 7}".encode()) & 0xFFFF)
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


class NightFrame(QFrame):
    """A QFrame drawn as a night box. Things inside it (fields, buttons, scrollbars) take their night look
    from the "night" property (theme.stylesheet, outline.Field)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("night", True)

    def paintEvent(self, event):
        paint_box(QPainter(self), QRectF(self.rect()))


class Menu(QMenu):
    """A popup menu: a night box with smooth rounded corners (the window itself is see-through)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("reedMenu", True)
        self.setProperty("night", True)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)

    def paintEvent(self, event):
        paint_box(QPainter(self), QRectF(self.rect()), 10)
        super().paintEvent(event)

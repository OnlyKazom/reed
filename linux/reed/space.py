"""The window's background: deep space. A dark blue-black sky (the shade of the user's sketch) full of stars
that drift very slowly; nearer stars are bigger and drift faster than far ones, which gives the sky depth.

Only the little squares around the stars are repainted as they move (never the whole window), and the drift
pauses while the library isn't on screen (reading) or reed isn't the window you're using.

DRIFT is off for now: over the old library screens, repainting what lies on top of the stars 20 times a second
kept reed busy 55–70 % of the time in a big window, which made everything lag (2026-12-04). It's to come back
with the mind map, which can skip stars hidden behind its boxes.
"""
import math
import random
import time

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget

from reed import theme
from reed.frames import draw_exact

TILE_W, TILE_H = 2800, 1700       # the sky repeats every this many px (bigger than most screens: no repeats seen)
DRIFT = False                     # (see above)
FPS = 20                          # stars move well under a pixel per frame: smooth at this rate
# depth layers: (stars per million px², smallest and biggest radius, brightness range, drift px/s)
LAYERS = (
    (150, 0.45, 0.8, (0.25, 0.6), 1.2),     # far: many, tiny, faint, slowest
    (45, 0.7, 1.15, (0.45, 0.85), 2.6),     # middle
    (10, 1.0, 1.6, (0.7, 1.0), 4.5),        # near: few, bigger, bright, with a soft glow
)
DIRECTION = (-0.96, -0.28)        # drift slowly to the left and a little up
TINTS = (QColor(255, 255, 255), QColor(205, 220, 255), QColor(255, 236, 214))     # white, cool blue, warm


class Star:
    __slots__ = ("x", "y", "r", "color", "vx", "vy", "glow", "reach")

    def __init__(self, x, y, r, color, speed, glow):
        self.x, self.y, self.r, self.color, self.glow = x, y, r, color, glow
        self.vx, self.vy = DIRECTION[0] * speed, DIRECTION[1] * speed
        self.reach = math.ceil(r * (4 if glow else 1) + 1.5)        # how far its light goes from its centre


def make_stars(seed: int = 7) -> list:
    """The same sky every time reed starts."""
    rnd = random.Random(seed)
    stars = []
    for density, r0, r1, (b0, b1), speed in LAYERS:
        for _ in range(round(density * TILE_W * TILE_H / 1e6)):
            color = QColor(rnd.choices(TINTS, weights=(8, 2, 1))[0])
            color.setAlphaF(rnd.uniform(b0, b1))
            stars.append(Star(rnd.uniform(0, TILE_W), rnd.uniform(0, TILE_H), rnd.uniform(r0, r1), color,
                              speed, glow=r0 >= 1.0))
    return stars


def sparkle(r: float) -> QPainterPath:
    """A four-pointed star of light (long thin rays across, short ones on the diagonals), centred on 0, 0."""
    path = QPainterPath()
    pts = []
    for k in range(8):
        a = k * math.pi / 4
        reach = r * (2.6 if k % 2 == 0 else 1.25)
        pts.append(QPointF(math.cos(a) * reach, math.sin(a) * reach))
        b = a + math.pi / 8
        pts.append(QPointF(math.cos(b) * r * 0.28, math.sin(b) * r * 0.28))
    path.moveTo(pts[0])
    for pt in pts[1:]:
        path.lineTo(pt)
    path.closeSubpath()
    return path


class Sky(QWidget):
    """Paints the sky; holds the library and the reader on top of it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.stars = make_stars()
        self._last = time.monotonic()
        self.t = 0.0                        # seconds of drift so far (it only counts while the sky is moving)
        self.paused = False                 # set by the main window while the library isn't showing
        self._picture = None                # the whole sky, painted (while it stands still)
        self._shown = []                    # (star, x, y) for every star in the window now
        self._timer = QTimer(self, interval=round(1000 / FPS))
        self._timer.timeout.connect(self._tick)
        if DRIFT:
            self._timer.start()

    def set_paused(self, paused: bool):
        self.paused = paused

    def _place(self):
        """Work out where every star is now: those in the window (more than once if it's wider than the sky)."""
        w, h, t = self.width(), self.height(), self.t
        shown = []
        for s in self.stars:
            x = (s.x + s.vx * t) % TILE_W
            y = (s.y + s.vy * t) % TILE_H
            if x > TILE_W - 10:
                x -= TILE_W                 # (half off the left edge)
            if y > TILE_H - 10:
                y -= TILE_H
            xs = (x,) if w + 10 < TILE_W - 10 else [x + k * TILE_W for k in range(w // TILE_W + 2)]
            ys = (y,) if h + 10 < TILE_H - 10 else [y + k * TILE_H for k in range(h // TILE_H + 2)]
            for px in xs:
                if px < w + 10:
                    for py in ys:
                        if py < h + 10:
                            shown.append((s, px, py))
        self._shown = shown

    @staticmethod
    def _box(x, y, s) -> QRect:
        return QRect(int(x) - s.reach, int(y) - s.reach, 2 * s.reach + 2, 2 * s.reach + 2)

    def _tick(self):
        now = time.monotonic()
        step, self._last = min(now - self._last, 0.2), now
        if self.paused or not self.isVisible() or not self.window().isActiveWindow():
            return                          # (stars stand still while you're in another window: no work)
        before = self._shown
        self.t += step
        self._place()
        for s, x, y in before:              # repaint just around where each star was and is now (under a pixel apart)
            self.update(self._box(x, y, s).adjusted(-1, -1, 1, 1))
        if len(self._shown) != len(before):
            for s, x, y in self._shown:
                self.update(self._box(x, y, s))

    def resizeEvent(self, event):
        self._place()
        super().resizeEvent(event)

    def paintEvent(self, event):
        if DRIFT:
            return self._paint(QPainter(self), event.rect())
        dpr = self.devicePixelRatioF()          # standing still: painted once, then copied
        size = self.size() * dpr
        if self._picture is None or self._picture.size() != size:
            self._picture = QPixmap(size)
            self._picture.setDevicePixelRatio(dpr)
            self._paint(QPainter(self._picture), self.rect())
        draw_exact(QPainter(self), self._picture, dpr)

    def _paint(self, p, clip):
        p.fillRect(clip, theme.SPACE)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        for s, x, y in self._shown:
            if not self._box(x, y, s).intersects(clip):
                continue
            if s.glow:                       # near stars: a soft halo around a bright core
                halo = QRadialGradient(QPointF(x, y), s.r * 4)
                c = QColor(s.color)
                c.setAlphaF(s.color.alphaF() * 0.22)
                halo.setColorAt(0, c)
                c.setAlphaF(0)
                halo.setColorAt(1, c)
                p.setBrush(halo)
                p.drawEllipse(QPointF(x, y), s.r * 4, s.r * 4)
            p.setBrush(s.color)
            p.drawEllipse(QRectF(x - s.r, y - s.r, 2 * s.r, 2 * s.r))

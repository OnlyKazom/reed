"""How a folder looks in search results: a little folder in its colour, with its emoji."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen

from reed import theme


def emoji_font(px: float) -> QFont:
    f = QFont("Noto Color Emoji")
    f.setPixelSize(max(int(px), 6))
    return f


def wash(color) -> QColor:
    """A folder's colour as the sketchbook shows it: a soft watercolour wash of the same hue."""
    h, s, l, _ = QColor(color).getHslF()
    return QColor.fromHslF(max(h, 0.0), s * 0.55, 0.62 + l * 0.18)


def paint_folder(p: QPainter, r: QRectF, color: str, emoji: str = "", lifted: bool = False, open_t: float = None):
    """Draw a folder filling r (keeps its own aspect ratio, centred), inked like the rest of the sketchbook:
    a pale wash of the folder's colour inside ink lines, the back a little paler than the front. open_t
    (0..1, may overshoot a little) opens it on hover: a sheet of paper slides up out of it and the front
    tips forward a touch."""
    t = (1.0 if lifted else 0.0) if open_t is None else open_t
    base = wash(color)
    w = min(r.width(), r.height() * 1.3)
    h = w * 0.76
    x = r.center().x() - w / 2
    y = r.center().y() - h / 2 - 2 * t
    radius = w * 0.10

    def tint(alpha, light=100):
        c = QColor(base).lighter(light)
        c.setAlphaF(max(0.0, min(1.0, alpha)))
        return c

    tab = QPainterPath()
    tab.addRoundedRect(QRectF(x, y, w * 0.40, h * 0.28), radius, radius)
    body = QPainterPath()
    body.addRoundedRect(QRectF(x, y + h * 0.1, w, h * 0.9), radius, radius)
    back = tab.united(body)
    drop = h * 0.07 * t
    front = QPainterPath()
    front.addRoundedRect(QRectF(x, y + h * 0.3 + drop, w, h * 0.7 - drop), radius, radius)

    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    # the back and the sheet only where the glass front doesn't cover them
    around = QPainterPath()
    around.addRect(r.adjusted(-w, -h, w, h))
    p.setClipPath(around.subtracted(front))
    p.setPen(QPen(theme.accent(0.55), max(1.1, w * 0.010)))
    p.setBrush(tint(0.55, 112))
    p.drawPath(back)
    if t > 0.01:
        sheet = QRectF(x + w * 0.12, y + h * 0.32 - h * 0.24 * t, w * 0.76, h * 0.42)
        p.setPen(QPen(theme.accent(0.6 * min(1.0, t * 1.5)), max(0.9, w * 0.008)))
        p.setBrush(QColor(255, 255, 252, int(250 * min(1.0, t * 1.5))))
        p.drawRoundedRect(sheet, radius * 0.5, radius * 0.5)
    p.setClipping(False)
    fr = front.boundingRect()
    grad = QLinearGradient(QPointF(0, fr.top()), QPointF(0, fr.bottom()))
    grad.setColorAt(0, tint(0.95))
    grad.setColorAt(1, tint(0.85, 96))
    p.setBrush(grad)
    p.setPen(QPen(theme.accent(0.88), max(1.3, w * 0.012), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(front)
    if emoji:
        p.setFont(emoji_font(fr.height() * 0.46))
        p.drawText(fr, Qt.AlignCenter, emoji)
    p.restore()

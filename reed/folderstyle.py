"""How a folder looks (colour + emoji) and the dialog for customizing it."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QColorDialog, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QToolButton, QVBoxLayout, QWidget)

from reed import theme
from reed.store import FOLDER_COLORS

EMOJIS = ["", "📚", "📖", "📝", "🧠", "🫀", "🫁", "🦴", "🧬", "🩺", "💊", "🔬",
          "🧪", "🦠", "🩻", "🎓", "📐", "💻", "⚖️", "🌍", "🎨", "🎵", "💡", "⭐"]


def emoji_font(px: float) -> QFont:
    f = QFont("Noto Color Emoji")
    f.setPixelSize(max(int(px), 6))
    return f


def paint_folder(p: QPainter, r: QRectF, color: str, emoji: str = "", lifted: bool = False, open_t: float = None):
    """Draw a see-through glass folder filling r (keeps its own aspect ratio, centred): the panels are
    tinted glass with edges in the folder's colour. open_t (0..1, may overshoot a little) opens it:
    the front tips forward, the papers inside rise, the edges glow."""
    t = (1.0 if lifted else 0.0) if open_t is None else open_t
    base = QColor(color)
    w = min(r.width(), r.height() * 1.3)
    h = w * 0.78
    x = r.center().x() - w / 2
    y = r.center().y() - h / 2 - 2 * t
    radius = w * 0.08
    edge = QColor(base).lighter(125)
    pen_w = max(1.6, w * 0.018)

    def glass(alpha):
        c = QColor(base)
        c.setAlphaF(min(1.0, alpha))
        return c

    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    # soft shadow, spreading as it lifts
    p.setPen(Qt.NoPen)
    for k, a in ((10, 12), (5, 20), (2, 30)):
        k2 = k + 3 * t
        p.setBrush(QColor(0, 0, 0, a))
        p.drawRoundedRect(QRectF(x - k2 / 2, y + h * 0.24 + k2 + 2 * t, w + k2, h * 0.78), radius + k2, radius + k2)
    # back panel with its tab: one outline
    back = QPainterPath()
    back.addRoundedRect(QRectF(x, y, w * 0.42, h * 0.3), radius, radius)
    back.addRoundedRect(QRectF(x, y + h * 0.1, w, h * 0.9), radius, radius)
    back = back.simplified()
    p.setBrush(glass(0.20 + 0.06 * t))
    p.setPen(QPen(glass(0.75), pen_w))
    p.drawPath(back)
    # papers inside: they rise when it opens
    rise = h * 0.14 * t
    for i, (dx, alpha) in enumerate(((0.12, 0.55), (0.08, 0.9))):
        paper = QRectF(x + w * dx, y + h * (0.16 + 0.05 * i) - rise * (1.0 - 0.35 * i), w * (1 - 2 * dx), h * 0.34)
        p.setPen(QPen(QColor(255, 255, 255, int(70 * alpha)), 1))
        p.setBrush(QColor(242, 244, 250, int(235 * alpha)))
        p.drawRoundedRect(paper, radius * 0.6, radius * 0.6)
        if i == 1:                                     # a few lines of "text"
            p.setPen(QPen(QColor(150, 155, 170, 120), max(1.0, w * 0.012), Qt.SolidLine, Qt.RoundCap))
            for k in range(3):
                ly = paper.top() + paper.height() * (0.22 + 0.2 * k)
                p.drawLine(QPointF(paper.left() + paper.width() * 0.12, ly),
                           QPointF(paper.right() - paper.width() * (0.12 + 0.18 * (k == 2)), ly))
    # front panel: tinted glass that tips forward (its top edge drops and widens) as it opens
    drop = h * 0.09 * t
    spread = w * 0.035 * t
    top = y + h * 0.3 + drop
    front = QPainterPath()
    front.moveTo(x - spread + radius, top)
    front.lineTo(x + w + spread - radius, top)
    front.quadTo(x + w + spread, top, x + w + spread * 0.6, top + radius)
    front.lineTo(x + w, y + h - radius)
    front.quadTo(x + w, y + h, x + w - radius, y + h)
    front.lineTo(x + radius, y + h)
    front.quadTo(x, y + h, x, y + h - radius)
    front.lineTo(x - spread * 0.6, top + radius)
    front.quadTo(x - spread, top, x - spread + radius, top)
    grad = QLinearGradient(QPointF(0, top), QPointF(0, y + h))
    grad.setColorAt(0, glass(0.50 + 0.08 * t))
    grad.setColorAt(1, glass(0.30 + 0.06 * t))
    p.setBrush(grad)
    glow = QColor(edge)
    glow.setAlphaF(min(1.0, 0.85 + 0.15 * t))
    p.setPen(QPen(glow, pen_w * (1 + 0.25 * t)))
    p.drawPath(front)
    # a glassy highlight along the top edge
    p.setPen(QPen(QColor(255, 255, 255, int(70 + 60 * t)), 1))
    p.drawLine(QPointF(x - spread + radius * 1.4, top + pen_w), QPointF(x + w + spread - radius * 1.4, top + pen_w))
    if emoji:
        fh = (y + h) - top
        p.setFont(emoji_font(fh * 0.56))
        p.drawText(QRectF(x, top + fh * 0.06, w, fh), Qt.AlignCenter, emoji)
    p.restore()


class FolderPreview(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.color, self.emoji = FOLDER_COLORS[0], ""
        self.setFixedSize(150, 130)

    def paintEvent(self, event):
        paint_folder(QPainter(self), QRectF(self.rect()).adjusted(10, 10, -10, -10), self.color, self.emoji)


class Swatch(QToolButton):
    def __init__(self, color: str):
        super().__init__()
        self.color = color
        self.setCheckable(True)
        self.setFixedSize(28, 28)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(color)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        if self.isChecked():
            p.setPen(QPen(theme.TEXT, 2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))
            r = r.adjusted(2, 2, -2, -2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.color))
        p.drawEllipse(r)


class FolderDialog(QDialog):
    """Create or customize a folder: name, colour, emoji — with a live preview."""

    def __init__(self, parent=None, title="New folder", name="", color=FOLDER_COLORS[0], emoji=""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(460)
        self.preview = FolderPreview()

        self.name = QLineEdit(name, placeholderText="Folder name")
        self.name.selectAll()

        colors = QGridLayout()
        colors.setSpacing(4)
        self.swatches = []
        palette = list(FOLDER_COLORS) + [color]          # last swatch shows a custom colour
        for i, c in enumerate(palette):
            s = Swatch(c)
            s.clicked.connect(lambda _=False, c=c: self.set_color(c))
            colors.addWidget(s, i // 7, i % 7)
            self.swatches.append(s)
        custom = QPushButton("Custom…")
        custom.clicked.connect(self._custom_color)
        colors.addWidget(custom, len(palette) // 7 + 1, 0, 1, 4)

        emojis = QGridLayout()
        emojis.setSpacing(2)
        self.emoji_buttons = []
        for i, e in enumerate(EMOJIS):
            b = QToolButton()
            b.setCheckable(True)
            b.setFixedSize(34, 34)
            b.setCursor(Qt.PointingHandCursor)
            if e:
                b.setText(e)
                b.setFont(emoji_font(18))
            else:
                b.setText("∅")
                b.setToolTip("No emoji")
            b.clicked.connect(lambda _=False, e=e: self.set_emoji(e))
            emojis.addWidget(b, i // 8, i % 8)
            self.emoji_buttons.append((e, b))
        self.emoji_field = QLineEdit(placeholderText="…or type / paste any emoji")
        self.emoji_field.setMaxLength(8)
        self.emoji_field.textEdited.connect(lambda t: self.set_emoji(t.strip(), from_field=True))

        right = QVBoxLayout()
        right.addWidget(QLabel("Name", objectName="dim"))
        right.addWidget(self.name)
        right.addSpacing(8)
        right.addWidget(QLabel("Colour", objectName="dim"))
        right.addLayout(colors)
        right.addSpacing(8)
        right.addWidget(QLabel("Emoji", objectName="dim"))
        right.addLayout(emojis)
        right.addWidget(self.emoji_field)

        top = QHBoxLayout()
        top.addWidget(self.preview, 0, Qt.AlignTop)
        top.addSpacing(10)
        top.addLayout(right, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Create" if title == "New folder" else "Save")
        buttons.button(QDialogButtonBox.Ok).setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.addLayout(top)
        layout.addSpacing(10)
        layout.addWidget(buttons)

        self.set_color(color)
        self.set_emoji(emoji)

    def set_color(self, color: str):
        self.preview.color = color
        custom = self.swatches[-1]
        custom.setVisible(color not in FOLDER_COLORS)
        if color not in FOLDER_COLORS:
            custom.color = color
        for s in self.swatches:
            s.setChecked(s.color == color)
            s.update()
        self.preview.update()

    def _custom_color(self):
        c = QColorDialog.getColor(QColor(self.preview.color), self, "Folder colour")
        if c.isValid():
            self.set_color(c.name())

    def set_emoji(self, emoji: str, from_field=False):
        self.preview.emoji = emoji
        for e, b in self.emoji_buttons:
            b.setChecked(e == emoji)
        if not from_field:
            self.emoji_field.setText(emoji if emoji not in EMOJIS else "")
        self.preview.update()

    def accept(self):
        if not self.name.text().strip():
            self.name.setFocus()
            return
        super().accept()

    def values(self):
        return self.name.text().strip(), self.preview.color, self.preview.emoji

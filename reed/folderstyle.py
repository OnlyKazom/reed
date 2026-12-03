"""How a folder looks (colour + emoji) and the dialog for customizing it."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QColorDialog, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QToolButton, QVBoxLayout, QWidget)

from reed import outline, theme
from reed.store import FOLDER_COLORS

EMOJIS = ["", "📚", "📖", "📝", "🧠", "🫀", "🫁", "🦴", "🧬", "🩺", "💊", "🔬",
          "🧪", "🦠", "🩻", "🎓", "📐", "💻", "⚖️", "🌍", "🎨", "🎵", "💡", "⭐"]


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
            ring = QPainterPath()
            ring.addEllipse(QRectF(self.rect()).adjusted(2, 2, -2, -2))
            outline.line(p, ring, 2)
            r = r.adjusted(2, 2, -2, -2)
        p.setPen(Qt.NoPen)
        p.setBrush(wash(self.color))            # as the folder will show it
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

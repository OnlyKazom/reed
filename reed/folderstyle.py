"""How a folder looks (colour + emoji) and the dialog for customizing it."""
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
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


def paint_folder(p: QPainter, r: QRectF, color: str, emoji: str = "", lifted: bool = False):
    """Draw a folder filling r (keeps its own aspect ratio, centred)."""
    base = QColor(color)
    w = min(r.width(), r.height() * 1.3)
    h = w * 0.78
    x = r.center().x() - w / 2
    y = r.center().y() - h / 2 + (-3 if lifted else 0)
    radius = w * 0.08
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    # soft shadow
    for k, a in ((8, 16), (4, 26), (1, 40)):
        p.setBrush(QColor(0, 0, 0, a))
        p.drawRoundedRect(QRectF(x - k / 2, y + h * 0.2 + k, w + k, h * 0.8), radius + k, radius + k)
    back = QColor(base).darker(170)
    p.setBrush(back)
    p.drawRoundedRect(QRectF(x, y, w * 0.42, h * 0.3), radius, radius)            # tab
    p.drawRoundedRect(QRectF(x, y + h * 0.1, w, h * 0.9), radius, radius)          # back panel
    p.setBrush(QColor(240, 242, 248, 235))
    p.drawRoundedRect(QRectF(x + w * 0.08, y + h * 0.17, w * 0.84, h * 0.5), radius * 0.6, radius * 0.6)  # paper
    front = QRectF(x, y + h * 0.3, w, h * 0.7)
    grad = QLinearGradient(front.topLeft(), front.bottomLeft())
    grad.setColorAt(0, QColor(base).lighter(108))
    grad.setColorAt(1, QColor(base).darker(122))
    p.setBrush(grad)
    p.drawRoundedRect(front, radius, radius)
    p.setPen(QPen(QColor(255, 255, 255, 80), 1))
    p.drawLine(QPointF(front.left() + radius, front.top() + 1), QPointF(front.right() - radius, front.top() + 1))
    if emoji:
        p.setFont(emoji_font(front.height() * 0.58))
        p.drawText(front.adjusted(0, front.height() * 0.06, 0, 0), Qt.AlignCenter, emoji)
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

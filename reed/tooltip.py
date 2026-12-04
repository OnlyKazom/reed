"""Hover labels in reed's own look: a small rounded ink-dark label with light text (instead of Qt's plain white box).

One filter on the whole app catches every tooltip request — widgets' own tooltips and the tooltips of items in
lists and trees (the contents) — and shows them in a Tip.
"""
from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractItemView, QApplication, QWidget

from reed import outline

SHOW_MS = 6000          # a label goes away by itself after this long


class Tip(QWidget):
    """The label: ink-dark, rounded, a faint light rim, white text with a black outline (like all of reed's text)."""

    def __init__(self):
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setProperty("night", True)             # (dark: its text needs no outline)
        self.lines = []
        self._hide = QTimer(self, singleShot=True, interval=SHOW_MS)
        self._hide.timeout.connect(self.hide)

    def show_text(self, text: str, at: QPoint):
        self.lines = text.split("\n")
        fm = QFontMetrics(self.font())
        w = max(fm.horizontalAdvance(line) for line in self.lines) + 24
        h = fm.height() * len(self.lines) + 14
        self.resize(w, h)
        screen = QApplication.screenAt(at) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        x = min(at.x() + 12, area.right() - w - 4)
        y = at.y() + 20 if at.y() + 20 + h < area.bottom() else at.y() - h - 8
        self.move(max(area.left() + 4, x), y)
        self.show()
        self.raise_()
        self.update()
        self._hide.start()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 8, 8)
        p.fillPath(path, QColor(47, 44, 41, 238))
        p.strokePath(path, QPen(QColor(255, 255, 255, 46), 1))
        fm = QFontMetrics(self.font())
        y = 7
        for line in self.lines:
            outline.text(p, QRectF(12, y, self.width() - 24, fm.height()), Qt.AlignLeft | Qt.AlignVCenter, line)
            y += fm.height()


class TipFilter(QObject):
    """Installed on the app: shows tooltips as Tips, and hides them when the pointer moves on."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tip = Tip()

    def eventFilter(self, obj, event):
        t = event.type()
        if t == QEvent.ToolTip and isinstance(obj, QWidget):
            text = obj.toolTip()
            view = obj.parentWidget()
            if not text and isinstance(view, QAbstractItemView) and obj is view.viewport():
                index = view.indexAt(event.pos())
                text = index.data(Qt.ToolTipRole) if index.isValid() else ""
            if text:
                self.tip.show_text(text, event.globalPos())
            else:
                self.tip.hide()
            return True                       # never Qt's own white box
        if t in (QEvent.Leave, QEvent.MouseButtonPress, QEvent.Wheel, QEvent.KeyPress, QEvent.Hide) \
                and self.tip.isVisible() and obj is not self.tip:
            self.tip.hide()
        return False

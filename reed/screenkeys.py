"""On-screen keyboard for the game controller (reed.gamepad): a night box at the bottom of the window. The pad
moves the lit key (d-pad / left stick) and presses it (A); letters go to whatever text field has the focus —
the library search, find in the reader, a rename dialog, the sync login."""
from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QLineEdit, QPlainTextEdit, QTextEdit, QWidget

from reed.frames import paint_box

ROWS = ["1234567890⌫", "qwertyuiop-", "asdfghjkl'⏎", "⇧zxcvbnm,.?", " "]     # the last row: one wide space bar
COLS = 11
KEY, GAP, PAD, HINT = 58, 6, 16, 26
SHIFTED = {"-": "_", "'": "\"", ",": "!", ".": ":", "?": "/"}
HINT_TEXT = "A  type    B  delete    X  space    Start  enter    Y  close"


def editable(w) -> bool:
    """Can you type into w?"""
    if isinstance(w, QLineEdit):
        return not w.isReadOnly()
    if isinstance(w, (QTextEdit, QPlainTextEdit)):
        return not w.isReadOnly()
    return isinstance(w, QAbstractSpinBox)


class ScreenKeys(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setProperty("night", True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedSize(2 * PAD + COLS * KEY + (COLS - 1) * GAP, 2 * PAD + len(ROWS) * KEY + (len(ROWS) - 1) * GAP + HINT)
        self.row, self.col, self.shift = 1, 0, False
        self.hide()
        parent.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize and self.isVisible():
            self.place()
        return False

    def open(self):
        self.place()
        self.show()
        self.raise_()

    def place(self):
        p = self.parentWidget()
        self.move((p.width() - self.width()) // 2, p.height() - self.height() - 24)

    # ------------------------------------------------------------------ the lit key

    def move_by(self, dx: int, dy: int):
        self.row = min(max(self.row + dy, 0), len(ROWS) - 1)     # (the space bar keeps the column to come back to)
        if dx and self.row < len(ROWS) - 1:
            self.col = (self.col + dx) % COLS
        self.update()

    def current(self) -> str:
        return " " if self.row == len(ROWS) - 1 else ROWS[self.row][self.col]

    def press(self):
        k = self.current()
        if k == "⇧":
            self.shift = not self.shift
            self.update()
        elif k == "⌫":
            self.backspace()
        elif k == "⏎":
            self.enter()
        else:
            self.type(self._label(k))
            if self.shift:
                self.shift = False
                self.update()

    def _label(self, k: str) -> str:
        return (k.upper() if k.isalpha() else SHIFTED.get(k, k)) if self.shift else k

    # ------------------------------------------------------------------ typing into the focused field

    def type(self, s: str):
        self._send(0, s)

    def backspace(self):
        self._send(Qt.Key_Backspace)

    def enter(self):
        self._send(Qt.Key_Return)

    def _send(self, key, text=""):
        w = QApplication.focusWidget()
        if w is None:
            return
        for kind in (QEvent.KeyPress, QEvent.KeyRelease):
            QApplication.sendEvent(w, QKeyEvent(kind, key, Qt.NoModifier, text))

    # ------------------------------------------------------------------ drawing

    def _key_rect(self, r: int, c: int) -> QRectF:
        y = PAD + r * (KEY + GAP)
        if r == len(ROWS) - 1:
            return QRectF(PAD, y, COLS * KEY + (COLS - 1) * GAP, KEY)
        return QRectF(PAD + c * (KEY + GAP), y, KEY, KEY)

    def paintEvent(self, event):
        p = QPainter(self)
        paint_box(p, QRectF(self.rect()), 14)
        font = p.font()
        font.setPointSizeF(font.pointSizeF() * 1.3)
        p.setFont(font)
        lit = (self.row, 0 if self.row == len(ROWS) - 1 else self.col)
        for r, keys in enumerate(ROWS):
            for c, k in enumerate(keys):
                rect = self._key_rect(r, c)
                path = QPainterPath()
                path.addRoundedRect(rect, 9, 9)
                on = (r, c) == lit
                if on:
                    p.fillPath(path, QColor(255, 255, 255, 60))
                elif k == "⇧" and self.shift:
                    p.fillPath(path, QColor(255, 255, 255, 28))
                p.strokePath(path, QPen(QColor(255, 255, 255, 230 if on else 70), 1.6 if on else 1.0))
                p.setPen(QColor(255, 255, 255))
                p.drawText(rect, Qt.AlignCenter, "space" if k == " " else self._label(k))
        font.setPointSizeF(font.pointSizeF() / 1.3 * 0.9)
        p.setFont(font)
        p.setPen(QColor(255, 255, 255, 150))
        p.drawText(QRectF(0, self.height() - PAD - HINT + 6, self.width(), HINT), Qt.AlignCenter, HINT_TEXT)

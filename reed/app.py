"""Main window: a translucent backdrop holding the library and the reader."""
import sys

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QStackedWidget, QVBoxLayout, QWidget

from reed import icons, theme


class Backdrop(QWidget):
    """Paints the semi-transparent window background."""

    def __init__(self, opacity: float, parent=None):
        super().__init__(parent)
        self.opacity = opacity

    def paintEvent(self, event):
        p = QPainter(self)
        c = QColor(theme.BACKDROP)
        c.setAlphaF(self.opacity)
        p.fillRect(self.rect(), c)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("reed", "reed")
        self.setWindowTitle("reed")
        self.setWindowIcon(icons.app_icon())
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(1280, 860)

        opacity = float(self.settings.value("opacity", 0.82))
        self.backdrop = Backdrop(opacity)
        self.setCentralWidget(self.backdrop)
        layout = QVBoxLayout(self.backdrop)
        layout.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack)
        self.stack.addWidget(QLabel("reed", alignment=Qt.AlignCenter, objectName="heading"))


def main() -> int:
    QApplication.setApplicationName("reed")
    QApplication.setDesktopFileName("reed")
    app = QApplication(sys.argv)
    theme.apply(app)
    win = MainWindow()
    win.show()
    return app.exec()

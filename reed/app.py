"""Main window: a translucent backdrop holding the library and the reader."""
import os
import sys

from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QKeySequence, QPainter
from PySide6.QtWidgets import (QApplication, QGraphicsOpacityEffect, QMainWindow, QMessageBox, QStackedWidget,
                               QVBoxLayout, QWidget)

from reed import blur, icons, theme
from reed.help import HelpOverlay
from reed.library import LibraryView
from reed.reader import ReaderView, reading_progress


class Backdrop(QWidget):
    """Paints the semi-transparent window background."""

    def __init__(self, opacity: float, parent=None):
        super().__init__(parent)
        self.opacity = opacity

    def set_opacity(self, value: float):
        self.opacity = value
        self.update()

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
        self.setMinimumSize(760, 480)
        geometry = self.settings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)

        self.backdrop = Backdrop(float(self.settings.value("opacity", theme.default_opacity())))
        self.setCentralWidget(self.backdrop)
        layout = QVBoxLayout(self.backdrop)
        layout.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack)

        self.library = LibraryView(self.settings, lambda p: reading_progress(self.settings, p))
        self.reader = ReaderView(self.settings)
        self.stack.addWidget(self.library)
        self.stack.addWidget(self.reader)

        self.library.openRequested.connect(self.open_pdf)
        self.library.opacityChanged.connect(self._set_opacity)
        self.reader.backRequested.connect(self.show_library)
        self.help = HelpOverlay(self.backdrop)
        self.library.helpRequested.connect(self.help.toggle)
        self.reader.helpRequested.connect(self.help.toggle)
        self._fade = None

        for keys, slot in ((["F11"], self.toggle_fullscreen),
                           (["Ctrl+Q"], self.close),
                           (["F1"], self.help.toggle)):
            a = QAction(self)
            a.setShortcuts([QKeySequence(k) for k in keys])
            a.setShortcutContext(Qt.ApplicationShortcut)
            a.triggered.connect(slot)
            self.addAction(a)

        QApplication.instance().installEventFilter(self)

    # ------------------------------------------------------------------ views

    def _switch_to(self, widget):
        if self.stack.currentWidget() is widget:
            return
        self.stack.setCurrentWidget(widget)
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        self._fade = QPropertyAnimation(effect, b"opacity", self)
        self._fade.setDuration(200)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.setEasingCurve(QEasingCurve.OutCubic)
        self._fade.finished.connect(lambda: widget.setGraphicsEffect(None))
        self._fade.start()

    def open_pdf(self, path: str):
        try:
            if not self.reader.open(path):
                return
        except OSError as exc:
            QMessageBox.warning(self, "reed", str(exc))
            return
        recent = [p for p in (self.settings.value("recent", []) or []) if p != path]
        self.settings.setValue("recent", [path] + recent[:29])
        self.setWindowTitle(f"{os.path.basename(path)[:-4]} — reed")
        self._switch_to(self.reader)

    def show_library(self):
        if self.stack.currentWidget() is self.library:
            return
        path = self.reader.path
        self.reader.close_document()
        self.setWindowTitle("reed")
        self._switch_to(self.library)
        if path:
            self.library.reveal(path)
        self.library.grid.setFocus()

    def go_back(self):
        if self.stack.currentWidget() is self.reader:
            self.show_library()
        else:
            self.library.go_up()

    def go_forward(self):
        """Mouse forward button in the library reopens the last read PDF."""
        if self.stack.currentWidget() is self.library:
            recent = [p for p in (self.settings.value("recent", []) or []) if os.path.exists(p)]
            if recent:
                self.open_pdf(recent[0])

    def _set_opacity(self, value: float):
        self.backdrop.set_opacity(value)
        self.settings.setValue("opacity", value)

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    # ------------------------------------------------------------------ events

    def eventFilter(self, obj, event):
        if event.type() == QEvent.MouseButtonPress and self.isActiveWindow():
            if event.button() == Qt.BackButton:
                self.go_back()
                return True
            if event.button() == Qt.ForwardButton:
                self.go_forward()
                return True
        return super().eventFilter(obj, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.help.isVisible():
            self.help.setGeometry(self.backdrop.rect())

    def showEvent(self, event):
        super().showEvent(event)
        self._request_blur(attempts=10)

    def _request_blur(self, attempts):
        # Qt creates the Wayland surface lazily, so retry briefly until it exists
        if not blur.enable(self.windowHandle()) and attempts > 1 and blur.available():
            QTimer.singleShot(50, lambda: self._request_blur(attempts - 1))

    def closeEvent(self, event):
        self.reader.save_state()
        self.settings.setValue("geometry", self.saveGeometry())
        super().closeEvent(event)


def main() -> int:
    QApplication.setApplicationName("reed")
    QApplication.setDesktopFileName("reed")
    app = QApplication(sys.argv)
    theme.apply(app)
    win = MainWindow()
    win.show()
    win.library.grid.setFocus()
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args and os.path.isfile(args[0]):
        win.open_pdf(os.path.abspath(args[0]))
    return app.exec()

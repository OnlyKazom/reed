"""Main window: a paper (or picture) backdrop holding the library and the reader."""
import os
import sys

from PySide6.QtCore import QEvent, QPoint, QRect, QSettings, Qt, Signal
from PySide6.QtGui import QAction, QImage, QKeySequence, QPainter, QPixmap, QRegion
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QProgressBar, QStackedWidget, QVBoxLayout, QWidget)

from reed import convert, icons, theme
from reed.frames import Frame
from reed.formats import display_name, needs_conversion
from reed.help import HelpOverlay
from reed.library import LibraryView, background_path
from reed.reader import ReaderView
from reed.transition import Transition


def frost_radius() -> float:
    """How blurred the picture is behind glass panels (px): Panel transparency 0 % → 40, 70 % → 6."""
    t = min(max(1 - theme.panel_opacity, 0.0), 0.7)
    return 40 - t / 0.7 * 34


class Backdrop(QWidget):
    """The window's background: plain paper, or the picture you chose, at full strength, filling the window.
    It can tell how dark it is behind any spot, so text drawn straight on it can turn white where the picture
    is dark (luminance)."""
    changed = Signal()            # the picture or the window size changed: what's dark may have too

    def __init__(self, parent=None):
        super().__init__(parent)
        self._picture = None
        self._scaled = None
        self._small = None        # a tiny copy of what's painted, to measure brightness from
        self._lum = {}            # brightness already measured, by rect
        self._frost = None        # a much smaller copy: stretched back up it's the blur behind glassy panels
        self.reload()

    def reload(self):
        # (through QImage: QPixmap(path) is cached by file name, and a new picture is saved under the same one)
        pm = QPixmap.fromImage(QImage(background_path())) if os.path.exists(background_path()) else QPixmap()
        self._picture = None if pm.isNull() else pm
        self._scaled = self._small = self._frost = None
        self.update()
        self.changed.emit()

    def resizeEvent(self, event):
        self._scaled = self._small = self._frost = None
        super().resizeEvent(event)
        self.changed.emit()

    def luminance(self, rect: QRect) -> float:
        """How bright the background is under rect (in this widget's coordinates): 0 black … 1 white."""
        if self._picture is None or self.width() <= 0 or self.height() <= 0:
            return theme.PAPER.lightnessF()
        if self._small is None:
            self._lum = {}                                   # the picture as painted, 96 px wide
            w = 96
            h = max(1, round(w * self.height() / self.width()))
            big = self._picture.toImage().scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            self._small = big.copy((big.width() - w) // 2, (big.height() - h) // 2, w, h).convertToFormat(QImage.Format_RGB32)
        key = (rect.x(), rect.y(), rect.width(), rect.height())
        if key not in self._lum:
            self._lum[key] = self._measure(rect)
        return self._lum[key]

    def _measure(self, rect: QRect) -> float:
        img = self._small
        sx, sy = img.width() / self.width(), img.height() / self.height()
        r = QRect(int(rect.left() * sx), int(rect.top() * sy), max(1, int(rect.width() * sx)), max(1, int(rect.height() * sy)))
        r = r.intersected(img.rect())
        if r.isEmpty():
            return theme.PAPER.lightnessF()
        total = n = 0
        for y in range(r.top(), r.bottom() + 1):
            for x in range(r.left(), r.right() + 1):
                c = img.pixelColor(x, y)
                total += 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()
                n += 1
        return total / n

    def has_picture(self) -> bool:
        return self._picture is not None

    def rect_of(self, widget: QWidget) -> QRect:
        """Where widget is over this background (a menu is a window of its own: by its place on screen)."""
        if self.isAncestorOf(widget):
            return QRect(widget.mapTo(self, QPoint(0, 0)), widget.size())
        return QRect(self.mapFromGlobal(widget.mapToGlobal(QPoint(0, 0))), widget.size())

    def refrost(self):
        """The blur's strength changed (Panel transparency): work it out again."""
        self._frost = None
        self.update()

    def paint_frost(self, p: QPainter, widget: QWidget, clip):
        """Paint, into widget (with p, clipped to the path clip), the background picture behind it, blurred:
        the glass of a see-through panel. Does nothing without a picture (plain paper looks the same blurred)."""
        if self._picture is None or self.width() <= 0:
            return
        if self._frost is None:
            self._frost = self._make_frost()
        at = self.rect_of(widget).topLeft()
        p.save()
        p.setClipPath(clip)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(QRect(-at.x(), -at.y(), self.width(), self.height()), self._frost)
        p.restore()

    def _make_frost(self) -> QPixmap:
        """The picture as it covers the window, in device pixels, with a real Gaussian blur (frosted glass).
        A strong blur is worked out on a smaller copy (after it there's no detail left that stretching could
        lose); a light one at full size, so it never looks blocky."""
        from PIL import Image, ImageFilter
        dpr = self.devicePixelRatioF()
        radius = frost_radius() * dpr
        down = min(4.0, max(1.0, radius / 10))
        w, h = max(8, round(self.width() * dpr / down)), max(8, round(self.height() * dpr / down))
        big = self._picture.toImage().scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        small = big.copy((big.width() - w) // 2, (big.height() - h) // 2, w, h).convertToFormat(QImage.Format_RGBA8888)
        im = Image.frombuffer("RGBA", (w, h), bytes(small.constBits()), "raw", "RGBA", small.bytesPerLine(), 1)
        im = im.filter(ImageFilter.GaussianBlur(radius=radius / down))
        data = im.tobytes()
        return QPixmap.fromImage(QImage(data, w, h, 4 * w, QImage.Format_RGBA8888).copy())

    def paintEvent(self, event):
        p = QPainter(self)
        if self._picture is None:
            p.fillRect(self.rect(), theme.PAPER)
            return
        dpr = self.devicePixelRatioF()
        size = self.size() * dpr
        if self._scaled is None or self._scaled.size() != size:       # cover the window, centred (once per size)
            big = self._picture.scaled(size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            self._scaled = big.copy((big.width() - size.width()) // 2, (big.height() - size.height()) // 2,
                                    size.width(), size.height())
            self._scaled.setDevicePixelRatio(dpr)
        p.drawPixmap(0, 0, self._scaled)


class BusyPill(Frame):
    """A small floating note shown while a slide deck is being prepared."""

    def __init__(self, parent):
        super().__init__(parent)
        self.label = QLabel()
        bar = QProgressBar()
        bar.setRange(0, 0)               # busy: no known end
        bar.setTextVisible(False)
        bar.setFixedWidth(140)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 12, 18, 12)
        lay.setSpacing(14)
        lay.addWidget(self.label)
        lay.addWidget(bar)
        self.hide()

    def show_message(self, text):
        self.label.setText(text)
        self.adjustSize()
        self.place()
        self.show()
        self.raise_()

    def place(self):
        p = self.parentWidget()
        self.move((p.width() - self.width()) // 2, p.height() - self.height() - 36)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("reed", "reed")
        self.setWindowTitle("reed")
        self.setWindowIcon(icons.app_icon())
        self.resize(1280, 860)
        self.setMinimumSize(760, 480)
        geometry = self.settings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)

        theme.set_panel_opacity(1 - float(self.settings.value("panel_transparency", 1 - theme.panel_opacity)))
        self.backdrop = Backdrop()
        self.setCentralWidget(self.backdrop)
        layout = QVBoxLayout(self.backdrop)
        layout.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack)

        self.library = LibraryView(self.settings)
        self.reader = ReaderView(self.settings)
        self.stack.addWidget(self.library)
        self.stack.addWidget(self.reader)
        self.transition = Transition()
        self.transition.finished.connect(self._transition_done)
        self.stack.addWidget(self.transition)
        self._target = self.library

        self.library.openRequested.connect(self.open_pdf)
        self.library.panelTransparencyChanged.connect(self._set_panel_transparency)
        self.library.pictureChanged.connect(self.backdrop.reload)
        self.backdrop.changed.connect(self.library.retint)
        self.reader.backRequested.connect(self.show_library)
        self.busy = BusyPill(self.backdrop)
        self._conversion = None
        self.cancel_action = QAction(self)          # Esc cancels a conversion; only active while one runs
        self.cancel_action.setShortcut(QKeySequence("Esc"))
        self.cancel_action.setShortcutContext(Qt.ApplicationShortcut)
        self.cancel_action.setEnabled(False)
        self.cancel_action.triggered.connect(self._cancel_conversion)
        self.addAction(self.cancel_action)
        self.help = HelpOverlay(self.backdrop)
        self.library.helpRequested.connect(self.help.toggle)
        self.reader.helpRequested.connect(self.help.toggle)

        for keys, slot in ((["F11"], self.toggle_fullscreen),
                           (["Ctrl+Q"], self.close),
                           (["F1"], self.help.toggle)):
            a = QAction(self)
            a.setShortcuts([QKeySequence(k) for k in keys])
            a.setShortcutContext(Qt.ApplicationShortcut)
            a.triggered.connect(slot)
            self.addAction(a)

        QApplication.instance().installEventFilter(self)
        from reed.syncbridge import SyncManager
        self.sync = SyncManager(self)                  # syncing with the home server while reed is open
        self.library.sync_btn.attach(self.sync)
        self.sync.start()

    # ------------------------------------------------------------------ views

    def _animations_on(self) -> bool:
        return self.settings.value("animations", True, type=bool) and self.isVisible()

    def _animate_to(self, target, old, new, forward):
        self._target = target
        self.stack.setCurrentWidget(self.transition)
        self.transition.run(old, new, forward)

    def _transition_done(self):
        self.stack.setCurrentWidget(self._target)
        self.reader.canvas.setFocus() if self._target is self.reader else self.library.focus_main()

    def _snapshot_reader(self):
        # a hidden widget only gets its real size when grabbed/shown, so grab once to
        # lay it out, render the visible pages sharp, then take the real snapshot
        self.reader.setGeometry(self.stack.rect())
        self.reader.grab()
        self.reader.canvas.render_visible_now()
        return self.reader.grab()

    def _snapshot_library(self):
        self.library.setGeometry(self.stack.rect())   # the window may have been resized while reading
        self.library.prepare_snapshot()               # lay out freshly rebuilt widgets before grabbing
        return self._grab_on_backdrop(self.library)

    def _grab_on_backdrop(self, w):
        """A picture of w as it looks in the window: over the background picture, not over the plain window colour
        grab() would put behind it (it flashed paper for a moment when a book opened or closed)."""
        dpr = self.devicePixelRatioF()
        pm = QPixmap(w.size() * dpr)
        pm.setDevicePixelRatio(dpr)
        at = w.mapTo(self.backdrop, QPoint(0, 0))
        self.backdrop.render(pm, QPoint(), QRegion(QRect(at, w.size())), QWidget.RenderFlag.DrawWindowBackground)  # just it
        w.render(pm, QPoint(), QRegion(w.rect()), QWidget.RenderFlag.DrawChildren)
        return pm

    def open_pdf(self, path: str):
        """Open any supported file. (Slides are converted to PDF first, in the background.)"""
        self.transition.finish_now()
        self._cancel_conversion()
        if not needs_conversion(path):
            return self._open_now(path)
        converted = convert.cached(path)
        if converted is not None:
            return self._open_now(path, converted)
        if not convert.available():
            QMessageBox.warning(self, "reed", convert.INSTALL_HINT)
            return
        job = self._conversion = convert.Conversion(path, self)
        job.finished.connect(lambda ok, result: self._conversion_done(job, path, ok, result))
        self.busy.show_message(f"Preparing “{display_name(path)}”…    Esc to cancel")
        self.cancel_action.setEnabled(True)
        job.start()

    def _cancel_conversion(self):
        job, self._conversion = self._conversion, None
        self.busy.hide()
        self.cancel_action.setEnabled(False)
        if job is not None:
            job.cancel()
            job.deleteLater()

    def _conversion_done(self, job, path, ok, result):
        if job is not self._conversion:
            return                                   # it was cancelled meanwhile
        self._conversion = None
        self.busy.hide()
        self.cancel_action.setEnabled(False)
        job.deleteLater()
        if not ok:
            QMessageBox.warning(self, "reed", result)
            return
        self.library.thumbs.forget(path)             # the placeholder can now become a real preview
        self.library.thumbs.request([path])
        self._open_now(path, result)

    def _open_now(self, path: str, render_path: str = None):
        try:
            if not self.reader.open(path, render_path):
                return
        except OSError as exc:
            QMessageBox.warning(self, "reed", str(exc))
            return
        recent = [p for p in (self.settings.value("recent", []) or []) if p != path]
        self.settings.setValue("recent", [path] + recent[:29])
        self.setWindowTitle(f"{display_name(path)} — reed")
        if self._animations_on() and self.stack.currentWidget() is self.library:
            self._animate_to(self.reader, self._grab_on_backdrop(self.library), self._snapshot_reader(), forward=True)
        else:
            # Switching sizes the reader; rendering right after (before Qt gets to paint)
            # means the first frame you see already has sharp pages.
            self.stack.setCurrentWidget(self.reader)
            self.reader.canvas.render_visible_now()
            self.reader.canvas.setFocus()

    def show_library(self):
        self.transition.finish_now()
        if self.stack.currentWidget() is not self.reader:
            return
        old = self.reader.grab() if self._animations_on() else None
        path = self.reader.path
        self.reader.close_document()
        self.setWindowTitle("reed")
        if path:
            self.library.reveal(path)
        if old is not None:
            self._animate_to(self.library, old, self._snapshot_library(), forward=False)
        else:
            self.stack.setCurrentWidget(self.library)
            self.library.focus_main()

    def go_back(self):
        self.transition.finish_now()
        if self._conversion is not None:
            return self._cancel_conversion()
        if self.stack.currentWidget() is self.reader:
            self.show_library()
        else:
            self.library.go_up()

    def go_forward(self):
        """Mouse forward button in the library reopens the last file you read."""
        if self.stack.currentWidget() is self.library:
            recent = [p for p in (self.settings.value("recent", []) or []) if os.path.exists(p)]
            if recent:
                self.open_pdf(recent[0])

    def _set_panel_transparency(self, value: float):
        theme.set_panel_opacity(1 - value)
        self.settings.setValue("panel_transparency", value)
        self.backdrop.refrost()
        for w in QApplication.allWidgets():
            w.update()

    # ------------------------------------------------------------------ syncing with the tablet

    def sync_flush(self):
        """A sync is about to read the library: put everything on disk."""
        self.reader.save_state()
        self.settings.sync()

    def sync_reload(self, moved: dict, trashed: list):
        """A sync changed the library on disk: show it."""
        self.settings.sync()
        self.library.store.reload()
        self.library.planner.reload()
        path = self.reader.path
        if path and self.stack.currentWidget() is self.reader:
            if path in trashed:
                self.show_library()                        # the book you had open was deleted on the tablet
            elif path in moved:
                self.reader.path = None                    # renamed / moved on the tablet: reopen it at its new place
                self._open_now(moved[path])

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    # ------------------------------------------------------------------ events

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self.isFullScreen():      # an Esc nothing else wanted leaves full screen
            self.toggle_fullscreen()
            return
        super().keyPressEvent(event)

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
        if self.busy.isVisible():
            self.busy.place()

    def closeEvent(self, event):
        self._cancel_conversion()
        self.reader.save_state()
        self.settings.setValue("geometry", self.saveGeometry())
        self.sync.sync_before_closing()
        super().closeEvent(event)


def main() -> int:
    QApplication.setApplicationName("reed")
    QApplication.setDesktopFileName("reed")
    app = QApplication(sys.argv)
    theme.apply(app)
    from reed.tooltip import TipFilter
    app.installEventFilter(TipFilter(app))       # hover labels in reed's own look
    win = MainWindow()
    win.show()
    win.library.focus_main()
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args and os.path.isfile(args[0]):
        win.open_pdf(os.path.abspath(args[0]))
    return app.exec()

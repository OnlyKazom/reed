"""Main window: a starry sky (reed.space) holding the library and the reader."""
import os
import sys

from PySide6.QtCore import QEvent, QPoint, QRect, QSettings, Qt
from PySide6.QtGui import QAction, QKeySequence, QPixmap, QRegion
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QProgressBar, QStackedWidget, QVBoxLayout, QWidget)

from reed import anim, convert, icons, theme
from reed.frames import NightFrame
from reed.formats import display_name, needs_conversion
from reed.help import HelpOverlay
from reed.library import LibraryView
from reed.reader import ReaderView
from reed.space import Sky
from reed.transition import Transition

DRAG_BAND = 40       # px: pressing the empty map this close to the top of the window moves the window…
PAGE_DRAG_BAND = 10  # …and the page only this close (so text near the top can still be selected)


class BusyPill(NightFrame):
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
        self.setWindowFlag(Qt.FramelessWindowHint)     # no title bar: reed has its own minimise / full screen / close
        self.resize(1280, 860)
        self.setMinimumSize(760, 480)
        geometry = self.settings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)

        self.backdrop = Sky()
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
        self.stack.currentChanged.connect(lambda _: self.backdrop.set_paused(self.stack.currentWidget() is not self.library))

        self.library.openRequested.connect(self.open_pdf)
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
        """A picture of w as it looks in the window: over the sky, not over the plain window colour grab() would
        put behind it (it flashed paper for a moment when a book opened or closed)."""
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

    def go_forward(self):
        """Mouse forward button in the library reopens the last file you read."""
        if self.stack.currentWidget() is self.library:
            recent = [p for p in (self.settings.value("recent", []) or []) if os.path.exists(p)]
            if recent:
                self.open_pdf(recent[0])

    # ------------------------------------------------------------------ syncing with the tablet

    def sync_flush(self):
        """A sync is about to read the library: put everything on disk."""
        self.reader.save_state()
        self.settings.sync()

    def sync_reload(self, moved: dict, trashed: list):
        """A sync changed the library on disk: show it."""
        self.settings.sync()
        self.library.store.reload()
        self.library.map.reload_places()                   # stars and boxes the tablet moved, icons it changed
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

    def _drags_window(self, obj, event) -> bool:
        """A left press on the window's "title bar": the empty map near the top, the page's top edge, or the
        reader toolbar's empty space (its buttons and fields keep their clicks)."""
        if event.button() != Qt.LeftButton or self.isFullScreen() or not isinstance(obj, QWidget) \
                or obj.window() is not self:
            return False
        if obj is self.reader.bar:
            return True
        y = obj.mapTo(self, event.position().toPoint()).y()
        if obj is self.library.map:
            pt = event.position()
            return y < DRAG_BAND and self.library.map.box_at(pt) is None and self.library.map.star_at(pt) is None
        return obj is self.reader.canvas.viewport() and y < PAGE_DRAG_BAND

    def _start_move(self):
        self.windowHandle().startSystemMove()          # the window manager takes it from here (also out of a tile)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.MouseButtonPress and self._drags_window(obj, event):
            self._start_move()
            return True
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
    anim.smooth(app)
    from reed.tooltip import TipFilter
    app.installEventFilter(TipFilter(app))       # hover labels in reed's own look
    win = MainWindow()
    win.show()
    win.library.focus_main()
    from reed import gamepad
    win.gamepad = gamepad.start(win)             # a game controller, if one is plugged in (now or later)
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args and os.path.isfile(args[0]):
        win.open_pdf(os.path.abspath(args[0]))
    return app.exec()

"""Esc and full screen, on the whole window, in a temp sandbox (its own config, data, documents and runtime dir)."""
import os
import sys
import tempfile
import time
import unittest

SANDBOX = tempfile.mkdtemp(prefix="reed-fullscreen-test-", dir=os.path.expanduser("~/.cache"))
for var in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR"):
    os.environ[var] = os.path.join(SANDBOX, var.lower())        # never the real library, settings or the open app's socket
    os.makedirs(os.environ[var], mode=0o700)
with open(os.path.join(os.environ["XDG_CONFIG_HOME"], "user-dirs.dirs"), "w") as f:
    f.write(f'XDG_DOCUMENTS_DIR="{SANDBOX}/documents"\n')
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pymupdf
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from reed import theme
from reed.app import MainWindow

app = QApplication.instance() or QApplication([])
theme.apply(app)
QSettings("reed", "reed").setValue("animations", False)


def settle(ms=300):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


class FullScreenTest(unittest.TestCase):
    def setUp(self):
        self.win = MainWindow()
        self.win.show()
        self.win.showFullScreen()
        settle()
        self.assertTrue(self.win.isFullScreen())

    def tearDown(self):
        self.win.close()
        settle(100)

    def open_book(self):
        path = os.path.join(SANDBOX, "book.pdf")
        doc = pymupdf.open()
        doc.new_page().insert_text((72, 72), "a page")
        doc.save(path)
        self.win.open_pdf(path)
        settle(800)
        self.assertIs(self.win.stack.currentWidget(), self.win.reader)

    def test_the_window_has_no_title_bar(self):
        self.assertTrue(self.win.windowFlags() & Qt.FramelessWindowHint)

    def test_esc_in_the_library_leaves_full_screen(self):
        self.win.library.focus_main()
        QTest.keyClick(QApplication.focusWidget() or self.win.library, Qt.Key_Escape)
        self.assertFalse(self.win.isFullScreen())

    def test_esc_while_reading_leaves_full_screen_and_the_book_stays_open(self):
        self.open_book()
        QTest.keyClick(self.win.reader.canvas, Qt.Key_Escape)
        self.assertFalse(self.win.isFullScreen())
        self.assertIs(self.win.stack.currentWidget(), self.win.reader)
        for _ in range(3):                                   # out of full screen, Esc goes on as before: back to the library
            QTest.keyClick(self.win.reader.canvas, Qt.Key_Escape)
            settle(100)
        self.assertIs(self.win.stack.currentWidget(), self.win.library)

    def test_an_open_find_bar_closes_first(self):
        self.open_book()
        self.win.reader.show_find()
        settle(100)
        QTest.keyClick(self.win.reader.find_field, Qt.Key_Escape)
        self.assertFalse(self.win.reader._find_open)
        self.assertTrue(self.win.isFullScreen())
        QTest.keyClick(self.win.reader.canvas, Qt.Key_Escape)
        self.assertFalse(self.win.isFullScreen())


class WindowDragTest(unittest.TestCase):
    """No title bar: pressing the top of the window moves it (through the window manager)."""

    def setUp(self):
        self.win = MainWindow()
        self.win.show()
        self.win.showNormal()
        settle()
        self.moves = 0
        self.win._start_move = lambda: setattr(self, "moves", self.moves + 1)

    def tearDown(self):
        self.win.close()
        settle(100)

    def press(self, widget, x, y):
        from PySide6.QtCore import QPoint
        QTest.mousePress(widget, Qt.LeftButton, Qt.NoModifier, QPoint(x, y))
        QTest.mouseRelease(widget, Qt.LeftButton, Qt.NoModifier, QPoint(x, y))
        settle(50)

    def test_the_empty_map_at_the_top_moves_the_window_and_lower_down_it_doesnt(self):
        self.press(self.win.library.map, 200, 15)
        self.assertEqual(self.moves, 1)
        self.press(self.win.library.map, 200, 200)
        self.assertEqual(self.moves, 1)

    def test_the_window_buttons_keep_their_clicks(self):
        from PySide6.QtCore import QPoint
        b = self.win.library.win_buttons[0]                 # minimise
        QTest.mousePress(b, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
        self.assertTrue(b.isDown())
        self.assertEqual(self.moves, 0)

    def test_in_full_screen_nothing_moves(self):
        self.win.showFullScreen()
        settle()
        self.press(self.win.library.map, 200, 15)
        self.assertEqual(self.moves, 0)

    def test_the_readers_toolbar_and_the_pages_top_edge_move_the_window(self):
        path = os.path.join(SANDBOX, "drag.pdf")
        doc = pymupdf.open()
        doc.new_page().insert_text((72, 72), "a page")
        doc.save(path)
        self.win.open_pdf(path)
        settle(800)
        vp = self.win.reader.canvas.viewport()
        self.press(vp, 300, 200)                            # the page: no
        self.assertEqual(self.moves, 0)
        self.press(vp, 300, 3)                              # its very top edge: yes
        self.assertEqual(self.moves, 1)
        self.win.reader.set_ui_visible(True)
        settle(400)
        self.press(self.win.reader.bar, self.win.reader.bar.width() // 2, 5)
        self.assertEqual(self.moves, 2)


if __name__ == "__main__":
    unittest.main()

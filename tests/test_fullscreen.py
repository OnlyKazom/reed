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


if __name__ == "__main__":
    unittest.main()

"""The reader, on the whole window, in a temp sandbox (its own config, data, documents and runtime dir)."""
import os
import sys
import tempfile
import time
import unittest

SANDBOX = tempfile.mkdtemp(prefix="reed-reader-test-", dir=os.path.expanduser("~/.cache"))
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


def settle(ms=300, until=None):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end and not (until and until()):
        app.processEvents()
        time.sleep(0.005)


def make_pdf(name, sizes, toc=None, text=None):
    path = os.path.join(SANDBOX, name)
    doc = pymupdf.open()
    for k, (w, h) in enumerate(sizes):
        page = doc.new_page(width=w, height=h)
        page.insert_text((72, 72), (text or {}).get(k, f"page {k + 1}"), fontsize=14)
    if toc:
        doc.set_toc(toc)
    doc.save(path)
    return path


class ReaderTest(unittest.TestCase):
    def setUp(self):
        self.win = MainWindow()
        self.win.resize(1200, 800)
        self.win.show()
        settle()
        self.reader = self.win.reader
        self.canvas = self.reader.canvas

    def tearDown(self):
        self.win.close()
        settle(100)

    def open(self, path):
        self.win.open_pdf(path)
        settle(800)
        self.assertIs(self.win.stack.currentWidget(), self.reader)

    # ------------------------------------------------------------------ contents

    def contents_book(self):
        return make_pdf("contents.pdf", [(612, 792)] * 6, toc=[
            [1, "Part one", 2],
            [2, "Early section", 2],
            [2, "Mid-page section", 3, {"kind": pymupdf.LINK_GOTO, "page": 2, "to": pymupdf.Point(0, 500)}],
            [1, "Part two (no page of its own)", -1],
            [2, "First chapter of part two", 5],
        ])

    def item(self, title):
        return self.reader.toc.findItems(title, Qt.MatchExactly | Qt.MatchRecursive, 0)[0]

    def test_a_chapter_without_a_page_goes_to_its_first_sub_chapter(self):
        self.open(self.contents_book())
        part_two = self.item("Part two (no page of its own)")
        self.assertEqual(part_two.text(1), "5")
        self.reader._toc_clicked(part_two, 0)
        settle(100)
        self.assertEqual(self.canvas.current_page(), 4)

    def test_a_sub_chapter_in_the_middle_of_a_page_shows_its_heading(self):
        self.open(self.contents_book())
        self.canvas.go_to_page(2)                    # already on that page: the click must still move to the heading
        settle(100)
        before = self.canvas.verticalScrollBar().value()
        self.reader._toc_clicked(self.item("Mid-page section"), 0)
        settle(100)
        r = self.canvas._rects[2]
        heading = r.top() + 500 * self.canvas.zoom
        top = self.canvas.verticalScrollBar().value()
        self.assertGreater(top, before)
        self.assertTrue(top < heading < top + self.canvas.viewport().height() / 3)

    def test_left_click_on_the_fold_arrow_goes_to_the_chapter(self):
        self.open(self.contents_book())
        self.reader.set_ui_visible(True)
        self.reader.toc_btn.setChecked(True)
        settle(400)
        part_two = self.item("Part two (no page of its own)")
        rect = self.reader.toc.visualItemRect(part_two)
        QTest.mouseClick(self.reader.toc.viewport(), Qt.LeftButton, pos=rect.topLeft() + type(rect.topLeft())(-9, rect.height() // 2))
        settle(300)
        self.assertEqual(self.canvas.current_page(), 4)
        self.assertFalse(part_two.isExpanded())
        self.assertFalse(self.reader.toc_btn.isChecked())


if __name__ == "__main__":
    unittest.main()

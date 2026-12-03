"""The window background: plain paper, or a picture you choose, in a temp sandbox (its own config, data, documents)."""
import os
import sys
import tempfile
import time
import unittest

SANDBOX = tempfile.mkdtemp(prefix="reed-background-test-", dir=os.path.expanduser("~/.cache"))
for var in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR"):
    os.environ[var] = os.path.join(SANDBOX, var.lower())        # never the real library, settings or the open app's socket
    os.makedirs(os.environ[var], mode=0o700)
with open(os.path.join(os.environ["XDG_CONFIG_HOME"], "user-dirs.dirs"), "w") as f:
    f.write(f'XDG_DOCUMENTS_DIR="{SANDBOX}/documents"\n')
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QFileDialog

from reed import theme
from reed.app import MainWindow
from reed.library import background_path

app = QApplication.instance() or QApplication([])
theme.apply(app)


def settle(ms=300):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


class BackgroundTest(unittest.TestCase):
    def setUp(self):
        self.win = MainWindow()
        self.win.resize(900, 600)
        self.win.show()
        settle()

    def tearDown(self):
        self.win.close()
        settle(100)

    def corner(self):
        """The backdrop's colour in an empty spot (top left, under the heading's margin)."""
        return self.win.backdrop.grab().toImage().pixelColor(4, 4)

    def test_plain_paper_until_a_picture_is_chosen_then_back_to_paper(self):
        self.assertEqual(self.corner().rgb(), theme.PAPER.rgb())
        picture = os.path.join(SANDBOX, "sky.png")
        img = QImage(300, 200, QImage.Format_RGB32)
        img.fill(QColor(20, 90, 200))
        img.save(picture)
        chosen = QFileDialog.getOpenFileName
        QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (picture, ""))
        try:
            self.win.library._choose_picture()
        finally:
            QFileDialog.getOpenFileName = chosen
        settle()
        self.assertTrue(os.path.exists(background_path()), "a copy is kept in reed's own folder")
        os.remove(picture)                                      # the original can go: the copy stays
        self.assertEqual(self.corner().name(), QColor(20, 90, 200).name(), "the picture shows at full strength")
        self.win.library.panelTransparencyChanged.emit(0.5)      # the slider: how see-through the panels are
        self.assertAlmostEqual(theme.panel_opacity, 0.5)
        self.win.library.panelTransparencyChanged.emit(0.12)
        self.win.library._remove_picture()
        settle()
        self.assertFalse(os.path.exists(background_path()))
        self.assertEqual(self.corner().rgb(), theme.PAPER.rgb())

    def use_picture(self, color):
        picture = os.path.join(SANDBOX, "picture.png")
        img = QImage(300, 200, QImage.Format_RGB32)
        img.fill(color)
        img.save(picture)
        chosen = QFileDialog.getOpenFileName
        QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (picture, ""))
        try:
            self.win.library._choose_picture()
        finally:
            QFileDialog.getOpenFileName = chosen
        settle()

    def test_text_is_white_with_a_black_outline_on_paper_and_on_any_picture(self):
        lib = self.win.library
        lib.search.setText("anatomy")
        settle()

        def outlined(widget):
            """Pure white (the text) and black (its outline) both show: paper and pictures are neither."""
            img = widget.grab().toImage()
            light = dark = False
            for y in range(img.height()):
                for x in range(img.width()):
                    c = img.pixelColor(x, y)
                    light = light or (c.alpha() > 200 and c.lightness() > 250)
                    dark = dark or (c.alpha() > 200 and c.lightness() < 25)
            return light and dark

        def check(where):
            menu = lib._settings_menu()
            menu.popup(lib.mapToGlobal(lib.rect().center()))
            settle()
            for name, w in (("heading", lib.title), ("search field", lib.search), ("menu", menu)):
                self.assertTrue(outlined(w), f"{name} {where}")
            menu.close()
            self.assertEqual(lib.title.styleSheet(), "", "nothing switches colour with what's behind it")

        check("on plain paper")
        self.use_picture(QColor(15, 18, 30))                     # a dark picture
        check("over a dark picture")
        self.use_picture(QColor(235, 230, 215))                  # a light one
        check("over a light picture")
        lib.search.clear()
        self.win.library._remove_picture()
        settle()

    def test_opening_and_closing_a_book_keeps_the_picture_behind_the_library(self):
        import pymupdf
        self.win.settings.setValue("animations", True)
        self.use_picture(QColor(20, 90, 200))
        book = os.path.join(SANDBOX, "book.pdf")
        doc = pymupdf.open()
        doc.new_page()
        doc.save(book)
        blue = QColor(20, 90, 200).name()

        def corner(pm):                                           # an empty spot of the library: bottom left
            img = pm.toImage()
            return img.pixelColor(6, img.height() - 6).name()

        self.win.open_pdf(book)
        self.assertTrue(self.win.transition.running())
        self.assertEqual(corner(self.win.transition.old), blue, "the library fading out is on the picture, not paper")
        settle(800)
        self.win.show_library()
        self.assertTrue(self.win.transition.running())
        self.assertEqual(corner(self.win.transition.new), blue, "the library coming back is on the picture, not paper")
        settle(500)
        self.win.library._remove_picture()
        settle()


if __name__ == "__main__":
    unittest.main()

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
        c = self.corner()
        self.assertGreater(c.blue(), c.red() + 40, f"the blue picture shows, under a paper wash: {c.name()}")
        self.win.library.pictureFadeChanged.emit(0.85)          # more fade: closer to paper
        settle(100)
        self.assertGreater(self.corner().red(), c.red())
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

    def test_text_on_the_background_turns_white_over_a_dark_picture(self):
        lib = self.win.library
        self.assertFalse(lib.dark_behind(lib.title))
        lib.pictureFadeChanged.emit(0.35)                        # the usual fade (the test before may have left it high)
        self.use_picture(QColor(15, 18, 30))                     # night: even under the paper wash it's dark
        self.assertTrue(lib.dark_behind(lib.title))
        self.assertIn(theme.ON_DARK.name(), lib.title.styleSheet())
        self.assertTrue(lib.search.property("onDark"))
        self.use_picture(QColor(235, 230, 215))                  # a light picture: back to ink
        self.assertFalse(lib.dark_behind(lib.title))
        self.assertEqual(lib.title.styleSheet(), "")
        self.assertFalse(lib.search.property("onDark"))
        self.win.library._remove_picture()
        settle()


if __name__ == "__main__":
    unittest.main()

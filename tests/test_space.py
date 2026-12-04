"""The window background: a starry night sky, in a temp sandbox (its own config, data, documents)."""
import os
import sys
import tempfile
import time
import unittest

SANDBOX = tempfile.mkdtemp(prefix="reed-space-test-", dir=os.path.expanduser("~/.cache"))
for var in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR"):
    os.environ[var] = os.path.join(SANDBOX, var.lower())        # never the real library, settings or the open app's socket
    os.makedirs(os.environ[var], mode=0o700)
with open(os.path.join(os.environ["XDG_CONFIG_HOME"], "user-dirs.dirs"), "w") as f:
    f.write(f'XDG_DOCUMENTS_DIR="{SANDBOX}/documents"\n')
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from collections import Counter

from PySide6.QtWidgets import QApplication

from reed import theme
from reed.app import MainWindow

app = QApplication.instance() or QApplication([])
theme.apply(app)


def settle(ms=300):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def bright_pixels(img, x0=0, y0=0, w=None, h=None):
    """Where the stars are: pixels clearly lighter than the sky."""
    w, h = w or img.width(), h or img.height()
    return {(x, y) for y in range(y0, y0 + h) for x in range(x0, x0 + w) if img.pixelColor(x, y).lightness() > 70}


class SpaceTest(unittest.TestCase):
    def setUp(self):
        self.win = MainWindow()
        self.win.resize(900, 600)
        self.win.show()
        settle()
        self.sky = self.win.backdrop

    def tearDown(self):
        self.win.close()
        settle(100)

    def test_dark_sky_full_of_stars(self):
        img = self.sky.grab().toImage()
        colours = Counter(img.pixelColor(x, y).rgb() for y in range(0, img.height(), 3) for x in range(0, img.width(), 3))
        self.assertEqual(colours.most_common(1)[0][0], theme.SPACE.rgb(), "the sky is the sketch's blue-black")
        self.assertGreater(len(bright_pixels(img)), 40, "there are stars")

    def test_stars_stand_still(self):
        """(Drifting made the old library screens lag: it's off until the mind map.)"""
        self.win.activateWindow()
        before = [(x, y) for _, x, y in self.sky._shown]
        settle(400)
        self.assertEqual(self.sky.t, 0.0)
        self.assertEqual([(x, y) for _, x, y in self.sky._shown], before)

    def test_opening_and_closing_a_book_keeps_the_sky_behind_the_library(self):
        import pymupdf
        self.win.settings.setValue("animations", True)
        book = os.path.join(SANDBOX, "book2.pdf")
        doc = pymupdf.open()
        doc.new_page()
        doc.save(book)

        def mostly_sky(pm):                                      # the library's empty bottom-left strip
            img = pm.toImage()
            row = [img.pixelColor(x, img.height() - 4).rgb() for x in range(0, 200, 2)]
            return Counter(row).most_common(1)[0][0] == theme.SPACE.rgb()

        self.win.open_pdf(book)
        self.assertTrue(self.win.transition.running())
        self.assertTrue(mostly_sky(self.win.transition.old), "the library fading out is on the sky, not paper")
        settle(800)
        self.win.show_library()
        self.assertTrue(self.win.transition.running())
        self.assertTrue(mostly_sky(self.win.transition.new), "the library coming back is on the sky, not paper")
        settle(500)

    def test_library_text_is_plain_white_without_a_black_outline(self):
        lib = self.win.library
        lib.search.setText("anatomy")
        lib.search.show()
        settle()

        def looks(widget):
            img = widget.grab().toImage()
            light = black = 0
            for y in range(img.height()):
                for x in range(img.width()):
                    c = img.pixelColor(x, y)
                    light += c.alpha() > 200 and c.lightness() > 250
                    black += c.alpha() > 200 and c.lightness() < 8         # (the boxes themselves are a little lighter)
            return light, black

        menu = lib._settings_menu()
        menu.popup(lib.mapToGlobal(lib.rect().center()))
        settle()
        for name, w in (("recently opened", lib.recent_panel), ("search field", lib.search), ("menu", menu)):
            light, black = looks(w)
            self.assertGreater(light, 5, f"{name}: white text")
            self.assertLess(black, 25, f"{name}: no black outline round its text (outlined text has hundreds)")
        menu.close()


if __name__ == "__main__":
    unittest.main()

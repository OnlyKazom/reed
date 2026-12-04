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

    def test_stars_drift_slowly_and_stop_while_reading(self):
        self.win.activateWindow()
        settle(100)
        t0 = self.sky.t
        before = {id(s): (x, y) for s, x, y in self.sky._shown}
        settle(600)
        self.assertGreater(self.sky.t - t0, 0.3, "the sky moves on its own")
        after = {id(s): (x, y) for s, x, y in self.sky._shown}
        moved = [abs(after[k][0] - before[k][0]) for k in before if k in after]
        moved = [m for m in moved if m < 100]                    # (not one that went round to the other side)
        self.assertTrue(moved and max(moved) < 10, "…slowly: a few px a second at most")
        self.assertTrue(any(m > 0.1 for m in moved))

        import pymupdf
        book = os.path.join(SANDBOX, "book.pdf")
        doc = pymupdf.open()
        doc.new_page()
        doc.save(book)
        self.win.settings.setValue("animations", False)
        self.win.open_pdf(book)
        settle(200)
        self.assertTrue(self.sky.paused, "no drifting behind the reader")
        t = self.sky.t
        settle(300)
        self.assertEqual(self.sky.t, t)
        self.win.show_library()
        settle(200)
        self.assertFalse(self.sky.paused)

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

    def test_text_is_white_with_a_black_outline(self):
        lib = self.win.library
        lib.search.setText("anatomy")
        settle()

        def outlined(widget):
            img = widget.grab().toImage()
            light = dark = False
            for y in range(img.height()):
                for x in range(img.width()):
                    c = img.pixelColor(x, y)
                    light = light or (c.alpha() > 200 and c.lightness() > 250)
                    dark = dark or (c.alpha() > 200 and c.lightness() < 25)
            return light and dark

        menu = lib._settings_menu()
        menu.popup(lib.mapToGlobal(lib.rect().center()))
        settle()
        for name, w in (("heading", lib.title), ("search field", lib.search), ("menu", menu)):
            self.assertTrue(outlined(w), name)
        menu.close()


if __name__ == "__main__":
    unittest.main()

"""The folder board, on the whole window, in a temp sandbox (its own config, data, documents and runtime dir)."""
import os
import sys
import tempfile
import time
import unittest

SANDBOX = tempfile.mkdtemp(prefix="reed-board-test-", dir=os.path.expanduser("~/.cache"))
for var in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR"):
    os.environ[var] = os.path.join(SANDBOX, var.lower())        # never the real library, settings or the open app's socket
    os.makedirs(os.environ[var], mode=0o700)
with open(os.path.join(os.environ["XDG_CONFIG_HOME"], "user-dirs.dirs"), "w") as f:
    f.write(f'XDG_DOCUMENTS_DIR="{SANDBOX}/documents"\n')
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pymupdf
from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QApplication

from reed import theme
from reed.app import MainWindow
from reed.board import _Crossfade

app = QApplication.instance() or QApplication([])
theme.apply(app)


def settle(ms=300, until=None):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end and not (until and until()):
        app.processEvents()
        time.sleep(0.005)


def seen(im, x, y):
    """A pixel as it shows over whatever is behind the window: its colour weighted by how opaque it is."""
    c = im.pixelColor(x, y)
    return tuple(round(v * c.alpha() / 255) for v in (c.red(), c.green(), c.blue())) + (c.alpha(),)


class NewGroupTest(unittest.TestCase):
    def setUp(self):
        self.win = MainWindow()
        self.was = self.win.settings.value("animations", True, type=bool)
        self.win.settings.setValue("animations", True)
        self.win.resize(1100, 700)
        self.win.show()
        settle()
        self.lib = self.win.library
        self.fid = self.lib.store.add_folder("Medicine")["id"]
        paths = []
        for k in range(3):
            paths.append(os.path.join(SANDBOX, f"lecture {k + 1}.pdf"))
            doc = pymupdf.open()
            doc.new_page().insert_text((72, 72), f"lecture {k + 1}")
            doc.save(paths[-1])
        self.lib.store.place_files(self.fid, paths)
        self.lib.open_folder(self.fid)
        settle(5000, until=lambda: all(self.lib.thumbs.get(p) is not None for p in self.lib.store.files(self.lib.store.folder(self.fid))))
        settle(300)

    def tearDown(self):
        self.win.settings.setValue("animations", self.was)
        self.win.close()
        settle(100)

    def test_a_new_group_comes_in_without_the_board_flickering_or_a_gap_under_it(self):
        board = self.lib.board
        vp = board.scroll.viewport()
        self.lib.store.add_group(self.fid, 0, "Week 1")
        settle(1000, until=lambda: vp.findChild(_Crossfade) is not None and vp.findChild(_Crossfade).new is not None)
        cover = vp.findChild(_Crossfade)
        frames = []
        for t in (0.02, 0.05, 0.1, 0.2, 0.3, 0.45, 0.6, 0.8):          # the animation's frames, by how far along it is
            cover.t = t
            frames.append((t, cover.grab().toImage()))
        settle(1000, until=lambda: vp.findChild(_Crossfade) is None)
        end = board.grab(QRect(-board.x(), -board.y(), vp.width(), vp.height())).toImage()
        first, new = board.columns[0].groups
        files = QRect(first.mapTo(vp, QPoint(0, 0)), first.size())
        slot = QRect(new.mapTo(vp, QPoint(0, 0)), new.size())
        col = board.columns[0]
        below = col.mapTo(vp, QPoint(col.width() // 2, col.height() - 40))   # the column's own colour, under everything
        column_alpha = end.pixelColor(below).alpha()
        for t, im in frames:
            for x in range(files.left(), files.right(), 7):
                for y in range(files.top(), files.bottom(), 5):
                    a, b = seen(im, x, y), seen(end, x, y)
                    self.assertTrue(all(abs(u - v) <= 3 for u, v in zip(a, b)),
                                    f"the group that didn't change stays as it is (at {t}, {x},{y}: {a} vs {b})")
            for x in range(slot.left() + 12, slot.right() - 12, 7):
                for y in range(slot.top(), slot.bottom(), 2):
                    self.assertGreaterEqual(im.pixelColor(x, y).alpha(), column_alpha - 2,
                                            f"the column shows behind the new group as it comes in (at {t}, {x},{y})")


if __name__ == "__main__":
    unittest.main()

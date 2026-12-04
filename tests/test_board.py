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
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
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


def mouse(widget, kind, pos, button=Qt.NoButton, buttons=Qt.LeftButton):
    QApplication.sendEvent(widget, QMouseEvent(kind, QPointF(pos), QPointF(widget.mapToGlobal(pos)), button, buttons,
                                               Qt.NoModifier))


class DragTest(unittest.TestCase):
    """Dragging a file inside the board: an in-app drag, so the wheel keeps scrolling."""

    def setUp(self):
        self.win = MainWindow()
        self.win.resize(1100, 700)
        self.win.show()
        settle()
        self.lib = self.win.library
        store = self.lib.store
        self.fid = store.add_folder("Drag")["id"]
        paths = []
        for k in range(30):
            paths.append(os.path.join(SANDBOX, f"drag {k + 1:02}.pdf"))
            doc = pymupdf.open()
            doc.new_page().insert_text((72, 72), f"drag {k + 1}")
            doc.save(paths[-1])
        store.place_files(self.fid, paths[:10])
        for gi, title in ((1, "B"), (2, "C")):
            store.add_group(self.fid, 0, title)
            store.place_files(self.fid, paths[gi * 10:gi * 10 + 10], 0, gi)
        self.lib.open_folder(self.fid)
        settle(800)
        self.board = self.lib.board
        self.vsb = self.lib.board_scroll.verticalScrollBar()
        self.assertGreater(self.vsb.maximum(), 300)

    def tearDown(self):
        self.win.close()
        settle(100)

    def groups(self):
        return self.lib.store.folder(self.fid)["columns"][0]["groups"]

    def start_drag(self, row):
        """Press on a file row and pull it a little: the drag starts. Later moves go to the row (it has the mouse)."""
        mouse(row, QEvent.MouseButtonPress, QPoint(80, 20), Qt.LeftButton)
        mouse(row, QEvent.MouseMove, QPoint(80, 40))
        self.assertTrue(self.board._dragging)

    def at(self, source, widget, pos):
        """A point of widget, in source's coordinates."""
        return source.mapFrom(self.win, widget.mapTo(self.win, pos))

    def test_the_wheel_scrolls_while_dragging_and_the_board_stays_where_it_was_after_the_drop(self):
        self.vsb.setValue(100)
        settle(100)
        source = self.board.columns[0].groups[0].rows[2]
        path = source.path
        self.start_drag(source)
        vp = self.lib.board_scroll.viewport()
        middle = QPoint(vp.width() // 3, vp.height() // 2)
        mouse(source, QEvent.MouseMove, self.at(source, vp, middle))
        # (a real wheel event goes to the widget under the pointer and on up to the view; one made here
        # doesn't travel up, so it goes to the view directly)
        QApplication.sendEvent(vp, QWheelEvent(QPointF(middle), QPointF(vp.mapToGlobal(middle)), QPoint(),
                                               QPoint(0, -360), Qt.LeftButton, Qt.NoModifier, Qt.NoScrollPhase, False))
        settle(400)
        self.assertGreater(self.vsb.value(), 250, "the wheel scrolled the board during the drag")
        # onto the top edge of a file of group B or C that's on screen now (away from the view's edges)
        k, gi, target = next((k, gi, r) for gi in (1, 2) for k, r in enumerate(self.board.columns[0].groups[gi].rows)
                             if 80 < r.mapTo(vp, QPoint(0, 0)).y() < vp.height() - 120)
        mouse(source, QEvent.MouseMove, self.at(source, target, QPoint(80, 4)))
        settle(50)
        self.assertTrue(self.board.indicator.isVisible())
        before = self.vsb.value()
        mouse(source, QEvent.MouseButtonRelease, self.at(source, target, QPoint(80, 4)), Qt.LeftButton, Qt.NoButton)
        settle(600)
        self.assertFalse(self.board._dragging)
        self.assertIsNone(QApplication.overrideCursor())
        self.assertEqual(self.groups()[gi]["items"].index(path), k)
        self.assertNotIn(path, self.groups()[0]["items"])
        self.assertEqual(self.vsb.value(), before, "the board stays where it was")

    def test_esc_cancels_a_drag(self):
        source = self.board.columns[0].groups[0].rows[0]
        before = [list(g["items"]) for g in self.groups()]
        self.start_drag(source)
        target = self.board.columns[0].groups[1].rows[3]
        mouse(source, QEvent.MouseMove, self.at(source, target, QPoint(80, 4)))
        QTest.keyClick(QApplication.focusWidget() or self.win, Qt.Key_Escape)
        mouse(source, QEvent.MouseButtonRelease, self.at(source, target, QPoint(80, 4)), Qt.LeftButton, Qt.NoButton)
        settle(400)
        self.assertFalse(self.board._dragging)
        self.assertFalse(self.board.indicator.isVisible())
        self.assertEqual([g["items"] for g in self.groups()], before)

    def test_a_recent_file_dragged_onto_a_star_lands_in_that_folder(self):
        path = os.path.join(SANDBOX, "recent one.pdf")
        doc = pymupdf.open()
        doc.new_page()
        doc.save(path)
        other = self.lib.store.add_folder("Other")["id"]
        self.lib.settings.setValue("recent", [path])
        self.lib.go_home()
        settle(400)
        panel = self.lib.recent_panel
        source = panel.rows.itemAt(0).widget()
        starmap = self.lib.map
        star = starmap.to_screen(starmap.pos_of[other]).toPoint()
        mouse(source, QEvent.MouseButtonPress, QPoint(80, 20), Qt.LeftButton)
        mouse(source, QEvent.MouseMove, QPoint(60, 40))
        self.assertTrue(panel._dragging)
        mouse(source, QEvent.MouseMove, self.at(source, starmap, star))
        self.assertEqual(starmap.drop_target, other, "the star lights up")
        mouse(source, QEvent.MouseButtonRelease, self.at(source, starmap, star), Qt.LeftButton, Qt.NoButton)
        settle(500)
        self.assertFalse(panel._dragging)
        files = self.lib.store.files(self.lib.store.folder(other))
        self.assertEqual([os.path.basename(f) for f in files], ["recent one.pdf"])

    def test_holding_a_file_just_inside_the_top_edge_scrolls_gently(self):
        self.vsb.setValue(self.vsb.maximum())
        settle(100)
        source = self.board.columns[0].groups[2].rows[5]
        self.start_drag(source)
        vp = self.lib.board_scroll.viewport()
        start = self.vsb.value()
        mouse(source, QEvent.MouseMove, self.at(source, vp, QPoint(vp.width() // 3, 24)))   # 24 px from the edge
        settle(500)
        moved = start - self.vsb.value()
        self.assertLess(moved, 80, "aiming near the edge doesn't race the board away")
        mouse(source, QEvent.MouseMove, self.at(source, vp, QPoint(vp.width() // 3, 1)))    # right at it: quick
        settle(300)
        self.assertGreater(start - self.vsb.value() - moved, 100)
        mouse(source, QEvent.MouseButtonRelease, self.at(source, vp, QPoint(vp.width() // 3, 200)), Qt.LeftButton,
              Qt.NoButton)
        settle(300)


if __name__ == "__main__":
    unittest.main()

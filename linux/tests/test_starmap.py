"""The library's star map, on the whole window, in a temp sandbox (its own config, data, documents and runtime dir)."""
import math
import os
import sys
import tempfile
import time
import unittest

SANDBOX = tempfile.mkdtemp(prefix="reed-starmap-test-", dir=os.path.expanduser("~/.cache"))
for var in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR"):
    os.environ[var] = os.path.join(SANDBOX, var.lower())        # never the real library, settings or the open app's socket
    os.makedirs(os.environ[var], mode=0o700)
with open(os.path.join(os.environ["XDG_CONFIG_HOME"], "user-dirs.dirs"), "w") as f:
    f.write(f'XDG_DOCUMENTS_DIR="{SANDBOX}/documents"\n')
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog

from reed import theme
from reed.app import MainWindow

app = QApplication.instance() or QApplication([])
theme.apply(app)


def settle(ms=300):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def mouse(widget, kind, pos, button=Qt.NoButton, buttons=Qt.LeftButton):
    QApplication.sendEvent(widget, QMouseEvent(kind, QPointF(pos), QPointF(widget.mapToGlobal(QPoint(*map(round, (pos.x(), pos.y()))))),
                                               button, buttons, Qt.NoModifier))


def drag(widget, start, end):
    mouse(widget, QEvent.MouseButtonPress, start, Qt.LeftButton)
    for k in range(1, 6):
        mouse(widget, QEvent.MouseMove, start + (end - start) * k / 5)
    mouse(widget, QEvent.MouseButtonRelease, end, Qt.LeftButton, Qt.NoButton)


def answer(text):
    """The next name dialog answers text."""
    QInputDialog.getText = staticmethod(lambda *a, **k: (text, True))


class StarMapTest(unittest.TestCase):
    def setUp(self):
        self.real_ask = QInputDialog.getText
        from PySide6.QtCore import QSettings
        QSettings("reed", "reed").remove("map")               # every test starts from the map as it first looks
        self.win = MainWindow()
        self.win.resize(1200, 800)
        self.win.show()
        self.lib = self.win.library
        self.store = self.lib.store
        for f in list(self.store.folders):
            self.store.delete_folder(f["id"])
        self.a = self.store.add_folder("Anatomy")["id"]
        self.b = self.store.add_folder("Surgery")["id"]
        self.lib.go_home()
        settle()
        self.map = self.lib.map

    def tearDown(self):
        QInputDialog.getText = self.real_ask
        self.win.close()
        settle(100)

    def star(self, fid) -> QPointF:
        return self.map.to_screen(self.map.pos_of[fid])

    def test_every_folder_is_a_star_with_a_place_of_its_own(self):
        self.assertEqual(self.lib.pages.currentWidget(), self.map)
        a, b = self.map.pos_of[self.a], self.map.pos_of[self.b]
        self.assertGreater(math.hypot(a.x() - b.x(), a.y() - b.y()), 150, "stars don't sit on each other")
        self.assertEqual(self.map.star_at(self.star(self.a)), self.a)
        self.assertIsNone(self.map.star_at(self.map.origin()), "the centre point isn't a star")

    def test_a_star_dragged_somewhere_stays_there_even_after_a_restart(self):
        start = self.star(self.a)
        drag(self.map, start, start + QPointF(120, 60))
        self.assertEqual(self.lib.pages.currentWidget(), self.map, "dragging isn't a click: nothing opens")
        moved = self.map.pos_of[self.a]
        self.win.close()
        settle(100)
        self.win = MainWindow()
        self.win.resize(1200, 800)
        self.win.show()
        settle()
        self.lib = self.win.library
        self.lib.go_home()
        again = self.lib.map.pos_of[self.a]
        self.assertAlmostEqual(again.x(), moved.x(), delta=0.2)
        self.assertAlmostEqual(again.y(), moved.y(), delta=0.2)

    def test_dragging_empty_space_moves_the_whole_map_and_the_wheel_zooms_round_the_pointer(self):
        empty = QPointF(60, 60)
        self.assertIsNone(self.map.star_at(empty))
        before = self.star(self.a)
        drag(self.map, empty, empty + QPointF(-80, 40))
        after = self.star(self.a)
        self.assertAlmostEqual(after.x() - before.x(), -80, delta=0.5)
        self.assertAlmostEqual(after.y() - before.y(), 40, delta=0.5)

        at = self.star(self.b)
        under = self.map.to_map(at)
        for _ in range(3):
            QApplication.sendEvent(self.map, QWheelEvent(at, self.map.mapToGlobal(at), QPoint(), QPoint(0, 120),
                                                         Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
        self.assertGreater(self.map.zoom, 1.4)
        still = self.map.to_screen(under)
        self.assertAlmostEqual(still.x(), at.x(), delta=0.5, msg="the point under the pointer stays put")
        self.assertAlmostEqual(still.y(), at.y(), delta=0.5)

    def test_while_the_map_moves_pictures_of_the_boxes_move_and_the_real_ones_come_back(self):
        fid = self.win.library.store.folders[0]["id"]
        m = self.map
        m.open_star(fid, animate=False)
        settle(100)
        self.assertTrue(m.live(fid))
        empty = QPointF(15, m.height() - 15)
        mouse(m, QEvent.MouseButtonPress, empty, Qt.LeftButton)
        mouse(m, QEvent.MouseMove, empty + QPointF(60, -40))
        self.assertFalse(m.live(fid))
        mouse(m, QEvent.MouseButtonRelease, empty + QPointF(60, -40), Qt.LeftButton, Qt.NoButton)
        self.assertTrue(m.live(fid))
        for col in m.boards[fid].columns:
            self.assertEqual(col.pos(), m.box_topleft(col).toPoint())
        m.pan_by(QPointF(5, 5))                      # a controller's stick: nothing says when it's let go
        self.assertFalse(m.live(fid))
        settle(300)
        self.assertTrue(m.live(fid))

    def test_a_sync_moves_stars_and_boxes_where_the_tablet_put_them(self):
        s = self.win.settings
        drag(self.map, self.star(self.a), self.star(self.a) + QPointF(40, 0))
        self.assertGreater(int(s.value(f"map/when/star/{self.a}", 0)), 0, "moving it notes when (the newest place wins)")
        self.map.open_star(self.b, animate=False)
        settle()
        cid = self.store.folder(self.b)["columns"][0]["id"]
        s.setValue(f"map/stars/{self.a}", "-500.0,400.0")         # what a sync wrote
        s.setValue(f"map/boxes/{cid}", "90.0,250.0")
        self.win.sync_reload({}, [])
        settle()
        self.assertEqual(QPointF(-500, 400), self.map.pos_of[self.a])
        col = next(c for c in self.map.boards[self.b].columns if c.col_id == cid)
        self.assertEqual(self.map.box_topleft(col).toPoint(), col.pos(), "the box widget is at its new place")
        self.assertEqual(QPointF(90, 250), self.map.offsets[cid])

    def test_clicking_a_star_opens_it(self):
        c = self.star(self.b)
        mouse(self.map, QEvent.MouseButtonPress, c, Qt.LeftButton)
        mouse(self.map, QEvent.MouseButtonRelease, c, Qt.LeftButton, Qt.NoButton)
        self.assertIn(self.b, self.map.opened)
        self.assertEqual(self.lib.pages.currentWidget(), self.map, "on the map itself, no other screen")

    def test_add_star_where_you_right_clicked_and_star_menu_actions(self):
        at = self.map.to_map(QPointF(150, 650))
        answer("Physiology")
        self.map.add_star(at)
        new = next(f for f in self.store.folders if f["name"] == "Physiology")
        self.assertAlmostEqual(self.map.pos_of[new["id"]].x(), at.x(), delta=0.2)
        self.assertEqual(self.map.star_at(QPointF(150, 650)), new["id"])

        answer("Lectures")
        self.map.add_column(new["id"])
        self.assertEqual([c["title"] for c in self.store.folder(new["id"])["columns"]][-1], "Lectures")
        answer("Physiology II")
        self.map.rename(new["id"])
        self.assertEqual(self.store.folder(new["id"])["name"], "Physiology II")
        self.store.update_folder(new["id"], color="#ff7a7a")
        self.assertEqual(self.store.folder(new["id"])["color"], "#ff7a7a")

        self.store.delete_folder(new["id"])
        settle()
        self.assertNotIn(new["id"], self.map.pos_of)
        self.assertIsNone(self.win.settings.value(f"map/stars/{new['id']}"), "its place is forgotten")

    def test_a_star_wears_the_icon_you_pick_from_the_grid(self):
        from reed.staricons import ICONS, IconPicker
        picker = IconPicker("", self.map)
        got = []
        picker.picked.connect(got.append)
        buttons = picker.findChildren(type(picker.findChild(__import__("PySide6.QtWidgets", fromlist=["QToolButton"]).QToolButton)))
        self.assertEqual(len(buttons), len(ICONS) + 1, "every icon, and None")
        buttons[1].click()
        self.assertEqual(got, [list(ICONS)[0]])
        self.map.set_icon(self.a, "brain")
        self.assertEqual(self.map.icon_of(self.a), "brain")
        before = self.win.grab().toImage()
        c = self.map.mapTo(self.win, (self.star(self.a) + QPointF(16, 0)).toPoint())    # (in the disc, beside the icon)
        self.assertLess(before.pixelColor(c).lightness(), 200, "the middle is the icon's disc, not the white core")
        self.store.delete_folder(self.a)
        settle()
        self.assertEqual(self.map.icon_of(self.a), "", "forgotten with its star")

    def test_the_map_is_drawn_star_by_star(self):
        img = self.win.grab().toImage()
        o = self.map.mapTo(self.win, self.map.origin().toPoint())
        self.assertGreater(img.pixelColor(o).lightness(), 240, "the white centre point")
        c = self.map.mapTo(self.win, self.star(self.a).toPoint())
        self.assertGreater(img.pixelColor(c).lightness(), 200, "a bright star")

    def test_a_line_lands_on_the_side_of_the_box_that_faces_its_star(self):
        from PySide6.QtCore import QRectF
        box = QRectF(400, 100, 200, 300)
        for star, side in ((QPointF(100, 150), "left"), (QPointF(900, 380), "right"),
                           (QPointF(500, -200), "top"), (QPointF(450, 800), "bottom")):
            at, facing = self.map._anchor(box, star)
            edge = {"left": box.left(), "right": box.right(), "top": box.top(), "bottom": box.bottom()}[side]
            self.assertAlmostEqual(at.x() if side in ("left", "right") else at.y(), edge, msg=side)
            self.assertTrue(box.adjusted(-1, -1, 1, 1).contains(at), side)
            self.assertGreater((star - at).x() * facing.x() + (star - at).y() * facing.y(), 0, "faces the star")
        high, _ = self.map._anchor(box, QPointF(100, 120))
        low, _ = self.map._anchor(box, QPointF(100, 380))
        self.assertLess(high.y(), low.y(), "slides along the side toward the star")

    def test_the_lines_from_the_centre_bow_away_from_their_nearest_neighbour(self):
        stars = list(self.map.pos_of)[:2]
        self.assertEqual(len(stars), 2)
        self.map.pos_of[stars[0]] = QPointF(300, 0)
        self.map.pos_of[stars[1]] = QPointF(300, 60)        # just clockwise of the first
        for fid in list(self.map.pos_of)[2:]:
            self.map.pos_of[fid] = QPointF(-300, 0)
        self.assertLess(self.map._bend(stars[0]), 0, "bows away, anticlockwise")
        self.assertGreater(self.map._bend(stars[1]), 0, "bows away, clockwise")
        self.map.pos_of[stars[1]] = QPointF(0, 300)         # neighbour further round: a gentler bow
        self.assertLess(abs(self.map._bend(stars[0])), 0.12)


class ChromeTest(unittest.TestCase):
    """What floats on the map: the sync star, the Recently opened arrow, the search field (only while searching)."""

    def setUp(self):
        from PySide6.QtCore import QSettings
        QSettings("reed", "reed").remove("map")
        QSettings("reed", "reed").remove("recent_pinned")
        self.win = MainWindow()
        self.win.resize(1200, 800)
        self.win.show()
        settle()
        self.lib = self.win.library
        self.edge = self.lib.recent_edge

    def tearDown(self):
        self.win.close()
        settle(100)

    def test_only_the_map_a_sync_star_top_right_and_an_arrow_on_the_right_edge(self):
        lib = self.lib
        self.assertEqual(lib.pages.geometry(), lib.rect(), "the map fills the library")
        mini, full, close = (b.geometry() for b in lib.win_buttons)
        self.assertTrue(close.right() > lib.width() - 20 and close.top() < 30, "window buttons in the top right corner")
        self.assertTrue(mini.right() < full.left() and full.right() < close.left())
        self.assertEqual({mini.center().y(), full.center().y()}, {close.center().y()}, "in a row")
        sync = lib.sync_btn.geometry()
        self.assertTrue(sync.center().x() < mini.left() and sync.right() < mini.center().x(), "the sync star just left of them")
        self.assertLess(abs(sync.center().y() - close.center().y()), 2)
        self.assertEqual(self.edge.geometry().right(), lib.width() - 1)
        self.assertFalse(lib.recent_panel.isVisible(), "Recently opened waits behind the arrow")
        self.assertFalse(lib.search.isVisible())

    def test_the_window_buttons_minimise_go_full_screen_and_close(self):
        calls = []
        self.win.showMinimized = lambda: calls.append("min")
        self.win.toggle_fullscreen = lambda: calls.append("full")
        self.win.close = lambda: calls.append("close") or True
        try:
            for b in self.lib.win_buttons:
                QTest.mouseClick(b, Qt.LeftButton)
        finally:
            for name in ("showMinimized", "toggle_fullscreen", "close"):
                delattr(self.win, name)              # (tearDown really closes it)
        self.assertEqual(calls, ["min", "full", "close"])

    def test_pointing_at_the_arrow_shows_recently_opened_and_moving_away_hides_it(self):
        from PySide6.QtGui import QEnterEvent
        panel = self.lib.recent_panel
        QApplication.sendEvent(self.edge, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(self.edge.mapToGlobal(QPoint(5, 5)))))
        settle(400)
        self.assertTrue(panel.isVisible())
        self.assertEqual(panel.geometry().right() + 1, self.edge.x(), "it slid in next to the arrow")
        QApplication.sendEvent(self.edge, QEvent(QEvent.Leave))
        settle(800)
        self.assertFalse(panel.isVisible(), "pointer gone: the list goes again")

    def test_clicking_the_arrow_keeps_recently_opened_open_even_after_a_restart(self):
        c = QPointF(self.edge.width() / 2, self.edge.height() / 2)
        mouse(self.edge, QEvent.MouseButtonPress, self.edge.mapTo(self.edge, c.toPoint()), Qt.LeftButton)
        mouse(self.edge, QEvent.MouseButtonRelease, c, Qt.LeftButton, Qt.NoButton)
        QApplication.sendEvent(self.edge, QEvent(QEvent.Leave))
        settle(800)
        self.assertTrue(self.lib.recent_panel.isVisible())
        self.assertEqual(self.lib.map.right_inset, self.edge.PANEL_W, "the map keeps opened boxes clear of it")
        self.win.close()
        settle(100)
        self.win = MainWindow()
        self.win.resize(1200, 800)
        self.win.show()
        settle()
        self.assertTrue(self.win.library.recent_panel.isVisible())
        edge = self.win.library.recent_edge
        mouse(edge, QEvent.MouseButtonRelease, QPointF(5, 5), Qt.LeftButton, Qt.NoButton)
        settle(500)
        self.assertFalse(self.win.library.recent_panel.isVisible(), "a second click puts it away")

    def test_ctrl_f_brings_the_search_field_and_esc_puts_it_away(self):
        from PySide6.QtTest import QTest
        lib = self.lib
        lib.store.add_folder("Anatomy")
        lib.focus_search()
        settle(50)
        self.assertTrue(lib.search.isVisible())
        QTest.keyClicks(lib.search, "anat")
        settle(300)
        self.assertEqual(lib.pages.currentWidget(), lib.results_scroll)
        QTest.keyClick(lib.search, Qt.Key_Escape)
        settle(300)
        self.assertFalse(lib.search.isVisible())
        self.assertEqual(lib.pages.currentWidget(), lib.map)


if __name__ == "__main__":
    unittest.main()

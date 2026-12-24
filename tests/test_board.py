"""A star's boxes on the map (one per column), on the whole window, in a temp sandbox (its own config, data,
documents and runtime dir)."""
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
from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent, QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from reed import theme
from reed.app import MainWindow
from reed.board import BOX_W, ROW_H, InAppDrag
from reed.starmap import GAP, PARK

app = QApplication.instance() or QApplication([])
theme.apply(app)


def settle(ms=300, until=None):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end and not (until and until()):
        app.processEvents()
        time.sleep(0.005)


def mouse(widget, kind, pos, button=Qt.NoButton, buttons=Qt.LeftButton):
    pos = QPointF(pos)
    QApplication.sendEvent(widget, QMouseEvent(kind, pos, QPointF(widget.mapToGlobal(pos.toPoint())), button, buttons,
                                               Qt.NoModifier))


def wheel(widget, at, dy, mods=Qt.NoModifier):
    at = QPointF(at)
    QApplication.sendEvent(widget, QWheelEvent(at, widget.mapToGlobal(at), QPoint(), QPoint(0, dy),
                                               Qt.NoButton, mods, Qt.NoScrollPhase, False))


def make_pdfs(name, n):
    paths = []
    for k in range(n):
        paths.append(os.path.join(SANDBOX, f"{name} {k + 1:02}.pdf"))
        doc = pymupdf.open()
        doc.new_page().insert_text((72, 72), f"{name} {k + 1}")
        doc.save(paths[-1])
    return paths


class BoxesTest(unittest.TestCase):
    """A folder "Medicine": box 0 has groups A (6 files) and B (6 files), box 1 "Second" has one group (3 files)."""

    def setUp(self):
        QSettings("reed", "reed").remove("map")              # every test starts from the map as it first looks
        self.win = MainWindow()
        self.was = self.win.settings.value("animations", True, type=bool)
        self.win.settings.setValue("animations", False)       # (the open/close test turns them on)
        self.win.resize(1400, 900)
        self.win.show()
        settle()
        self.lib = self.win.library
        self.store = self.lib.store
        for f in list(self.store.folders):
            self.store.delete_folder(f["id"])
        self.fid = self.store.add_folder("Medicine")["id"]
        a, b, c = make_pdfs("a", 6), make_pdfs("b", 6), make_pdfs("c", 3)
        self.store.place_files(self.fid, a)
        self.store.rename_group(self.fid, 0, 0, "A")
        self.store.add_group(self.fid, 0, "B")
        self.store.place_files(self.fid, b, 0, 1)
        self.store.add_column(self.fid, "Second")
        self.store.place_files(self.fid, c, 1, 0)
        self.map = self.lib.map
        self.lib.open_folder(self.fid)
        settle(500)

    def tearDown(self):
        self.win.settings.setValue("animations", self.was)
        self.win.close()
        settle(100)

    @property
    def boxes(self):
        return self.map.boards[self.fid]

    def columns(self):
        return self.store.folder(self.fid)["columns"]

    def at(self, source, widget, pos):
        """A point of widget, in source's coordinates."""
        return source.mapFrom(self.win, widget.mapTo(self.win, QPoint(*map(round, (pos.x(), pos.y())))))

    def start_drag(self, widget):
        """Press on a row (or group name) and pull it a little: the drag starts. Later moves go to it (it has the mouse)."""
        mouse(widget, QEvent.MouseButtonPress, QPoint(60, 10), Qt.LeftButton)
        mouse(widget, QEvent.MouseMove, QPoint(60, 30))
        self.assertTrue(self.boxes._dragging)

    def test_an_open_star_shows_a_box_per_column_where_the_map_says(self):
        self.assertIn(self.fid, self.map.opened)
        self.assertTrue(self.map.live(self.fid))
        cols = self.boxes.columns
        self.assertEqual(len(cols), 2)
        for col in cols:
            self.assertTrue(col.isVisible())
            self.assertEqual(col.pos(), self.map.box_topleft(col).toPoint())
            self.assertTrue(self.map.rect().intersects(col.geometry()), "opening a star brings its boxes into view")
        self.assertEqual([len(g.rows) for g in cols[0].groups], [6, 6])

    def test_a_file_dragged_into_the_other_box_lands_there(self):
        source = self.boxes.columns[0].groups[0].rows[2]
        path = source.path
        self.start_drag(source)
        target = self.boxes.columns[1].groups[0].rows[1]
        mouse(source, QEvent.MouseMove, self.at(source, target, QPointF(80, 3)))
        self.assertTrue(self.boxes.columns[1].indicator.isVisible())
        mouse(source, QEvent.MouseButtonRelease, self.at(source, target, QPointF(80, 3)), Qt.LeftButton, Qt.NoButton)
        settle(400)
        self.assertFalse(self.boxes._dragging)
        self.assertIsNone(QApplication.overrideCursor())
        self.assertEqual(self.columns()[1]["groups"][0]["items"].index(path), 1)
        self.assertNotIn(path, self.columns()[0]["groups"][0]["items"])

    def test_esc_cancels_a_drag(self):
        before = [[list(g["items"]) for g in c["groups"]] for c in self.columns()]
        source = self.boxes.columns[0].groups[0].rows[0]
        self.start_drag(source)
        target = self.boxes.columns[0].groups[1].rows[3]
        mouse(source, QEvent.MouseMove, self.at(source, target, QPointF(80, 3)))
        QTest.keyClick(QApplication.focusWidget() or self.win, Qt.Key_Escape)
        mouse(source, QEvent.MouseButtonRelease, self.at(source, target, QPointF(80, 3)), Qt.LeftButton, Qt.NoButton)
        settle(400)
        self.assertFalse(self.boxes._dragging)
        self.assertFalse(self.boxes.columns[0].indicator.isVisible())
        self.assertEqual([[g["items"] for g in c["groups"]] for c in self.columns()], before)

    def test_a_drag_whose_release_got_lost_ends_at_the_next_move(self):
        before = [[list(g["items"]) for g in c["groups"]] for c in self.columns()]
        source = self.boxes.columns[0].groups[0].rows[0]
        self.start_drag(source)
        target = self.boxes.columns[1].groups[0].rows[1]
        mouse(source, QEvent.MouseMove, self.at(source, target, QPointF(80, 3)))
        mouse(source, QEvent.MouseMove, self.at(source, target, QPointF(80, 6)), Qt.NoButton, Qt.NoButton)
        self.assertFalse(self.boxes._dragging)
        self.assertIsNone(InAppDrag.current)
        self.assertIsNone(QApplication.overrideCursor())
        self.assertFalse(self.boxes.columns[1].indicator.isVisible())
        settle(400)
        self.assertEqual([[g["items"] for g in c["groups"]] for c in self.columns()], before)

    def test_a_right_click_during_a_drag_opens_no_menu(self):
        source = self.boxes.columns[0].groups[0].rows[0]
        self.start_drag(source)
        popups = []

        def close_menu():                                     # (a menu would wait here for a choice)
            menu = QApplication.activePopupWidget()
            if menu is not None:
                popups.append(menu)
                menu.close()

        QTimer.singleShot(300, close_menu)
        at = QPoint(60, 30)
        QApplication.sendEvent(source, QContextMenuEvent(QContextMenuEvent.Mouse, at, source.mapToGlobal(at)))
        settle(400)
        self.assertEqual(popups, [])
        self.assertTrue(self.boxes._dragging, "the drag goes on")
        mouse(source, QEvent.MouseButtonRelease, at, Qt.LeftButton, Qt.NoButton)
        self.assertFalse(self.boxes._dragging)

    def test_a_group_dragged_into_the_other_box_moves_there_with_its_files(self):
        header = self.boxes.columns[0].groups[1].header
        self.start_drag(header)
        target = self.boxes.columns[1]
        drop = self.at(header, target, QPointF(target.width() / 2, target.height() - 30))
        mouse(header, QEvent.MouseMove, drop)
        mouse(header, QEvent.MouseButtonRelease, drop, Qt.LeftButton, Qt.NoButton)
        settle(400)
        self.assertEqual([g["title"] for g in self.columns()[0]["groups"]], ["A"])
        moved = self.columns()[1]["groups"][-1]
        self.assertEqual((moved["title"], len(moved["items"])), ("B", 6))

    def test_dragging_a_box_by_its_name_moves_it_and_it_stays_there(self):
        col = self.boxes.columns[1]
        header = col.layout().itemAt(0).widget()
        before = col.pos()
        grab = QPointF(header.mapToGlobal(QPoint(40, 10)))

        def pointer(kind, k, button=Qt.NoButton, buttons=Qt.LeftButton):   # the pointer moves; the box follows it
            g = grab + QPointF(24 * k, 12 * k)
            QApplication.sendEvent(header, QMouseEvent(kind, header.mapFromGlobal(g), g, button, buttons, Qt.NoModifier))

        pointer(QEvent.MouseButtonPress, 0, Qt.LeftButton)
        for k in range(1, 6):
            pointer(QEvent.MouseMove, k)
        pointer(QEvent.MouseButtonRelease, 5, Qt.LeftButton, Qt.NoButton)
        settle(100)
        self.assertEqual(col.pos() - before, QPoint(120, 60))
        off = self.map.offsets[col.col_id]
        col_id = col.col_id
        self.win.close()
        settle(100)
        self.win = MainWindow()
        self.win.resize(1400, 900)
        self.win.show()
        settle(300)
        again = self.win.library.map.offsets[col_id]
        self.assertAlmostEqual(again.x(), off.x(), delta=0.2)
        self.assertAlmostEqual(again.y(), off.y(), delta=0.2)

    def test_a_star_slides_its_boxes_out_and_back_in_and_open_stars_are_remembered(self):
        self.win.settings.setValue("animations", True)
        self.map.close_star(self.fid, animate=False)
        settle(100)
        self.assertNotIn(self.fid, self.map.boards)
        star = self.map.to_screen(self.map.pos_of[self.fid])
        mouse(self.map, QEvent.MouseButtonPress, star, Qt.LeftButton)
        mouse(self.map, QEvent.MouseButtonRelease, star, Qt.LeftButton, Qt.NoButton)
        settle(120)
        e = self.map.openness[self.fid]
        self.assertTrue(0 < e < 1, f"half way out ({e})")
        self.assertEqual(self.boxes.columns[0].pos(), PARK, "while they fly, pictures of the boxes move, not the boxes")
        settle(800, until=lambda: self.map.live(self.fid))
        self.assertTrue(self.map.live(self.fid))
        self.assertEqual(self.win.settings.value("map/open"), self.fid)

        other = self.store.add_folder("Other")["id"]
        settle(100)
        self.map.open_star(other, animate=False)
        self.assertEqual(self.map.opened, {self.fid, other}, "many stars can be open at once")

        star = self.map.to_screen(self.map.pos_of[self.fid])
        mouse(self.map, QEvent.MouseButtonPress, star, Qt.LeftButton)
        mouse(self.map, QEvent.MouseButtonRelease, star, Qt.LeftButton, Qt.NoButton)
        settle(800, until=lambda: self.fid not in self.map.boards)
        self.assertNotIn(self.fid, self.map.boards, "a second click hides them again")
        self.win.close()
        settle(100)
        self.win = MainWindow()
        self.win.resize(1400, 900)
        self.win.show()
        settle(300)
        self.assertEqual(self.win.library.map.opened, {other})

    def test_opening_draws_the_line_then_the_box_outline_then_whats_in_it(self):
        from PySide6.QtCore import QRectF
        from reed.starmap import FILL, GROW, TRACE, _part, _trace
        at = lambda e: (_part(e, GROW), _part(e, TRACE), _part(e, FILL))
        grow, trace, fill = at(0.15)
        self.assertTrue(0 < grow < 1 and trace == 0 and fill == 0, "first the line grows out")
        grow, trace, fill = at(0.5)
        self.assertTrue(grow == 1 and 0 < trace < 1 and fill == 0, "then it runs round the box")
        grow, trace, fill = at(0.85)
        self.assertTrue(trace == 1 and 0 < fill < 1, "then what's in it fades in")
        box = QRectF(100, 100, 200, 300)
        start = QPointF(100, 120)
        one, other = _trace(box, 12, start, 1.0)
        self.assertEqual(one[0], start)
        self.assertLess((one[one.size() - 1] - other[other.size() - 1]).manhattanLength(), 8, "both ways meet on the far side")
        self.assertGreater(one[one.size() - 1].x(), 290)

    def test_zoomed_in_or_out_the_boxes_still_work(self):
        empty = QPointF(8, self.map.height() - 8)
        self.assertIsNone(self.map.box_at(empty))
        col = self.boxes.columns[0]
        opened = []
        self.boxes.openRequested.disconnect()
        self.boxes.openRequested.connect(opened.append)
        for dy in (-240, 720):                                  # out to ~76 %, then in to ~175 %
            wheel(self.map, empty, dy)
            self.assertFalse(self.map.live(self.fid))          # pictures while zooming…
            self.assertEqual(col.pos(), PARK)
            self.assertIn(col.col_id, self.map.pictures)
            settle(800, until=lambda: self.map.live(self.fid))
            self.assertTrue(self.map.live(self.fid))           # …then the real boxes, at that size
            z = self.map.zoom
            self.assertNotAlmostEqual(z, 1.0, delta=0.2)
            self.assertAlmostEqual(col.width(), BOX_W * z, delta=1)
            self.assertEqual(col.pos(), self.map.box_topleft(col).toPoint())
            row = col.groups[0].rows[0]
            self.assertAlmostEqual(row.height(), ROW_H * z, delta=1)
            mouse(row, QEvent.MouseButtonPress, QPointF(row.width() / 3, row.height() / 2), Qt.LeftButton)
            mouse(row, QEvent.MouseButtonRelease, QPointF(row.width() / 3, row.height() / 2), Qt.LeftButton,
                  Qt.NoButton)
            self.assertEqual(opened, [row.path] * (1 if dy < 0 else 2))

    def test_the_wheel_over_a_box_zooms_too(self):
        col = self.boxes.columns[0]          # (a real wheel over a file goes up to the map; a test one wouldn't)
        self.assertIs(self.map.box_at(QPointF(col.geometry().center())), col)
        wheel(self.map, QPointF(col.geometry().center()), -240)
        self.assertLess(self.map.zoom, 0.9)

    def test_holding_a_file_near_the_map_edge_moves_the_map(self):
        source = self.boxes.columns[0].groups[0].rows[0]
        self.start_drag(source)
        col = self.boxes.columns[0]
        self.map.pan += QPointF(0, self.map.height() + 100 - col.geometry().bottom())    # it goes on past the bottom
        self.map._place_live()
        y = self.map.height() - 6                             # over the box, right at the bottom edge
        self.assertTrue(col.geometry().contains(QPoint(col.x() + 40, y)))
        start = QPointF(self.map.pan)
        mouse(source, QEvent.MouseMove, self.at(source, self.map, QPointF(col.x() + 40, y)))
        settle(300)
        self.assertLess(self.map.pan.y() - start.y(), -20, "the map slid up to show more of the box")
        mouse(source, QEvent.MouseButtonRelease, self.at(source, self.map, QPointF(col.x() + 40, y)), Qt.LeftButton,
              Qt.NoButton)
        settle(300)

    def assert_apart(self):
        """No star (with its name), open box or the centre point overlaps another."""
        cols = self.map._columns()
        things = self.map._things(cols)
        rects = [(t, self.map._rect(t, cols)) for t in things]
        for i, (t1, a) in enumerate(rects):
            for t2, b in rects[i + 1:]:
                self.assertFalse(a.adjusted(-GAP + 1, -GAP + 1, GAP - 1, GAP - 1).intersects(b), f"{t1} and {t2} overlap")

    def drag_header(self, col, d: QPointF):
        header = col.layout().itemAt(0).widget()
        grab = QPointF(header.mapToGlobal(QPoint(40, 10)))
        for k, kind in enumerate((QEvent.MouseButtonPress, QEvent.MouseMove, QEvent.MouseMove, QEvent.MouseButtonRelease)):
            g = grab + d * min(k, 2) / 2
            QApplication.sendEvent(header, QMouseEvent(kind, header.mapFromGlobal(g), g,
                                                       Qt.LeftButton if kind != QEvent.MouseMove else Qt.NoButton,
                                                       Qt.NoButton if kind == QEvent.MouseButtonRelease else Qt.LeftButton,
                                                       Qt.NoModifier))
        settle(400)

    def test_opening_a_star_leaves_the_view_where_it_was(self):
        self.win.settings.setValue("animations", True)
        self.map.close_star(self.fid, animate=False)
        self.map.pan += QPointF(-700, 0)                    # (its boxes would open half off screen)
        settle(100)
        view = (QPointF(self.map.pan), self.map.zoom)
        star = self.map.to_screen(self.map.pos_of[self.fid])
        mouse(self.map, QEvent.MouseButtonPress, star, Qt.LeftButton)
        mouse(self.map, QEvent.MouseButtonRelease, star, Qt.LeftButton, Qt.NoButton)
        settle(800, until=lambda: self.map.live(self.fid))
        self.assertEqual((self.map.pan, self.map.zoom), view)

    def test_boxes_open_where_nothing_else_is(self):
        self.map.close_star(self.fid, animate=False)
        other = self.store.add_folder("Other")["id"]
        settle(100)
        first = self.map.pos_of[self.fid] + QPointF(220, 0)     # right where the first box would go
        self.map.place(other, first)
        self.map.open_star(self.fid, animate=False)
        settle(200)
        self.assertEqual(len(self.map._columns()), 2)
        self.assert_apart()

    def test_a_box_dropped_onto_another_moves_clear_of_it(self):
        a, b = self.boxes.columns
        self.drag_header(b, QPointF(a.pos() - b.pos()) + QPointF(30, 20))
        self.assert_apart()
        off = self.map.offsets[b.col_id]
        self.assertEqual(self.win.settings.value(f"map/boxes/{b.col_id}"), f"{off.x():.1f},{off.y():.1f}")

    def test_a_star_dropped_onto_a_box_moves_clear_of_it(self):
        other = self.store.add_folder("Other")["id"]
        settle(100)
        box = self.boxes.columns[0]
        drag_from = self.map.to_screen(self.map.pos_of[other])
        target = QPointF(box.geometry().center())
        mouse(self.map, QEvent.MouseButtonPress, drag_from, Qt.LeftButton)
        for k in range(1, 6):
            mouse(self.map, QEvent.MouseMove, drag_from + (target - drag_from) * k / 5)
        mouse(self.map, QEvent.MouseButtonRelease, target, Qt.LeftButton, Qt.NoButton)
        settle(400)
        self.assert_apart()

    def test_a_box_that_grows_pushes_the_one_below_aside(self):
        a, b = self.boxes.columns
        below = self.map.offsets[a.col_id] + QPointF(0, a.height() + GAP + 2)
        self.map.offsets[b.col_id] = below
        self.map._place_live()
        self.assert_apart()
        self.store.place_files(self.fid, make_pdfs("more", 5), 0, 0)
        settle(600)
        self.assert_apart()

    def test_a_recent_file_dragged_onto_a_star_lands_in_that_folder(self):
        path = os.path.join(SANDBOX, "recent one.pdf")
        doc = pymupdf.open()
        doc.new_page()
        doc.save(path)
        other = self.store.add_folder("Other")["id"]
        self.lib.settings.setValue("recent", [path])
        self.lib.go_home()
        self.map.place(other, self.map.to_map(QPointF(250, 700)))     # (somewhere the list doesn't cover)
        self.lib.recent_edge.show_list()                                 # (pointing at the arrow brings it in)
        settle(400)
        panel = self.lib.recent_panel
        source = panel.rows.itemAt(0).widget()
        star = self.map.to_screen(self.map.pos_of[other])
        self.assertIsNone(self.map.box_at(star))
        mouse(source, QEvent.MouseButtonPress, QPoint(80, 20), Qt.LeftButton)
        mouse(source, QEvent.MouseMove, QPoint(60, 40))
        self.assertTrue(panel._dragging)
        mouse(source, QEvent.MouseMove, self.at(source, self.map, star))
        self.assertEqual(self.map.drop_target, other, "the star lights up")
        mouse(source, QEvent.MouseButtonRelease, self.at(source, self.map, star), Qt.LeftButton, Qt.NoButton)
        settle(500)
        self.assertFalse(panel._dragging)
        files = self.store.files(self.store.folder(other))
        self.assertEqual([os.path.basename(f) for f in files], ["recent one.pdf"])


if __name__ == "__main__":
    unittest.main()

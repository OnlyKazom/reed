"""The reader, on the whole window, in a temp sandbox (its own config, data, documents and runtime dir)."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

SANDBOX = tempfile.mkdtemp(prefix="reed-reader-test-", dir=os.path.expanduser("~/.cache"))
for var in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR"):
    os.environ[var] = os.path.join(SANDBOX, var.lower())        # never the real library, settings or the open app's socket
    os.makedirs(os.environ[var], mode=0o700)
with open(os.path.join(os.environ["XDG_CONFIG_HOME"], "user-dirs.dirs"), "w") as f:
    f.write(f'XDG_DOCUMENTS_DIR="{SANDBOX}/documents"\n')
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pymupdf
from PySide6.QtCore import QEvent, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from reed import pdfcanvas, renderworker, theme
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

    def test_text_in_the_bars_fields_is_white_with_a_black_outline(self):
        self.open(self.contents_book())
        self.reader.set_ui_visible(True)
        self.reader.show_find()
        settle(600)

        def counts(widget):
            """(white, black) pixels of widget as the window shows it (the bars fade with a graphics effect:
            the fields inside them must still show their text)."""
            win = self.win.grab().toImage()
            k = win.devicePixelRatio()
            at = widget.mapTo(self.win, widget.rect().topLeft()) * k
            img = win.copy(at.x(), at.y(), widget.width() * k, widget.height() * k)
            px = [img.pixelColor(x, y) for y in range(img.height()) for x in range(img.width())]
            return sum(c.lightness() > 250 for c in px), sum(c.lightness() < 60 for c in px)

        for field in (self.reader.find_field, self.reader.page_field):
            field.blockSignals(True)               # (no search starting: the find panel would change size)
            field.setText("42")
            settle(100)
            field.blockSignals(False)
            white, dark = counts(field)            # (the page behind both bars is white paper: dark is the outline)
            self.assertGreaterEqual(white, 5, "the text shows, white")
            self.assertGreaterEqual(dark, 20, "…with a dark outline round it")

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
        heading = r.top() + 500 * self.canvas.page_scale(2)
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

    # ------------------------------------------------------------------ pages fill the width

    def width_zoom(self):
        return self.canvas._width_zoom()

    def test_a_few_wider_pages_dont_shrink_the_whole_book(self):
        sizes = [(609, 792)] * 4 + [(797, 612)] + [(609, 792)] * 2
        self.open(make_pdf("wide.pdf", sizes, text={4: "wide page words"}))
        widths = {round(r.width()) for r in self.canvas._rects}
        self.assertEqual(widths, {self.canvas.viewport().width() - 2 * 32})
        # text on the wide page is still found where it's drawn
        self.canvas.go_to_page(4)
        settle(1500, until=lambda: self.canvas.page_text(4) is not None)
        x0, y0, x1, y1, *_ = self.canvas.page_text(4).chars[0]
        r, z = self.canvas._rects[4], self.canvas.page_scale(4)
        view = type(r.topLeft())(r.left() + (x0 + x1) / 2 * z - self.canvas.horizontalScrollBar().value(),
                                 r.top() + (y0 + y1) / 2 * z - self.canvas.verticalScrollBar().value())
        self.assertEqual(self.canvas._hit(view)[:2], ("text", 4))

    def flip_to_page_2(self, name="flip.pdf"):
        self.open(make_pdf(name, [(612, 792)] * 5))
        self.assertEqual(self.canvas.fit_mode, "width")
        QTest.keyClick(self.canvas, Qt.Key_Right)
        settle(500)
        self.assertLess(self.canvas.zoom, self.width_zoom() - 0.05)   # the page is shown whole

    def wheel(self, notches=-1):
        from PySide6.QtCore import QPoint, QPointF
        from PySide6.QtGui import QWheelEvent
        vp = self.canvas.viewport()
        pos = QPointF(vp.width() / 2, vp.height() / 2)
        ev = QWheelEvent(pos, vp.mapToGlobal(pos), QPoint(), QPoint(0, 120 * notches), Qt.NoButton, Qt.NoModifier,
                         Qt.NoScrollPhase, False)
        QApplication.sendEvent(vp, ev)

    def test_the_wheel_after_an_arrow_keeps_the_zoom(self):
        self.flip_to_page_2("wheel.pdf")
        zoom = self.canvas.zoom
        before = self.canvas.verticalScrollBar().value()
        self.wheel()
        settle(500)
        self.assertAlmostEqual(self.canvas.zoom, zoom)                  # no zooming back in
        self.assertGreater(self.canvas.verticalScrollBar().value(), before)   # it just scrolls

    def test_down_after_an_arrow_keeps_the_zoom(self):
        self.flip_to_page_2("down.pdf")
        zoom = self.canvas.zoom
        before = self.canvas.verticalScrollBar().value()
        QTest.keyClick(self.canvas, Qt.Key_Down)
        settle(500)
        self.assertAlmostEqual(self.canvas.zoom, zoom)
        self.assertGreater(self.canvas.verticalScrollBar().value(), before)

    def test_dragging_after_an_arrow_keeps_the_zoom(self):
        from PySide6.QtCore import QPoint
        self.flip_to_page_2("drag.pdf")
        zoom = self.canvas.zoom
        vp = self.canvas.viewport()
        start = QPoint(12, vp.height() // 2)                           # the empty space beside the page
        QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, start)
        for dy in range(0, 60, 6):
            QTest.mouseMove(vp, start - QPoint(0, dy), 16)
        settle(500)
        QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, start - QPoint(0, 60))
        settle(100)
        self.assertAlmostEqual(self.canvas.zoom, zoom)

    def test_a_book_left_after_an_arrow_opens_filling_the_width(self):
        self.flip_to_page_2()
        self.win.show_library()
        settle(500)
        self.win.open_pdf(os.path.join(SANDBOX, "flip.pdf"))
        settle(800)
        self.assertEqual(self.canvas.fit_mode, "width")
        self.assertEqual(self.canvas.current_page(), 1)

    # ------------------------------------------------------------------ the controls

    def point(self, y, x=400):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QMouseEvent
        vp = self.canvas.viewport()
        QApplication.sendEvent(vp, QMouseEvent(QEvent.MouseMove, QPointF(x, y), QPointF(vp.mapToGlobal(QPointF(x, y))),
                                               Qt.NoButton, Qt.NoButton, Qt.NoModifier))

    def test_pointing_at_the_top_edge_brings_the_controls_and_moving_down_puts_them_away(self):
        self.open(make_pdf("plain.pdf", [(612, 792)] * 3))
        self.assertFalse(self.reader.bar.isVisible())
        self.point(300)
        self.point(2)
        settle(400)
        self.assertTrue(self.reader.bar.isVisible())
        self.point(40)                                  # over the bar's own height: stays
        settle(400)
        self.assertTrue(self.reader.ui_visible)
        self.point(300)                                 # well below it: goes
        settle(600)
        self.assertFalse(self.reader.ui_visible)
        self.assertFalse(self.reader.bar.isVisible())

    def test_passing_the_top_edge_quickly_does_nothing(self):
        self.open(make_pdf("plain.pdf", [(612, 792)] * 3))
        self.point(300)
        self.point(3)
        settle(40)
        self.point(200)
        settle(400)
        self.assertFalse(self.reader.ui_visible)

    def test_m_pins_the_controls_until_m_again_or_a_click_on_the_page(self):
        self.open(make_pdf("plain.pdf", [(612, 792)] * 3))
        QTest.keyClick(self.canvas, Qt.Key_M)
        settle(300)
        self.assertTrue(self.reader.bar.isVisible())
        self.point(400)                                 # moving down doesn't put pinned controls away
        settle(500)
        self.assertTrue(self.reader.ui_visible)
        QTest.mouseClick(self.reader.night_btn, Qt.LeftButton)       # using them doesn't either
        settle(300)
        self.assertTrue(self.reader.ui_visible)
        self.assertTrue(self.reader.night_btn.isChecked())
        QTest.mouseClick(self.canvas.viewport(), Qt.LeftButton, Qt.NoModifier, self.canvas.viewport().rect().center())
        settle(400)
        self.assertFalse(self.reader.ui_visible)
        QTest.keyClick(self.canvas, Qt.Key_M)
        settle(300)
        self.assertTrue(self.reader.ui_visible)
        QTest.keyClick(self.canvas, Qt.Key_M)
        settle(300)
        self.assertFalse(self.reader.ui_visible)
        self.reader.set_night(False)

    def test_the_window_buttons_are_in_the_bar(self):
        self.open(make_pdf("plain.pdf", [(612, 792)] * 3))
        from PySide6.QtWidgets import QToolButton
        names = [b.objectName() for b in self.reader.bar.findChildren(QToolButton) if b.objectName()]
        self.assertEqual(names, ["winButton", "winButton", "winClose"])
        QTest.keyClick(self.canvas, Qt.Key_M)
        settle(200)
        QTest.mouseClick(self.reader.fullscreen_btn, Qt.LeftButton)
        settle(400)
        self.assertTrue(self.win.isFullScreen())
        self.assertIn("Leave full screen", self.reader.fullscreen_btn.toolTip())
        QTest.mouseClick(self.reader.fullscreen_btn, Qt.LeftButton)
        settle(400)
        self.assertFalse(self.win.isFullScreen())
        self.assertTrue(self.reader.fullscreen_btn.toolTip().startswith("Full screen"))


    # ------------------------------------------------------------------ double-click: the word, not the comma

    def test_double_click_selects_the_word_without_the_punctuation_next_to_it(self):
        self.open(make_pdf("words.pdf", [(612, 792)], text={0: "The heart, (lungs) and kidney."}))
        settle(1500, until=lambda: self.canvas.page_text(0) is not None)
        text = self.canvas.page_text(0)
        chars = "".join(c[4] for c in text.chars)
        self.clock = 1_000_000
        for word in ("heart", "lungs", "kidney"):
            i = chars.index(word) + 2                                 # a letter in the middle of it
            x0, y0, x1, y1, *_ = text.chars[i]
            r, z = self.canvas._rects[0], self.canvas.page_scale(0)
            from PySide6.QtCore import QPointF
            from PySide6.QtGui import QMouseEvent
            pos = QPointF(r.left() + (x0 + x1) / 2 * z - self.canvas.horizontalScrollBar().value(),
                          r.top() + (y0 + y1) / 2 * z - self.canvas.verticalScrollBar().value())
            vp = self.canvas.viewport()
            for kind, ms, buttons in ((QEvent.MouseButtonPress, 0, Qt.LeftButton), (QEvent.MouseButtonRelease, 20, Qt.NoButton),
                                      (QEvent.MouseButtonPress, 90, Qt.LeftButton), (QEvent.MouseButtonRelease, 110, Qt.NoButton)):
                ev = QMouseEvent(kind, pos, vp.mapToGlobal(pos), Qt.LeftButton, buttons, Qt.NoModifier)
                ev.setTimestamp(self.clock + ms)       # two clicks 90 ms apart: a double-click
                QApplication.sendEvent(vp, ev)
            self.clock += 10_000
            self.assertEqual(self.canvas.selected_text(), word)

    # ------------------------------------------------------------------ translate / search the selected text

    GOOGLE = {"sentences": [{"trans": "اشتعال", "orig": "inflammation"}], "src": "en",
              "dict": [{"pos": "noun", "terms": ["التهاب", "اشتعال", "تأجيج"]}],
              "definitions": [{"pos": "noun", "entry": [{"gloss": "a reddened, swollen, hot, painful part of the body."}]}]}

    def select(self, word):
        self.open(make_pdf("translate.pdf", [(612, 792)], text={0: "The signs of inflammation are clear."}))
        settle(1500, until=lambda: self.canvas.page_text(0) is not None)
        chars = "".join(c[4] for c in self.canvas.page_text(0).chars)
        i = chars.index(word)
        self.canvas._sel = ((0, i), (0, i + len(word) - 1))
        self.canvas.viewport().update()
        self.asked = []
        from reed.translate import parse
        self.reader.translator.translate = lambda text: (self.asked.append(text),
                                                         self.reader.translator.done.emit(parse(self.GOOGLE)))

    def word_point(self, word):
        from PySide6.QtCore import QPointF
        text = self.canvas.page_text(0)
        i = "".join(c[4] for c in text.chars).index(word) + 2
        x0, y0, x1, y1, *_ = text.chars[i]
        r, z = self.canvas._rects[0], self.canvas.page_scale(0)
        return QPointF(r.left() + (x0 + x1) / 2 * z - self.canvas.horizontalScrollBar().value(),
                       r.top() + (y0 + y1) / 2 * z - self.canvas.verticalScrollBar().value())

    def test_t_shows_the_translation_meanings_and_definitions_just_below_the_selection(self):
        self.select("inflammation")
        QTest.keyClick(self.canvas, Qt.Key_T)
        settle(400)
        self.assertEqual(self.asked, ["inflammation"])
        panel = self.reader.translate_panel
        self.assertTrue(panel.isVisible())
        shown = self.reader.translate_label.text()
        for part in ("التهاب", "التهاب، اشتعال، تأجيج", "Definitions", "swollen"):
            self.assertIn(part, shown)
        self.assertGreater(panel.y(), self.word_point("inflammation").y())

    def test_a_click_elsewhere_or_the_mouse_back_button_closes_the_translation_and_does_nothing_else(self):
        from PySide6.QtCore import QPoint
        self.select("inflammation")
        vp = self.canvas.viewport()
        for button in (Qt.LeftButton, Qt.BackButton):
            QTest.keyClick(self.canvas, Qt.Key_T)
            settle(400)
            self.assertTrue(self.reader.translate_panel.isVisible())
            QTest.mouseClick(vp, button, Qt.NoModifier, QPoint(vp.width() - 20, vp.height() - 20))
            settle(400)
            self.assertFalse(self.reader.translate_panel.isVisible())
            self.assertIs(self.win.stack.currentWidget(), self.reader)      # (the back button didn't leave the book)
            self.assertTrue(self.canvas.has_selection())                    # (the click didn't clear it)

    def test_right_click_on_the_selection_offers_translate_and_search(self):
        from reed import translate
        self.select("inflammation")
        opened = []
        real, translate.open_url = translate.open_url, opened.append
        try:
            QTest.mouseClick(self.canvas.viewport(), Qt.RightButton, Qt.NoModifier, self.word_point("inflammation").toPoint())
            settle(300)
            menu = self.reader._menu
            self.assertTrue(menu.isVisible())
            actions = {a.text().split("\t")[0]: a for a in menu.actions()}
            self.assertIn("Translate", actions)
            actions["Search Google"].trigger()
            self.assertEqual(opened, ["https://www.google.com/search?q=inflammation"])
            menu.close()
        finally:
            translate.open_url = real
        self.assertTrue(self.canvas.has_selection())

    def test_a_page_is_shown_pixel_for_pixel(self):
        """Not resampled: what's on screen is exactly what MuPDF drew (so text is as sharp as it can be)."""
        path = make_pdf("exact.pdf", [(595.304, 841.89)] * 2, text={0: "sharp little letters"})
        for cap in (8_000_000, 100_000):                     # as a whole page, and as a deep zoom's detail
            with mock.patch.object(pdfcanvas, "BASE_PIXELS", cap):
                self.win.open_pdf(path)
                settle(3000, lambda: self.canvas._last_want == ((), (0,)))
                self.canvas.verticalScrollBar().setValue(37)
                settle(300)
                shown = self.canvas.viewport().grab().toImage()
                scale, r = self.canvas._scale(0), self.canvas._rects[0]
                x0, y0 = round(r.left()), round(r.top() - 37)
                pix = pymupdf.open(path)[0].get_pixmap(matrix=pymupdf.Matrix(scale, scale))
                differ = sum(shown.pixelColor(x0 + x, y).getRgb()[:3] != pix.pixel(x, y - y0)
                             for x in range(100, 500, 2) for y in range(60, 200, 2))
                self.assertEqual(differ, 0)
                self.win.show_library()
                settle(100)

    def test_every_page_has_its_size_without_being_loaded(self):
        """Rotated and cropped pages too: the quick way gives what loading each page gives."""
        doc = pymupdf.open()
        for k in range(4):
            doc.new_page(width=300 + k, height=500)
        doc[1].set_rotation(90)
        doc[2].set_cropbox(pymupdf.Rect(10, 20, 200, 300))
        doc[3].set_rotation(270)
        doc[3].set_cropbox(pymupdf.Rect(10, 20, 200, 300))
        for (w, h), page in zip(renderworker.page_sizes(doc), doc):
            self.assertAlmostEqual(w, page.rect.width, 2)
            self.assertAlmostEqual(h, page.rect.height, 2)

    def test_a_crashed_worker_is_replaced_and_the_page_comes_back(self):
        self.win.open_pdf(make_pdf("crash.pdf", [(400, 600)] * 3))
        settle(2000, lambda: self.canvas._fresh(0))
        old = self.reader.client._proc
        old.kill()
        settle(3000, lambda: self.reader.client._proc is not old)
        self.assertIsNot(self.reader.client._proc, old)
        self.canvas.go_to_page(2)
        self.canvas._cache.clear()
        settle(5000, lambda: 2 in self.canvas._cache)
        self.assertIn(2, self.canvas._cache)

    def test_the_contents_list_shows_changes_though_its_rows_are_kept_as_a_picture(self):
        self.win.open_pdf(make_pdf("toc.pdf", [(400, 600)] * 4, toc=[[1, "One", 1], [2, "Inside", 2], [1, "Two", 3]]))
        self.reader.toggle_toc()
        settle(400)
        tree = self.reader.toc

        def look():
            settle(30)
            return tree.viewport().grab().toImage()
        first = look()
        self.assertEqual(first, look())
        tree.topLevelItem(0).setExpanded(not tree.topLevelItem(0).isExpanded())
        folded = look()
        self.assertNotEqual(first, folded)
        tree.topLevelItem(1).setText(0, "Renamed")
        self.assertNotEqual(folded, look())

    def test_deep_zoom_image_lasts_while_scrolling(self):
        """An A4 page 595.304 pt wide: its sharp image, asked for in rounded points, still covers the page's edge
        (it was taken for too small, so every scroll step rendered it again)."""
        with mock.patch.object(pdfcanvas, "BASE_PIXELS", 100_000):       # any zoom counts as deep
            self.win.open_pdf(make_pdf("a4.pdf", [(595.304, 841.89)] * 3))
            settle(3000, lambda: self.canvas._last_want == ((), (0,)))      # nothing left to render
            self.assertTrue(self.canvas._needs_detail(0))
            self.assertTrue(self.canvas._detail_ok(0))
            before = self.canvas._detail[0][2].cacheKey()
            for y in range(0, 100, 10):
                self.canvas.verticalScrollBar().setValue(y)
                self.canvas.viewport().repaint()
                settle(30)
            self.assertEqual(self.canvas._detail[0][2].cacheKey(), before, "the same image all along")


class TranslateTextTest(unittest.TestCase):
    def test_pdf_lines_become_running_text(self):
        from reed.translate import clean
        self.assertEqual(clean("the inflam-\nmation of the\n  heart "), "the inflammation of the heart")

    def test_googles_answer_is_read(self):
        from reed.translate import parse
        r = parse(ReaderTest.GOOGLE)
        self.assertEqual(r["translation"], "التهاب")                   # a word: the dictionary's first meaning
        self.assertEqual(r["meanings"], [("noun", ["التهاب", "اشتعال", "تأجيج"])])
        self.assertEqual(r["definitions"], [("noun", ["a reddened, swollen, hot, painful part of the body."])])
        self.assertEqual(parse({"sentences": [{"trans": "يضخ "}, {"trans": "القلب"}]})["translation"], "يضخ القلب")


class TipTest(unittest.TestCase):
    """Hover labels are reed's own ink-dark label, never Qt's white box."""

    def test_a_hover_shows_reeds_label(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QHelpEvent
        from PySide6.QtWidgets import QToolButton
        from reed.tooltip import TipFilter
        tips = TipFilter()
        app.installEventFilter(tips)
        try:
            b = QToolButton()
            b.setToolTip("Night pages  (Ctrl+I)")
            b.show()
            settle(50)
            QApplication.sendEvent(b, QHelpEvent(QEvent.ToolTip, QPoint(5, 5), b.mapToGlobal(QPoint(5, 5))))
            self.assertTrue(tips.tip.isVisible())
            self.assertEqual(tips.tip.lines, ["Night pages  (Ctrl+I)"])
            img = tips.tip.grab().toImage()
            c = img.pixelColor(img.width() // 2, 3)
            self.assertLess(c.lightness(), 90, "dark, not a white box")
            QApplication.sendEvent(b, QEvent(QEvent.Leave))
            self.assertFalse(tips.tip.isVisible())
        finally:
            app.removeEventFilter(tips)


class WordTest(unittest.TestCase):
    """Which characters a double-click picks (PageText.word_bounds), without a window."""

    def word(self, line, at):
        from reed.pdfcanvas import PageText
        text = PageText([(k * 6.0, 0.0, k * 6.0 + 5, 10.0, c, 0) for k, c in enumerate(line)])
        lo, hi = text.word_bounds(line.index(at))
        return line[lo:hi + 1]

    def test_punctuation_at_the_ends_stays_out(self):
        self.assertEqual(self.word("the heart, and", "ea"), "heart")
        self.assertEqual(self.word("see (lungs).", "un"), "lungs")
        self.assertEqual(self.word("“quoted” word", "uot"), "quoted")
        self.assertEqual(self.word("end.", "e"), "end")
        self.assertEqual(self.word("القلب، والرئة", "قل"), "القلب")          # the Arabic comma too

    def test_punctuation_inside_stays_in(self):
        self.assertEqual(self.word("don't stop", "on"), "don't")
        self.assertEqual(self.word("COVID-19, again", "VI"), "COVID-19")
        self.assertEqual(self.word("e.g. this", "e."), "e.g")

    def test_symbols_and_marks_stay(self):
        self.assertEqual(self.word("about 50% of", "50"), "50%")
        self.assertEqual(self.word("كَتَبَ.", "كَ"), "كَتَبَ")                   # Arabic vowel marks are part of the word

    def test_nothing_but_punctuation_is_kept_as_it_is(self):
        self.assertEqual(self.word("wait ... then", "..."), "...")


if __name__ == "__main__":
    unittest.main()

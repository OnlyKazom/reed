"""The game controller, fed made-up pad events (never the real pad or /dev/uinput), in a temp sandbox."""
import os
import sys
import tempfile
import time
import unittest

SANDBOX = tempfile.mkdtemp(prefix="reed-gamepad-test-", dir=os.path.expanduser("~/.cache"))
for var in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR"):
    os.environ[var] = os.path.join(SANDBOX, var.lower())        # never the real library, settings or the open app's socket
    os.makedirs(os.environ[var], mode=0o700)
with open(os.path.join(os.environ["XDG_CONFIG_HOME"], "user-dirs.dirs"), "w") as f:
    f.write(f'XDG_DOCUMENTS_DIR="{SANDBOX}/documents"\n')
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pymupdf
from PySide6.QtCore import QPointF, QSettings
from PySide6.QtWidgets import QApplication

from reed import gamepad, theme
from reed.app import MainWindow
from reed.gamepad import E

app = QApplication.instance() or QApplication([])
theme.apply(app)
QSettings("reed", "reed").setValue("animations", False)


def settle(ms=300, until=None):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end and not (until and until()):
        app.processEvents()
        time.sleep(0.005)


class FakeOut:
    """Stands in for the virtual mouse + keyboard: remembers what was sent."""
    def __init__(self):
        self.sent = []

    def write(self, kind, code, value):
        self.sent.append((kind, code, value))

    def syn(self):
        pass

    def close(self):
        pass


class FakePad:
    def capabilities(self):
        return {}

    def close(self):
        pass


class GamepadTest(unittest.TestCase):
    def setUp(self):
        self.win = MainWindow()
        self.win.resize(1200, 800)
        self.win.show()
        settle()
        self.pad = gamepad.Gamepad(self.win)
        self.pad._active = lambda: True                 # (off-screen, the app is never "active")
        self.out = FakeOut()
        self.pad.attach(FakePad(), self.out)

    def tearDown(self):
        self.win.close()
        settle(100)

    def press(self, code):
        self.pad.handle(E.EV_KEY, code, 1)
        self.pad.handle(E.EV_KEY, code, 0)

    def hold_axis(self, code, value, ms=200):
        self.pad.handle(E.EV_ABS, code, value)
        settle(ms)
        self.pad.handle(E.EV_ABS, code, 0 if code not in gamepad.TRIGGERS else 0)
        settle(40)

    def test_buttons_become_mouse_buttons_and_keys(self):
        self.pad.handle(E.EV_KEY, E.BTN_A, 1)
        self.assertEqual(self.out.sent[-1], (E.EV_KEY, E.BTN_LEFT, 1))      # held: a drag can start
        self.pad.handle(E.EV_KEY, E.BTN_A, 0)
        self.assertEqual(self.out.sent[-1], (E.EV_KEY, E.BTN_LEFT, 0))
        self.press(E.BTN_X)
        self.assertIn((E.EV_KEY, E.BTN_RIGHT, 1), self.out.sent)
        self.press(E.BTN_B)
        self.assertIn((E.EV_KEY, E.KEY_ESC, 1), self.out.sent)
        self.pad.handle(E.EV_ABS, E.ABS_HAT0X, 1)
        self.pad.handle(E.EV_ABS, E.ABS_HAT0X, 0)
        self.assertEqual(self.out.sent[-2:], [(E.EV_KEY, E.KEY_RIGHT, 1), (E.EV_KEY, E.KEY_RIGHT, 0)])

    def test_left_stick_moves_the_pointer(self):
        self.hold_axis(E.ABS_X, 32767)
        moved = sum(v for k, c, v in self.out.sent if k == E.EV_REL and c == E.REL_X)
        self.assertGreater(moved, 100)
        self.assertFalse(self.pad._tick.isActive())                         # stops when the stick is let go

    def test_right_stick_moves_the_map_and_triggers_zoom_it(self):
        m = self.win.library.map
        pan, zoom = QPointF(m.pan), m.zoom
        self.hold_axis(E.ABS_RX, 32767)
        self.assertLess(m.pan.x(), pan.x() - 50)                            # pushed right: the map slides left
        self.hold_axis(E.ABS_RZ, 1023, 300)
        self.assertGreater(m.zoom, zoom * 1.1)

    def test_y_opens_search_with_a_keyboard_that_types(self):
        lib = self.win.library
        self.press(E.BTN_Y)
        settle(50)
        self.assertTrue(self.pad.keys.isVisible())
        self.assertIs(QApplication.focusWidget(), lib.search)
        self.press(E.BTN_A)                                                 # the lit key: q
        self.press(E.BTN_X)                                                 # space
        self.pad.handle(E.EV_ABS, E.ABS_HAT0X, 1)                           # → w
        self.press(E.BTN_A)
        self.assertEqual(lib.search.text(), "q w")
        self.press(E.BTN_B)
        self.assertEqual(lib.search.text(), "q ")
        self.assertEqual([s for s in self.out.sent if s[0] == E.EV_KEY], [])  # nothing went to the mouse / keys
        self.press(E.BTN_Y)
        self.assertFalse(self.pad.keys.isVisible())

    def test_reader_right_stick_scrolls_and_triggers_zoom(self):
        path = os.path.join(SANDBOX, "long.pdf")
        doc = pymupdf.open()
        for _ in range(8):
            doc.new_page(width=595, height=842)
        doc.save(path)
        self.win.open_pdf(path)
        settle(600)
        canvas = self.win.reader.canvas
        top = canvas.verticalScrollBar().value()
        self.hold_axis(E.ABS_RY, 32767)
        self.assertGreater(canvas.verticalScrollBar().value(), top + 100)
        zoom = canvas.zoom
        self.hold_axis(E.ABS_Z, 1023, 300)                                  # left trigger: out
        self.assertLess(canvas.zoom, zoom * 0.9)

    def test_nothing_happens_while_reed_is_not_the_active_window(self):
        self.pad._active = lambda: False
        self.press(E.BTN_A)
        self.press(E.BTN_START)
        self.assertEqual(self.out.sent, [])
        self.assertFalse(self.win.isFullScreen())


if __name__ == "__main__":
    unittest.main()

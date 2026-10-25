"""The library's sync button: a click asks the tablet to sync now, a right-click opens the sync settings.
In a temp sandbox (its own config, data and runtime dir); a small stand-in plays reed on the tablet, listening."""
import hashlib
import hmac
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest

SANDBOX = tempfile.mkdtemp(prefix="reed-syncbutton-test-", dir=os.path.expanduser("~/.cache"))
for var in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR"):
    os.environ[var] = os.path.join(SANDBOX, var.lower())        # never the real pairing, library or the open app's socket
    os.makedirs(os.environ[var], mode=0o700)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from reed import syncbridge, syncd, theme

app = QApplication.instance() or QApplication([])
theme.apply(app)
TOKEN = "ab" * 32


def settle(until, ms=5000):
    end = time.monotonic() + ms / 1000
    while not until() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    return until()


def pair(addr="127.0.0.1"):
    syncd.write_json(os.path.join(syncd.data_dir(), "devices.json"),
                     {"tab1": {"name": "Test tablet", "token": TOKEN, "paired": 1, "addr": addr}})


class SyncButtonTest(unittest.TestCase):
    def setUp(self):
        self.opened = []
        syncbridge.PairDialog.exec = lambda dlg: self.opened.append(dlg) or 0      # record it instead of waiting for a person
        syncd.write_json(os.path.join(syncd.data_dir(), "devices.json"), {})
        self.btn = syncbridge.SyncButton()
        self.btn.show()

    def tearDown(self):
        self.btn.close()

    def test_no_tablet_yet_a_click_opens_the_settings(self):
        QTest.mouseClick(self.btn, Qt.LeftButton)
        self.assertEqual(1, len(self.opened))

    def test_a_right_click_opens_the_settings(self):
        pair()
        QApplication.sendEvent(self.btn, QContextMenuEvent(QContextMenuEvent.Mouse, QPoint(5, 5), self.btn.mapToGlobal(QPoint(5, 5))))
        self.assertEqual(1, len(self.opened))
        self.assertEqual("idle", self.btn.state, "and it didn't start a sync")

    def test_a_click_nudges_the_tablet_and_it_turns_until_the_sync_is_done(self):
        lsn = socket.socket()
        lsn.bind(("127.0.0.1", 0))
        lsn.listen(1)
        syncd.NUDGE_PORT = lsn.getsockname()[1]
        pair()
        server = syncd.Helper().me["id"]
        heard = []

        def tablet():                                  # reed on the tablet: checks it's the paired computer
            s, _ = lsn.accept()
            c = syncd.Conn(s)
            c.send({"op": "hello", "device": "tab1", "nonce": "xyz"})
            m = c.recv()
            ok = m.get("server") == server and hmac.compare_digest(
                hmac.new(bytes.fromhex(TOKEN), b"xyz", hashlib.sha256).hexdigest(), m.get("mac", ""))
            heard.append(ok)
            c.send({"op": "ok"})
            s.close()
        threading.Thread(target=tablet, daemon=True).start()

        QTest.mouseClick(self.btn, Qt.LeftButton)
        self.assertTrue(settle(lambda: heard), "the tablet was asked")
        self.assertEqual([True], heard)
        self.assertEqual([], self.opened)
        settle(lambda: self.btn.angle != 0, 1000)
        self.assertEqual("syncing", self.btn.state)
        self.assertNotEqual(0, self.btn.angle, "it turns")
        self.btn.started()                             # the helper: a sync begins…
        self.btn.finished()                            # …and ends
        self.assertEqual("idle", self.btn.state)
        self.assertIn("Synced at", self.btn.toolTip())
        lsn.close()

    def test_a_tablet_that_cant_be_reached_says_why(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        syncd.NUDGE_PORT = s.getsockname()[1]          # nothing listens there
        s.close()
        pair()
        QTest.mouseClick(self.btn, Qt.LeftButton)
        self.assertTrue(settle(lambda: self.btn.state == "error"))
        self.assertIn("Couldn't reach the tablet", self.btn.toolTip())
        self.assertIn("reed isn't open on it", self.btn.toolTip())


if __name__ == "__main__":
    unittest.main()

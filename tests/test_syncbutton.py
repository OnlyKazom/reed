"""Syncing from the open app: the library's sync button (click = sync now, right-click = the Sync window), the Sync
window's account creation / login, and the sync running against a real sync server on this machine.
In a temp sandbox (its own config, data and library)."""
import os
import socket
import sys
import tempfile
import threading
import time
import unittest

SANDBOX = tempfile.mkdtemp(prefix="reed-syncbutton-test-", dir=os.path.expanduser("~/.cache"))
for var in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR"):
    os.environ[var] = os.path.join(SANDBOX, var.lower())        # never the real login, library or settings
    os.makedirs(os.environ[var], mode=0o700)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from reed import syncbridge, theme
from reed.syncclient import Client
from reed.syncd import Server
from reed.syncpc import Fingerprints, PcLibrary

app = QApplication.instance() or QApplication([])
theme.apply(app)


def settle(until, ms=8000):
    end = time.monotonic() + ms / 1000
    while not until() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    return until()


class FakeWindow(QWidget):
    """What the sync needs from reed's main window."""

    def __init__(self, lib):
        super().__init__()
        self.lib = lib
        self.library = type("L", (), {"store": lib.store})()
        self.settings = lib.settings
        self.calls = []

    def sync_flush(self):
        self.calls.append("flush")

    def sync_reload(self, moved, trashed):
        self.calls.append("reload")


class SyncButtonTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir=SANDBOX)
        self.server = Server(os.path.join(self.tmp, "server"))
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(4)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()
        d = os.path.join(self.tmp, "pc")
        self.lib = PcLibrary(os.path.join(d, "library.json"), os.path.join(d, "Documents", "reed"),
                             QSettings(os.path.join(d, "reed.conf"), QSettings.IniFormat), Fingerprints(os.path.join(d, "fp.json")))
        self.win = FakeWindow(self.lib)
        self.client = Client(os.path.join(self.tmp, "sync"))
        self.mgr = syncbridge.SyncManager(self.win, self.client, lambda: self.lib)
        self.opened = []
        self._exec = syncbridge.SyncDialog.exec
        syncbridge.SyncDialog.exec = lambda dlg: self.opened.append(dlg) or 0      # record it instead of waiting for a person
        self.btn = syncbridge.SyncButton()
        self.btn.attach(self.mgr)
        self.btn.show()

    def _serve(self):
        while True:
            try:
                s, a = self.srv.accept()
            except OSError:
                return
            try:
                self.server.serve(s, a[0])
            except Exception as e:
                print("server:", repr(e))
            finally:
                s.close()

    def tearDown(self):
        syncbridge.SyncDialog.exec = self._exec
        self.btn.close()
        self.srv.close()

    def login(self):
        self.assertIsNone(self.client.login("127.0.0.1", self.port, "me", "pw", create=True))

    def test_not_logged_in_a_click_opens_the_sync_window(self):
        QTest.mouseClick(self.btn, Qt.LeftButton)
        self.assertEqual(1, len(self.opened))
        self.assertEqual([], self.win.calls)

    def test_a_right_click_opens_the_sync_window(self):
        self.login()
        QApplication.sendEvent(self.btn, QContextMenuEvent(QContextMenuEvent.Mouse, QPoint(5, 5), self.btn.mapToGlobal(QPoint(5, 5))))
        self.assertEqual(1, len(self.opened))
        self.assertEqual("idle", self.btn.state, "and it didn't start a sync")

    def test_holding_it_opens_the_sync_window_instead_of_syncing(self):
        self.login()
        QTest.mousePress(self.btn, Qt.LeftButton)
        end = time.monotonic() + (syncbridge.SyncButton.HOLD_MS + 150) / 1000
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.005)
        self.assertEqual(1, len(self.opened))
        QTest.mouseRelease(self.btn, Qt.LeftButton)
        self.assertEqual("idle", self.btn.state, "letting go after a hold doesn't sync")
        self.assertEqual([], self.win.calls)

    def test_a_click_syncs_and_it_turns_until_the_sync_is_done(self):
        self.login()
        f = self.lib.store.add_folder("Anatomy")
        src = os.path.join(self.tmp, "upper limb.pdf")
        with open(src, "w") as fh:
            fh.write("%PDF upper limb\n" * 1000)
        self.lib.store.place_files(f["id"], [src])
        QTest.mouseClick(self.btn, Qt.LeftButton)
        self.assertEqual("syncing", self.btn.state)
        turned = []
        self.btn._spin.timeout.connect(lambda: turned.append(self.btn.angle))
        self.assertTrue(settle(lambda: self.btn.state != "syncing"))
        self.assertTrue(settle(lambda: not self.btn._spin.isActive(), 3000), "then it comes to rest")
        self.assertGreaterEqual(max(turned), 359, "a click turns it once all the way round")
        self.assertEqual(0, self.btn.angle)
        self.assertEqual("idle", self.btn.state, self.btn.toolTip())
        self.assertIn("Synced at", self.btn.toolTip())
        self.assertEqual(["flush"], self.win.calls, "nothing new came back, so the library isn't reloaded")
        self.assertEqual(1, len(os.listdir(os.path.join(self.tmp, "server", "files"))), "the book is on the server")
        self.assertEqual([], self.opened)

    def test_a_change_here_is_synced_by_itself_a_moment_later(self):
        self.login()
        f = self.lib.store.add_folder("Anatomy")
        self.mgr.start()
        self.assertTrue(settle(lambda: self.mgr.last is not None), "it syncs when reed opens")
        self.assertTrue(self.mgr.last["ok"], self.mgr.last)
        src = os.path.join(self.tmp, "lower limb.pdf")
        with open(src, "w") as fh:
            fh.write("%PDF lower limb\n" * 1000)
        time.sleep(0.05)                                       # (a new modification time for library.json)
        self.lib.store.place_files(f["id"], [src])
        files = os.path.join(self.tmp, "server", "files")
        self.assertTrue(settle(lambda: len(os.listdir(files)) == 1, 6000), "the new book went up without a click")

    def test_a_server_that_cant_be_reached_says_why(self):
        self.login()
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.client.cfg["port"] = s.getsockname()[1]           # nothing listens there
        s.close()
        self.client._scanned = time.monotonic()                # (don't look around the whole network in a test)
        QTest.mouseClick(self.btn, Qt.LeftButton)
        self.assertTrue(settle(lambda: self.btn.state == "error"))
        self.assertIn("Can't reach", self.btn.toolTip())

    def test_the_sync_window_creates_the_account_then_logs_in_elsewhere(self):
        found = [{"host": "127.0.0.1", "port": self.port, "server": self.server.me["id"], "name": "phone", "account": False}]
        syncbridge.find_servers = lambda: found
        dlg = syncbridge.SyncDialog(self.mgr)
        self.assertTrue(settle(lambda: dlg.go.isEnabled()))
        self.assertEqual("Create account", dlg.go.text())
        dlg.user.setText("me")
        dlg.password.setText("pw1")
        dlg.again.setText("pw2")
        dlg.go.click()
        self.assertIn("aren't the same", dlg.status.text())
        dlg.again.setText("pw1")
        dlg.go.click()
        self.assertTrue(self.client.logged_in)
        self.assertTrue(settle(lambda: not self.mgr.busy and self.mgr.last is not None), "and it syncs right away")
        dlg.close()

        # another device: the server has an account now, so it's a login
        other = syncbridge.SyncManager(self.win, Client(os.path.join(self.tmp, "sync2")), lambda: self.lib)
        found[0]["account"] = True
        dlg = syncbridge.SyncDialog(other)
        self.assertTrue(settle(lambda: dlg.go.isEnabled()))
        self.assertEqual("Log in", dlg.go.text())
        dlg.user.setText("me")
        dlg.password.setText("nope")
        dlg.go.click()
        self.assertEqual("Wrong name or password.", dlg.status.text())
        dlg.password.setText("pw1")
        dlg.go.click()
        self.assertTrue(other.client.logged_in)
        dlg.close()


if __name__ == "__main__":
    unittest.main()

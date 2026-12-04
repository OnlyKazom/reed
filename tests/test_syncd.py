"""The sync server end to end over TCP: the account (create, log in, wrong password), first syncs, books going
from one device to the other through the server, deletions, the planner and the mass-deletion guard.
Two computers' libraries stand in for the computer and the tablet (both speak the same protocol)."""
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest

SANDBOX = tempfile.mkdtemp(prefix="reed-syncd-test-", dir=os.path.expanduser("~/.cache"))
for var in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR"):
    os.environ[var] = os.path.join(SANDBOX, var.lower())
    os.makedirs(os.environ[var])
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QSettings

from reed.syncclient import Client
from reed.syncd import Conn, Server
from reed.syncpc import Fingerprints, PcLibrary


def make(name):
    d = os.path.join(SANDBOX, name)
    return PcLibrary(os.path.join(d, "library.json"), os.path.join(d, "Documents", "reed"),
                     QSettings(os.path.join(d, "reed.conf"), QSettings.IniFormat), Fingerprints(os.path.join(d, "fp.json")))


def pdf(text, kb=50):
    p = os.path.join(SANDBOX, "src", text + ".pdf")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(("%PDF " + text + "\n") * (kb * 100))
    return p


def names(lib):
    return sorted(os.path.basename(p) for f in lib.store.folders for p in lib.store.files(f))


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir=SANDBOX)
        self.server = Server(os.path.join(self.tmp, "server"))
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(4)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()
        self.pc, self.tab = make(os.path.join(self.tmp, "pc")), make(os.path.join(self.tmp, "tablet"))
        self.pc_c = Client(os.path.join(self.tmp, "pc-sync"))
        self.tab_c = Client(os.path.join(self.tmp, "tab-sync"))

    def _serve(self):
        while True:
            try:
                s, a = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._one, args=(s, a), daemon=True).start()

    def _one(self, s, a):
        try:
            self.server.serve(s, a[0])
        except Exception as e:                             # shown in the test output
            print("server:", repr(e))
        finally:
            s.close()

    def tearDown(self):
        self.srv.close()

    def login(self, client, password="sesame", create=False, user="Kazom"):
        return client.login("127.0.0.1", self.port, user, password, create=create)

    def test_account_create_login_and_wrong_password(self):
        self.assertIn("no account", self.login(self.tab_c))
        self.assertIsNone(self.login(self.pc_c, create=True))
        self.assertTrue(self.pc_c.logged_in)
        for path in (os.path.join(self.tmp, "server", "account.json"), self.pc_c.path):
            with open(path) as f:
                self.assertNotIn("sesame", f.read(), "the password is kept nowhere")
        self.assertIn("already has an account", self.login(self.tab_c, create=True, password="other"))
        self.assertEqual("Wrong name or password.", self.login(self.tab_c, password="wrong"))
        self.assertEqual("Wrong name or password.", self.login(self.tab_c, user="someone"))
        self.assertIsNone(self.login(self.tab_c, user="kazom "))            # the name isn't case-sensitive
        # a device the server doesn't know (any more) is logged out
        self.tab_c.cfg["token"] = "00" * 32
        r = self.tab_c.sync_once(self.tab)
        self.assertFalse(r["ok"])
        self.assertTrue(r["loggedout"])
        self.assertFalse(self.tab_c.logged_in)

    def test_two_devices_sync_through_the_server(self):
        pf = self.pc.store.add_folder("Internal medicine")
        self.pc.store.place_files(pf["id"], [pdf("L1"), pdf("L2"), pdf("big", kb=3000)])
        tf = self.tab.store.add_folder("Internal medicine")
        self.tab.store.place_files(tf["id"], [pdf("L1"), pdf("tablet-only")])
        self.assertIsNone(self.login(self.pc_c, create=True))
        self.assertIsNone(self.login(self.tab_c))

        # the computer goes first (the tablet is off): its books land on the server
        self.assertTrue(self.pc_c.sync_once(self.pc)["ok"])
        self.assertEqual(3, len(os.listdir(os.path.join(self.tmp, "server", "files"))))
        # later the tablet (the computer is off now): it gets them, and its own go up
        r = self.tab_c.sync_once(self.tab)
        self.assertTrue(r["ok"], r)
        self.assertEqual(["L1.pdf", "L2.pdf", "big.pdf", "tablet-only.pdf"], names(self.tab))
        self.assertEqual(os.path.getsize(pdf("big", kb=3000)),
                         os.path.getsize(os.path.join(self.tab.store.root, "Internal medicine", "big.pdf")))
        self.assertTrue(self.pc_c.sync_once(self.pc)["ok"])
        self.assertEqual(names(self.tab), names(self.pc))
        before = os.path.getmtime(self.pc.store.path)
        r = self.pc_c.sync_once(self.pc)
        self.assertEqual("Up to date", r["note"])
        self.assertFalse(r["changed"])
        self.assertEqual(before, os.path.getmtime(self.pc.store.path), "nothing new: the library isn't rewritten")

        # deleted on the tablet → gone from the server and then from the computer (into its trash)
        f = self.tab.store.folders[0]
        victim = [p for p in self.tab.store.files(f) if p.endswith("L2.pdf")][0]
        self.tab.store.delete_file(f["id"], victim)
        self.assertTrue(self.tab_c.sync_once(self.tab)["ok"])
        self.assertEqual(3, len(os.listdir(os.path.join(self.tmp, "server", "files"))))
        self.assertEqual(1, len(os.listdir(os.path.join(self.tmp, "server", "trash"))), "kept a while, just in case")
        r = self.pc_c.sync_once(self.pc)
        self.assertTrue(r["ok"])
        self.assertNotIn("L2.pdf", names(self.pc))
        self.assertTrue(any(p.endswith("L2.pdf") for p in r["trashed"]))

        # a renamed folder on the computer reaches the tablet
        self.pc.store.reload()
        self.pc.store.update_folder(self.pc.store.folders[0]["id"], name="Medicine")
        self.assertTrue(self.pc_c.sync_once(self.pc)["ok"])
        self.assertTrue(self.tab_c.sync_once(self.tab)["ok"])
        self.tab.store.reload()
        self.assertEqual(["Medicine"], [f["name"] for f in self.tab.store.folders])

        # deadlines and to-dos travel too
        import json
        def write_plan(lib, plan):
            with open(lib.planner_path, "w") as fh:
                json.dump(plan, fh)
        fid = self.pc.store.folders[0]["id"]
        write_plan(self.pc, {"deadlines": [{"id": "d1", "title": "Cardiology exam", "date": "2026-11-01"}], "todos": {}})
        write_plan(self.tab, {"deadlines": [{"id": "d2", "title": "OSCE", "date": "2026-10-20"}],
                              "todos": {fid: [{"id": "t1", "text": "Revise ECG"}]}})
        for c, lib in ((self.pc_c, self.pc), (self.tab_c, self.tab), (self.pc_c, self.pc)):
            self.assertTrue(c.sync_once(lib)["ok"])
        for lib in (self.pc, self.tab):
            p = lib.planner()
            self.assertEqual({"Cardiology exam", "OSCE"}, {d["title"] for d in p["deadlines"]})
            self.assertEqual(["Revise ECG"], [t["text"] for t in p["todos"][fid]])

        # where stars and boxes sit, and star icons: per thing, the newest wins
        self.tab.store.reload()
        fid = self.pc.store.folders[0]["id"]
        cid = self.pc.store.folders[0]["columns"][0]["id"]
        for lib, values in ((self.pc, {f"map/stars/{fid}": "100.0,-50.0", f"map/when/star/{fid}": 1000}),
                            (self.tab, {f"map/stars/{fid}": "300.0,20.0", f"map/when/star/{fid}": 2000,
                                        f"map/icons/{fid}": "heart", f"map/when/icon/{fid}": 2000,
                                        f"map/boxes/{cid}": "80.0,-30.0", f"map/when/box/{cid}": 500})):
            for k, v in values.items():
                lib.settings.setValue(k, v)
        for c, lib in ((self.pc_c, self.pc), (self.tab_c, self.tab), (self.pc_c, self.pc)):
            self.assertTrue(c.sync_once(lib)["ok"])
        for lib in (self.pc, self.tab):
            self.assertEqual("300.0,20.0", lib.settings.value(f"map/stars/{fid}"))
            self.assertEqual("heart", lib.settings.value(f"map/icons/{fid}"))
            self.assertEqual("80.0,-30.0", lib.settings.value(f"map/boxes/{cid}"))
        # the icon taken off on the computer later: off on the tablet too
        self.pc.settings.remove(f"map/icons/{fid}")
        self.pc.settings.setValue(f"map/when/icon/{fid}", 3000)
        for c, lib in ((self.pc_c, self.pc), (self.tab_c, self.tab)):
            self.assertTrue(c.sync_once(lib)["ok"])
        self.assertIsNone(self.tab.settings.value(f"map/icons/{fid}"))

        # the tablet's books are really gone (e.g. its storage failed): nothing is deleted without asking
        away = os.path.join(self.tmp, "away")
        shutil.move(self.tab.store.root, away)
        os.makedirs(self.tab.store.root)
        asked = []
        r = self.tab_c.sync_once(self.tab, decide=lambda server, here: asked.append((server, here)) or False)
        self.assertTrue(r["ok"], r)
        self.assertEqual(3, len(asked[0][0]))
        self.assertEqual(3, len(names(self.tab)), "brought back to the tablet")
        self.assertTrue(self.pc_c.sync_once(self.pc)["ok"])
        self.assertEqual(3, len(names(self.pc)), "and still on the computer")

    def test_a_bad_fingerprint_is_refused(self):
        self.assertIsNone(self.login(self.pc_c, create=True))
        r = self.pc_c.reach()
        c, hello = r
        from reed.syncd import proof
        c.send({"op": "auth", "device": self.pc_c.cfg["device"], "mac": proof(self.pc_c.cfg["token"], hello["nonce"])})
        self.assertEqual("ok", c.recv()["op"])
        c.send({"op": "sync", "state": {"folders": [], "books": {"../../evil": {"name": "x.pdf", "size": 1}}}})
        self.assertEqual("error", c.recv()["op"])
        c.sock.close()


def tearDownModule():
    shutil.rmtree(SANDBOX, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

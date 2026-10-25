"""The sync helper end to end over TCP: pairing, a first sync, books both ways, and the mass-deletion guard.
A small Python stand-in for the tablet speaks the same protocol as reed on Android."""
import hashlib
import hmac
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest

SANDBOX = tempfile.mkdtemp(prefix="reed-syncd-test-", dir=os.path.expanduser("~/.cache"))
for var in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR"):
    os.environ[var] = os.path.join(SANDBOX, var.lower())
    os.makedirs(os.environ[var])
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QSettings

from reed.syncd import Conn, Helper, nudge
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


class FakeTablet:
    def __init__(self, lib, port):
        self.lib, self.port, self.device, self.token = lib, port, "tablet-1", None

    def connect(self):
        s = socket.create_connection(("127.0.0.1", self.port), timeout=20)
        c = Conn(s)
        hello = c.recv()
        return c, hello

    def pair(self, code):
        c, hello = self.connect()
        c.send({"op": "pair", "device": self.device, "name": "Test tablet", "code": code})
        r = c.recv()
        c.sock.close()
        if r["op"] == "paired":
            self.token = r["token"]
        return r

    def sync(self, decide=None):
        c, hello = self.connect()
        mac = hmac.new(bytes.fromhex(self.token), hello["nonce"].encode(), hashlib.sha256).hexdigest()
        c.send({"op": "auth", "device": self.device, "mac": mac})
        r = c.recv()
        if r["op"] != "ok":
            return r
        snap, paths = self.lib.snapshot()
        c.send({"op": "sync", "state": snap})
        r = c.recv()
        if r["op"] == "confirm":
            self.confirmed = r
            c.send({"op": "decide", "delete": bool(decide)})
            r = c.recv()
        assert r["op"] == "need", r
        for fp in r["fps"]:
            c.send_file(fp, paths[fp])
        r = c.recv()
        assert r["op"] == "merged", r
        staged = {}
        incoming = os.path.join(self.lib.store.root, ".incoming")
        os.makedirs(incoming, exist_ok=True)
        for fp in r["send"]:
            head = c.recv()
            dst = os.path.join(incoming, fp + ".part")
            c.recv_file_into(head["size"], dst)
            staged[fp] = dst
        self.lib.apply(r["merged"], paths, staged, r["idmap"])
        c.send({"op": "applied", "ok": True})
        bye = c.recv()
        c.sock.close()
        return bye


def names(lib):
    return sorted(os.path.basename(p) for f in lib.store.folders for p in lib.store.files(f))


class HelperTest(unittest.TestCase):
    def setUp(self):
        self.pc, self.tab = make("pc"), make("tablet")
        self.helper = Helper(library=self.pc, ddir=os.path.join(SANDBOX, "sync"))
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(2)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()
        self.tablet = FakeTablet(self.tab, self.port)

    def _serve(self):
        while True:
            try:
                s, a = self.srv.accept()
            except OSError:
                return
            try:
                self.helper.serve(s, a[0])
            except Exception as e:                         # shown in the test output
                print("helper:", repr(e))
            finally:
                s.close()

    def tearDown(self):
        self.srv.close()

    def test_sync_now_from_the_computer_nudges_the_tablet(self):
        with open(os.path.join(SANDBOX, "sync", "pairing.json"), "w") as f:
            json.dump({"code": "135790", "expires": time.time() * 1000 + 60000}, f)
        self.assertEqual("paired", self.tablet.pair("135790")["op"])
        dev = self.helper.devices()[self.tablet.device]
        self.assertEqual("it hasn't synced with this computer yet", nudge(dev, self.helper.me["id"]))
        self.assertEqual("bye", self.tablet.sync()["op"])
        dev = self.helper.devices()[self.tablet.device]
        self.assertEqual("127.0.0.1", dev["addr"], "the helper notes where the tablet syncs from")

        # reed on the tablet, listening: it checks the computer is the paired one, then syncs
        lsn = socket.socket()
        lsn.bind(("127.0.0.1", 0))
        lsn.listen(1)
        port = lsn.getsockname()[1]
        heard = []
        def tablet_side():
            s, _ = lsn.accept()
            c = Conn(s)
            nonce = "n0nce"
            c.send({"op": "hello", "device": self.tablet.device, "nonce": nonce})
            m = c.recv()
            want = hmac.new(bytes.fromhex(self.tablet.token), nonce.encode(), hashlib.sha256).hexdigest()
            ok = m.get("server") == self.helper.me["id"] and hmac.compare_digest(want, m.get("mac", ""))
            heard.append(ok)
            c.send({"op": "ok"} if ok else {"op": "error", "msg": "not paired"})
            s.close()
        t = threading.Thread(target=tablet_side, daemon=True)
        t.start()
        self.assertIsNone(nudge(dev, self.helper.me["id"], port=port))
        t.join(5)
        self.assertEqual([True], heard)
        lsn.close()
        self.assertEqual("reed isn't open on it, or it's on another Wi-Fi", nudge(dev, self.helper.me["id"], port=port))

    def test_pair_then_sync_both_ways_and_guard_mass_deletion(self):
        pf = self.pc.store.add_folder("Internal medicine")
        self.pc.store.place_files(pf["id"], [pdf("L1"), pdf("L2"), pdf("big", kb=3000)])
        tf = self.tab.store.add_folder("Internal medicine")
        self.tab.store.place_files(tf["id"], [pdf("L1"), pdf("tablet-only")])

        # pairing: a wrong code is refused, the right one gives a token
        with open(os.path.join(SANDBOX, "sync", "pairing.json"), "w") as f:
            json.dump({"code": "482913", "expires": time.time() * 1000 + 60000}, f)
        self.assertEqual("error", self.tablet.pair("111111")["op"])
        self.assertEqual("paired", self.tablet.pair("482913")["op"])
        self.assertEqual("error", self.tablet.pair("482913")["op"], "a code works once")

        self.assertEqual("bye", self.tablet.sync()["op"])
        self.assertEqual(["L1.pdf", "L2.pdf", "big.pdf", "tablet-only.pdf"], names(self.pc))
        self.assertEqual(names(self.pc), names(self.tab))
        self.assertEqual(os.path.getsize(pdf("big", kb=3000)),
                         os.path.getsize(os.path.join(self.tab.store.root, "Internal medicine", "big.pdf")))

        # a library that merely lost its list still has its files: they're adopted, nothing looks deleted
        for f in list(self.tab.store.folders):
            for p in list(self.tab.store.files(f)):
                self.tab.store.remove_file(f["id"], p)
        self.assertEqual("bye", self.tablet.sync()["op"])
        self.assertEqual(4, len(names(self.pc)))
        self.assertFalse(hasattr(self.tablet, "confirmed"))
        # the tablet's books are really gone (e.g. its storage failed): nothing is deleted without asking
        away = os.path.join(SANDBOX, "away")
        shutil.move(self.tab.store.root, away)
        os.makedirs(self.tab.store.root)
        self.assertEqual("bye", self.tablet.sync(decide=False)["op"])
        self.assertEqual(4, len(self.tablet.confirmed["delete_computer"]))
        self.assertEqual(4, len(names(self.pc)), "kept on the computer")
        self.assertEqual(4, len(names(self.tab)), "and brought back to the tablet")

        # an ordinary deletion on the tablet goes through (into the computer's trash)
        f = self.tab.store.folders[0]
        victim = [p for p in self.tab.store.files(f) if p.endswith("L2.pdf")][0]
        self.tab.store.delete_file(f["id"], victim)
        self.assertEqual("bye", self.tablet.sync()["op"])
        self.assertNotIn("L2.pdf", names(self.pc))
        self.assertFalse(os.path.exists(os.path.join(self.pc.store.root, "Internal medicine", "L2.pdf")))

        # deadlines and to-dos sync both ways (the stand-in tablet keeps them next to its library, like reed does)
        import json as _j
        def write_plan(lib, plan):
            with open(lib.planner_path, "w") as f:
                _j.dump(plan, f)
        fid = self.pc.store.folders[0]["id"]
        write_plan(self.pc, {"deadlines": [{"id": "d1", "title": "Cardiology exam", "date": "2026-11-01"}], "todos": {}})
        write_plan(self.tab, {"deadlines": [{"id": "d2", "title": "OSCE", "date": "2026-10-20"}],
                              "todos": {fid: [{"id": "t1", "text": "Revise ECG"}]}})
        self.assertEqual("bye", self.tablet.sync()["op"])
        for lib in (self.pc, self.tab):
            p = lib.planner()
            self.assertEqual({"Cardiology exam", "OSCE"}, {d["title"] for d in p["deadlines"]})
            self.assertEqual(["Revise ECG"], [t["text"] for t in p["todos"][fid]])
        # ticked on the tablet, deleted on the computer
        p = self.tab.planner(); p["deadlines"] = [dict(d, done=True, done_at=5) if d["id"] == "d2" else d for d in p["deadlines"]]
        write_plan(self.tab, p)
        p = self.pc.planner(); p["deadlines"] = [d for d in p["deadlines"] if d["id"] != "d1"]
        write_plan(self.pc, p)
        self.assertEqual("bye", self.tablet.sync()["op"])
        for lib in (self.pc, self.tab):
            self.assertEqual([("OSCE", True)], [(d["title"], d["done"]) for d in lib.planner()["deadlines"]])

        # a wrong token is turned away
        self.tablet.token = "00" * 32
        self.assertEqual("error", self.tablet.sync()["op"])


def tearDownModule():
    shutil.rmtree(SANDBOX, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

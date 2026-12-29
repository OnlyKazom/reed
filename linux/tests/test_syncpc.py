"""Whole syncs between two reed libraries on disk (one stands in for the tablet), in a temp sandbox."""
import os
import shutil
import sys
import tempfile
import unittest

# under the home directory (Qt can't use the trash in /tmp), with its own private config, cache and trash
SANDBOX = tempfile.mkdtemp(prefix="reed-sync-test-", dir=os.path.expanduser("~/.cache"))
for var in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"):
    os.environ[var] = os.path.join(SANDBOX, var.lower())        # never the real config, cache or trash
    os.makedirs(os.environ[var])
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QSettings

from reed.syncengine import adopt_ids, merge
from reed.syncpc import Fingerprints, PcLibrary


def make(name):
    d = os.path.join(SANDBOX, name)
    lib = PcLibrary(os.path.join(d, "library.json"), os.path.join(d, "Documents", "reed"),
                    QSettings(os.path.join(d, "reed.conf"), QSettings.IniFormat), Fingerprints(os.path.join(d, "fp.json")))
    return lib


def pdf(text):
    p = os.path.join(SANDBOX, "src", text + ".pdf")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(("%PDF " + text + "\n") * 200)
    return p


def sync(a, b, base, idmap_holder=None):
    """One sync like the helper does it; returns the new base."""
    sa, pa = a.snapshot()
    sb, pb = b.snapshot()
    idmap = {}
    if base is None:
        sb, idmap = adopt_ids(sa, sb)
    m, rep = merge(base, sa, sb)
    staged_a = {fp: pb[fp] + ".copy" for fp in m["books"] if fp not in pa and fp in pb}
    staged_b = {fp: pa[fp] + ".copy" for fp in m["books"] if fp not in pb and fp in pa}
    for fp, dst in staged_a.items():
        shutil.copy(pb[fp], dst)
    for fp, dst in staged_b.items():
        shutil.copy(pa[fp], dst)
    a.apply(m, pa, staged_a)
    b.apply(m, pb, staged_b, idmap)
    return m


def layout(lib):
    return [(f["name"], [(c["title"], [(g["title"], [os.path.basename(p) for p in g["items"]]) for g in c["groups"]])
                         for c in f["columns"]]) for f in lib.store.folders]


class SyncOnDiskTest(unittest.TestCase):
    def test_a_name_the_tablet_cant_store_is_renamed_on_both(self):
        # seen on the tablet: a book named "lec 1: the approach.pdf" on the computer stopped every sync
        pc, tab = make("pc-colon"), make("tablet-colon")
        for lib in (pc, tab):
            lib.store.add_folder("Internal medicine")
        pc.store.place_files(pc.store.folders[0]["id"], [pdf("lec 1: the approach")])
        base = sync(pc, tab, None)
        base = sync(pc, tab, base)                       # and again: nothing left to change
        safe = "lec 1\ua789 the approach.pdf"
        for lib in (pc, tab):
            self.assertEqual([safe], os.listdir(os.path.join(lib.store.root, "Internal medicine")))
            self.assertEqual([safe], [os.path.basename(p) for p in lib.store.files(lib.store.folders[0])])

    def test_full_story(self):
        pc, tab = make("pc"), make("tablet")
        # both have Internal medicine with the same two lectures, but different ids (made separately)
        for lib in (pc, tab):
            f = lib.store.add_folder("Internal medicine")
            lib.store.place_files(f["id"], [pdf("L1"), pdf("L2")])
            lib.store.rename_group(f["id"], 0, 0, "cardio")
        tab.store.add_folder("forensic")
        tab.store.place_files(tab.store.folders[1]["id"], [pdf("ethics")])
        l1_tab = tab.store.folders[0]["columns"][0]["groups"][0]["items"][0]
        tab.settings.setValue(f"docs/{__import__('reed.syncpc', fromlist=['doc_key']).doc_key(l1_tab)}/page", 7)
        tab.settings.setValue(f"docs/{__import__('reed.syncpc', fromlist=['doc_key']).doc_key(l1_tab)}/t", 1000)

        base = sync(pc, tab, None)
        self.assertEqual(layout(pc), layout(tab))
        self.assertEqual(["Internal medicine", "forensic"], [f["name"] for f in pc.store.folders])
        self.assertEqual(pc.store.folders[0]["id"], tab.store.folders[0]["id"], "the tablet took the computer's ids")
        self.assertTrue(os.path.exists(os.path.join(pc.store.root, "forensic", "ethics.pdf")), "a book only the tablet had came over")
        l1_pc = pc.store.folders[0]["columns"][0]["groups"][0]["items"][0]
        from reed.syncpc import doc_key
        self.assertEqual(7, int(pc.settings.value(f"docs/{doc_key(l1_pc)}/page")), "and the reading position too")
        self.assertEqual(sorted(os.listdir(os.path.join(tab.store.root, "Internal medicine"))), ["L1.pdf", "L2.pdf"],
                         "nothing moved around on the tablet")

        # the computer adds a lecture and deletes one; the tablet renames L1 and moves it to a new group
        fid = pc.store.folders[0]["id"]
        pc.store.place_files(fid, [pdf("L3")], 0, 0)
        l2_pc = [p for p in pc.store.files(pc.store.folders[0]) if p.endswith("L2.pdf")][0]
        pc.store.delete_file(fid, l2_pc)
        tfid = tab.store.folders[0]["id"]
        gi = tab.store.add_group(tfid, 0, "rheumatology")
        l1 = [p for p in tab.store.files(tab.store.folders[0]) if p.endswith("L1.pdf")][0]
        new_l1 = os.path.join(os.path.dirname(l1), "L1 rheumatic fever.pdf")
        os.rename(l1, new_l1)
        tab.store.rename_path(l1, new_l1)
        tab.store.place_files(tfid, [new_l1], 0, gi)

        base = sync(pc, tab, base)
        self.assertEqual(layout(pc), layout(tab))
        names = [n for _, cols in layout(tab) for _, groups in cols for _, items in groups for n in items]
        self.assertIn("L3.pdf", names)
        self.assertNotIn("L2.pdf", names)
        self.assertIn("L1 rheumatic fever.pdf", [n for _, cols in layout(pc) for _, groups in cols for _, items in groups for n in items])
        self.assertFalse(os.path.exists(os.path.join(tab.store.root, "Internal medicine", "L2.pdf")), f"deleted on both {tab.store.trash_failures} {pc.store.trash_failures}")
        self.assertEqual(7, int(pc.settings.value(f"docs/{doc_key(os.path.join(pc.store.root, 'Internal medicine', 'L1 rheumatic fever.pdf'))}/page")),
                         "the reading position followed the rename")

        # nothing changed: a sync changes nothing
        before = layout(pc)
        base = sync(pc, tab, base)
        self.assertEqual(before, layout(pc))
        self.assertEqual(before, layout(tab))


def tearDownModule():
    shutil.rmtree(SANDBOX, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

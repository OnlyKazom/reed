"""The merge rules of reed's computer ↔ tablet sync (plain data, no files)."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from reed.syncengine import adopt_ids, mass_deletion, merge, merge_map, merge_planner, remap_map


def lib(changed, folders, state=None, names=None):
    """folders: [(fid, name, [(cid, title, [(gid, title, [fp, ...])])])]"""
    books = {}
    out = []
    for fid, name, cols in folders:
        f = {"id": fid, "name": name, "color": "#fff", "emoji": "", "columns": []}
        for cid, ctitle, groups in cols:
            c = {"id": cid, "title": ctitle, "groups": []}
            for gid, gtitle, items in groups:
                c["groups"].append({"id": gid, "title": gtitle, "items": list(items)})
                for fp in items:
                    books[fp] = {"name": (names or {}).get(fp, fp + ".pdf"), "size": 1}
            f["columns"].append(c)
        out.append(f)
    return {"changed": changed, "folders": out, "books": books, "state": state or {}}


def layout(snap):
    return [(f["name"], [(c["title"], [(g["title"], [snap["books"][fp]["name"] for fp in g["items"]]) for g in c["groups"]])
                         for c in f["columns"]]) for f in snap["folders"]]


IM = lambda groups: [("F1", "Internal medicine", [("C1", "theory", groups)])]


class MergeTest(unittest.TestCase):
    def setUp(self):
        self.base = lib(100, IM([("G1", "cardio", ["l1", "l2"]), ("G2", "GIT", ["git"])]))

    def test_nothing_changed(self):
        m, rep = merge(self.base, copy.deepcopy(self.base), copy.deepcopy(self.base))
        self.assertEqual(layout(self.base), layout(m))
        self.assertEqual(rep, {"delete_a": [], "delete_b": []})

    def test_added_on_either_side(self):
        a = lib(200, IM([("G1", "cardio", ["l1", "l2", "l3"]), ("G2", "GIT", ["git"])]))
        b = lib(150, IM([("G1", "cardio", ["l1", "l2"]), ("G2", "GIT", ["git", "git2"])]))
        m, rep = merge(self.base, a, b)
        self.assertEqual([("theory", [("cardio", ["l1.pdf", "l2.pdf", "l3.pdf"]), ("GIT", ["git.pdf", "git2.pdf"])])], layout(m)[0][1])

    def test_deleted_on_one_side_goes_on_both(self):
        a = lib(200, IM([("G1", "cardio", ["l1"]), ("G2", "GIT", ["git"])]))
        m, rep = merge(self.base, a, copy.deepcopy(self.base))
        self.assertNotIn("l2", m["books"])
        self.assertEqual(rep["delete_b"], ["l2"])

    def test_an_edit_beats_a_delete(self):
        a = lib(200, IM([("G1", "cardio", ["l1"]), ("G2", "GIT", ["git"])]))              # l2 deleted on the computer
        b = lib(300, IM([("G1", "cardio", ["l1"]), ("G2", "GIT", ["git", "l2"])]))        # …but moved on the tablet
        m, rep = merge(self.base, a, b)
        self.assertIn("l2", m["books"])
        self.assertEqual(["git.pdf", "l2.pdf"], layout(m)[0][1][0][1][1][1])

    def test_rename_on_one_side_and_move_on_the_other_both_happen(self):
        a = copy.deepcopy(self.base); a["books"]["l1"]["name"] = "Lecture 1 - rheumatic fever.pdf"; a["changed"] = 200
        b = lib(300, IM([("G1", "cardio", ["l2"]), ("G2", "GIT", ["git", "l1"])]))
        m, _ = merge(self.base, a, b)
        self.assertEqual([("cardio", ["l2.pdf"]), ("GIT", ["git.pdf", "Lecture 1 - rheumatic fever.pdf"])], layout(m)[0][1][0][1])

    def test_same_thing_changed_on_both_sides_the_later_wins(self):
        a = lib(200, IM([("G1", "heart", ["l1", "l2"]), ("G2", "GIT", ["git"])]))
        b = lib(300, IM([("G1", "cardiology", ["l1", "l2"]), ("G2", "GIT", ["git"])]))
        m, _ = merge(self.base, a, b)
        self.assertEqual("cardiology", m["folders"][0]["columns"][0]["groups"][0]["title"])
        b["changed"] = 100
        m, _ = merge(self.base, a, b)
        self.assertEqual("heart", m["folders"][0]["columns"][0]["groups"][0]["title"])

    def test_folder_deleted_while_a_book_was_added_to_it_on_the_other_side(self):
        base = lib(100, IM([("G1", "cardio", ["l1"])]) + [("F2", "surgery", [("C2", "", [("G9", "", ["s1"])])])])
        a = lib(200, IM([("G1", "cardio", ["l1"])]))                                       # surgery deleted here
        b = lib(300, IM([("G1", "cardio", ["l1"])]) + [("F2", "surgery", [("C2", "", [("G9", "", ["s1", "s2"])])])])
        m, rep = merge(base, a, b)
        self.assertEqual(["Internal medicine", "surgery"], [f["name"] for f in m["folders"]])
        self.assertIn("s2", m["books"])
        self.assertNotIn("s1", m["books"], "the books that were there before go with the folder")

    def test_first_sync_never_deletes_and_matches_ids(self):
        a = lib(100, [("A1", "Internal medicine", [("AC", "theory", [("AG", "cardio", ["l1", "l2"])])])])
        b = lib(200, [("B1", "internal medicine", [("BC", "Column 1", [("BG", "cardio", ["l1", "l3"])])]),
                      ("B2", "forensic", [("BC2", "", [("BG2", "ethics", ["e1"])])])])
        b, idmap = adopt_ids(a, b)
        self.assertEqual({"B1": "A1", "BC": "AC", "BG": "AG"}, idmap)
        self.assertEqual("A1", b["folders"][0]["id"])
        self.assertEqual("AG", b["folders"][0]["columns"][0]["groups"][0]["id"])
        m, rep = merge(None, a, b)
        self.assertEqual(rep, {"delete_a": [], "delete_b": []})
        self.assertEqual({"l1", "l2", "l3", "e1"}, set(m["books"]))
        self.assertEqual("Column 1", m["folders"][0]["columns"][0]["title"], "the tablet changed more recently")

    def test_positions_newest_wins_and_unstamped_ones_stay_put(self):
        sa = {"l1": {"pos": {"page": 10, "t": 500}}, "l2": {"pos": {"page": 3, "t": 0}}, "l3": {"done": {"v": True, "t": 900}}}
        sb = {"l1": {"pos": {"page": 20, "t": 600}}, "l2": {"pos": {"page": 7, "t": 0}}, "l3": {"done": {"v": False, "t": 800}}}
        base = lib(100, IM([("G1", "cardio", ["l1", "l2", "l3"])]))
        a = copy.deepcopy(base); a["state"] = sa
        b = copy.deepcopy(base); b["state"] = sb
        m, _ = merge(base, a, b)
        self.assertEqual(20, m["state"]["l1"]["pos"]["page"])
        self.assertNotIn("l2", m["state"])
        self.assertTrue(m["state"]["l3"]["done"]["v"])

    def test_two_books_with_one_name_in_a_folder(self):
        a = lib(200, IM([("G1", "cardio", ["x1"])]), names={"x1": "notes.pdf"})
        b = lib(300, IM([("G1", "cardio", ["x2"])]), names={"x2": "notes.pdf"})
        m, _ = merge(None, a, b)
        self.assertEqual(sorted(["notes.pdf", "notes (2).pdf"]), sorted(v["name"] for v in m["books"].values()))

    def test_names_the_tablet_cant_store_get_look_alikes(self):
        # seen on the tablet: "lec 1: the approach.pdf" stopped every sync (Android refuses ':' in a file name)
        a = lib(300, IM([("G1", "cardio", ["l1", "q"])]), names={"l1": "lec 1: the approach.pdf", "q": "why? *really*.pdf"})
        m, _ = merge(copy.deepcopy(self.base), a, copy.deepcopy(self.base))
        self.assertEqual("lec 1\ua789 the approach.pdf", m["books"]["l1"]["name"])
        self.assertEqual("why\uff1f \uff0areally\uff0a.pdf", m["books"]["q"]["name"])
        # a name that only matches another once swapped still gets its own
        a = lib(300, IM([("G1", "cardio", ["x1", "x2"])]), names={"x1": "a:b.pdf", "x2": "a\ua789b.pdf"})
        m, _ = merge(None, a, lib(200, IM([("G1", "cardio", [])])))
        self.assertEqual(sorted(["a\ua789b.pdf", "a\ua789b (2).pdf"]), sorted(v["name"] for v in m["books"].values()))

    def test_a_name_without_extension_loses_to_one_with(self):
        a = lib(300, IM([("G1", "cardio", ["bl"])]), names={"bl": "Bailey Love"})
        b = lib(200, IM([("G1", "cardio", ["bl"])]), names={"bl": "Bailey Love.pdf"})
        m, _ = merge(None, a, b)
        self.assertEqual("Bailey Love.pdf", m["books"]["bl"]["name"])

    def test_mass_deletion_is_caught(self):
        big = lib(100, IM([("G1", "cardio", [f"b{i}" for i in range(30)])]))
        empty = lib(200, IM([("G1", "cardio", [])]))
        m, rep = merge(big, copy.deepcopy(big), empty)
        self.assertTrue(mass_deletion(rep, big, empty, big))
        one = lib(200, IM([("G1", "cardio", [f"b{i}" for i in range(29)])]))
        m, rep = merge(big, copy.deepcopy(big), one)
        self.assertFalse(mass_deletion(rep, big, one, big))


class MapMergeTest(unittest.TestCase):
    """Where stars and boxes sit on the map, and star icons."""
    def test_newest_wins_per_thing_and_field(self):
        merged = lib(1, [("F1", "IM", [("C1", "", [])]), ("F2", "surgery", [("C2", "", [])])])
        a = {"stars": {"F1": {"at": {"v": [1, 1], "t": 50}, "icon": {"v": "heart", "t": 90}}},
             "boxes": {"C1": {"at": {"v": [5, 5], "t": 10}}}}
        b = {"stars": {"F1": {"at": {"v": [2, 2], "t": 60}, "icon": {"v": "", "t": 80}}, "F2": {"at": {"v": [3, 3], "t": 0}}},
             "boxes": {"C1": {"at": {"v": [6, 6], "t": 20}}, "gone": {"at": {"v": [0, 0], "t": 99}}}}
        m = merge_map(a, b, merged)
        self.assertEqual([2, 2], m["stars"]["F1"]["at"]["v"])           # b moved it later
        self.assertEqual("heart", m["stars"]["F1"]["icon"]["v"])        # a picked the icon later
        self.assertEqual([3, 3], m["stars"]["F2"]["at"]["v"])           # only b had a place for it
        self.assertEqual([6, 6], m["boxes"]["C1"]["at"]["v"])
        self.assertNotIn("gone", m["boxes"])                            # its column isn't in the library any more

    def test_a_tie_keeps_the_servers(self):
        merged = lib(1, [("F1", "IM", [])])
        m = merge_map({"stars": {"F1": {"at": {"v": [1, 1], "t": 0}}}}, {"stars": {"F1": {"at": {"v": [2, 2], "t": 0}}}}, merged)
        self.assertEqual([1, 1], m["stars"]["F1"]["at"]["v"])

    def test_first_sync_places_follow_the_shared_ids(self):
        self.assertEqual({"stars": {"F1": 1}, "boxes": {"C1": 2}},
                         remap_map({"stars": {"tabF": 1}, "boxes": {"tabC": 2}}, {"tabF": "F1", "tabC": "C1"}))


class PlannerMergeTest(unittest.TestCase):
    def plan(self, changed, deadlines=(), todos=None):
        return {"changed": changed, "deadlines": [dict(id=i, title=t, date=d, done=done, done_at=0) for i, t, d, done in deadlines],
                "todos": {fid: [dict(id=i, text=t, done=False, done_at=0) for i, t in lst] for fid, lst in (todos or {}).items()}}

    def test_first_time_everything_is_kept(self):
        a = self.plan(100, [("d1", "Exam", "2026-11-01", False)], {"f1": [("t1", "Revise")]})
        b = self.plan(200, [("d2", "OSCE", "2026-10-20", False)], {"f1": [("t2", "Read")]})
        m = merge_planner(None, a, b)
        self.assertEqual({"d1", "d2"}, {d["id"] for d in m["deadlines"]})
        self.assertEqual({"t1", "t2"}, {t["id"] for t in m["todos"]["f1"]})

    def test_changes_deletions_and_order(self):
        base = self.plan(100, [("d1", "Exam", "2026-11-01", False), ("d2", "OSCE", "2026-10-20", False)],
                         {"f1": [("t1", "Revise"), ("t2", "Read"), ("t3", "Practice")]})
        a = self.plan(300, [("d1", "Cardio exam", "2026-11-02", False)],                       # renamed d1, deleted d2
                      {"f1": [("t3", "Practice"), ("t1", "Revise"), ("t2", "Read")]})           # moved t3 to the top
        b = self.plan(200, [("d1", "Exam", "2026-11-01", True), ("d2", "OSCE", "2026-10-20", False)],   # ticked d1
                      {"f1": [("t1", "Revise"), ("t3", "Practice")]})                           # deleted t2
        m = merge_planner(base, a, b)
        d1 = next(d for d in m["deadlines"] if d["id"] == "d1")
        self.assertEqual(("Cardio exam", "2026-11-02", True), (d1["title"], d1["date"], d1["done"]))
        self.assertNotIn("d2", {d["id"] for d in m["deadlines"]})
        self.assertEqual(["t3", "t1"], [t["id"] for t in m["todos"]["f1"]])

    def test_edit_beats_delete(self):
        base = self.plan(100, [("d1", "Exam", "2026-11-01", False)])
        a = self.plan(300, [])
        b = self.plan(200, [("d1", "Exam", "2026-11-05", False)])
        self.assertEqual(["d1"], [d["id"] for d in merge_planner(base, a, b)["deadlines"]])


if __name__ == "__main__":
    unittest.main()

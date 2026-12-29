"""The computer's side of syncing: a snapshot of the library read from disk, and applying a merged one.

It works on the files themselves — library.json, ~/Documents/reed and reed.conf — so the sync helper
can run while the app is closed. When the app is open, the helper asks it to save first and to
reload afterwards (see reed.syncbridge). Only QtCore is used (QSettings, the trash), no GUI.
"""
import hashlib
import json
import os
import shutil
import time

from PySide6.QtCore import QSettings, QStandardPaths

from reed.store import Store
from reed.syncengine import fingerprint


def doc_key(path: str) -> str:            # same as reed.reader.doc_key (kept here so the helper stays light)
    return hashlib.sha1(os.path.abspath(path).encode()).hexdigest()[:16]


def now_ms() -> int:
    return int(time.time() * 1000)


class Fingerprints:
    """fingerprint() of each file, remembered by path + size + modification time."""

    def __init__(self, path=None):
        base = QStandardPaths.writableLocation(QStandardPaths.GenericCacheLocation)
        self.path = path or os.path.join(base, "reed", "fingerprints.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                self.known = json.load(f)
        except (OSError, ValueError):
            self.known = {}
        self.dirty = False

    def get(self, p: str) -> str:
        st = os.stat(p)
        k = self.known.get(p)
        if k and k[0] == st.st_size and k[1] == st.st_mtime_ns:
            return k[2]
        fp = fingerprint(p)
        self.known[p] = [st.st_size, st.st_mtime_ns, fp]
        self.dirty = True
        return fp

    def save(self):
        if not self.dirty:
            return
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({p: v for p, v in self.known.items() if os.path.exists(p)}, f)
        os.replace(tmp, self.path)
        self.dirty = False


class PcLibrary:
    def __init__(self, store_path=None, root=None, settings=None, fingerprints=None):
        self.store = Store(store_path, root)
        self.settings = settings or QSettings("reed", "reed")
        self.fps = fingerprints or Fingerprints()

    # ------------------------------------------------------------------ snapshot

    def snapshot(self):
        """(snapshot, {fp: local path}). A book that's in the library twice gets fp#2, fp#3…"""
        self.settings.sync()
        self.store.reload()
        self.store.sync()            # books on disk but missing from the list are still there — never "deleted"
        books, paths, folders = {}, {}, []
        for f in self.store.folders:
            cols = []
            for c in f["columns"]:
                groups = []
                for g in c["groups"]:
                    items = []
                    for p in g["items"]:
                        if not os.path.isfile(p):
                            continue
                        fp = base_fp = self.fps.get(p)
                        n = 2
                        while fp in books:
                            fp = f"{base_fp}#{n}"
                            n += 1
                        books[fp] = {"name": os.path.basename(p), "size": os.path.getsize(p)}
                        paths[fp] = p
                        items.append(fp)
                    groups.append({"id": g["id"], "title": g.get("title", ""), "items": items})
                cols.append({"id": c["id"], "title": c.get("title", ""), "groups": groups})
            folders.append({"id": f["id"], "name": f["name"], "color": f.get("color", ""),
                            "emoji": f.get("emoji", ""), "columns": cols})
        self.fps.save()
        state = {}
        for fp, p in paths.items():
            st = self._state(p)
            if st:
                state[fp] = st
        changed = int(os.path.getmtime(self.store.path) * 1000) if os.path.exists(self.store.path) else 0
        return {"changed": changed, "folders": folders, "books": books, "state": state, "planner": self.planner(),
                "map": self.map_places(folders)}, paths

    # ------------------------------------------------------------------ the star map's places (reed.starmap)

    def _when(self, key):
        try:
            return int(self.settings.value(f"map/when/{key}", 0) or 0)
        except (TypeError, ValueError):
            return 0

    def map_places(self, folders):
        """Where this computer has each star and box, and each star's icon, with when that last changed."""
        s = self.settings
        stars, boxes = {}, {}
        for f in folders:
            rec = {}
            at = _xy(s.value(f"map/stars/{f['id']}"))
            if at:
                rec["at"] = {"v": at, "t": self._when(f"star/{f['id']}")}
            icon, t = str(s.value(f"map/icons/{f['id']}", "") or ""), self._when(f"icon/{f['id']}")
            if icon or t:
                rec["icon"] = {"v": icon, "t": t}
            if rec:
                stars[f["id"]] = rec
            for c in f["columns"]:
                off = _xy(s.value(f"map/boxes/{c['id']}"))
                if off:
                    boxes[c["id"]] = {"at": {"v": off, "t": self._when(f"box/{c['id']}")}}
        return {"stars": stars, "boxes": boxes}

    def _write_map(self, m):
        """Places and icons the other device changed more recently (or this computer never had)."""
        s = self.settings

        def take(kind, key, value_key, rec):
            if not rec or rec.get("t", 0) < self._when(f"{kind}/{key}"):
                return
            v = rec.get("v")
            if kind == "icon":
                if v == str(s.value(value_key, "") or ""):
                    return
                if v:
                    s.setValue(value_key, v)
                else:
                    s.remove(value_key)
            else:
                here = _xy(s.value(value_key))
                if not v or len(v) != 2 or (here and abs(here[0] - v[0]) < 0.06 and abs(here[1] - v[1]) < 0.06):
                    return
                s.setValue(value_key, f"{v[0]:.1f},{v[1]:.1f}")
            s.setValue(f"map/when/{kind}/{key}", int(rec.get("t", 0)))

        for fid, rec in m.get("stars", {}).items():
            take("star", fid, f"map/stars/{fid}", rec.get("at"))
            take("icon", fid, f"map/icons/{fid}", rec.get("icon"))
        for cid, rec in m.get("boxes", {}).items():
            take("box", cid, f"map/boxes/{cid}", rec.get("at"))

    # ------------------------------------------------------------------ the planner (deadlines, to-dos)

    @property
    def planner_path(self):
        return os.path.join(os.path.dirname(self.store.path), "planner.json")

    def planner(self):
        p = {"deadlines": [], "todos": {}}
        try:
            with open(self.planner_path, encoding="utf-8") as f:
                p.update(json.load(f))
            p["changed"] = int(os.path.getmtime(self.planner_path) * 1000)
        except (OSError, ValueError):
            p["changed"] = 0
        return p

    def write_planner(self, p):
        data = {"deadlines": p.get("deadlines", []), "todos": p.get("todos", {})}
        os.makedirs(os.path.dirname(self.planner_path), exist_ok=True)
        tmp = self.planner_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.planner_path)

    def _state(self, path):
        key = f"docs/{doc_key(path)}"
        s = self.settings
        out = {}
        if s.contains(f"{key}/page"):
            out["pos"] = {"page": int(s.value(f"{key}/page", 0)), "frac": float(s.value(f"{key}/frac", 0.0)),
                          "zoom": float(s.value(f"{key}/zoom", 1.0)), "fit": s.value(f"{key}/fit", "") or "",
                          "pages": int(s.value(f"{key}/pages", 0)), "t": int(s.value(f"{key}/t", 0))}
        if s.contains(f"{key}/done"):
            out["done"] = {"v": s.value(f"{key}/done", False, type=bool), "t": int(s.value(f"{key}/done_t", 0))}
        return out

    # ------------------------------------------------------------------ apply

    def apply(self, merged, paths, staged, idmap=None):
        """Make the library look like *merged*. paths: {fp: path} from snapshot(); staged: {fp: file}
        received from the other side; idmap: {local id: shared id} from the first sync.
        Returns {"moved": {old: new}, "trashed": [paths], "where": {fp: path}}."""
        root = self.store.root
        idmap = idmap or {}
        old = {idmap.get(f["id"], f["id"]): f for f in self.store.folders}
        new_folders = []
        for mf in merged["folders"]:
            f = old.get(mf["id"]) or {"id": mf["id"], "dir": ""}
            f.update(id=mf["id"], name=mf["name"], color=mf["color"], emoji=mf["emoji"])
            new_folders.append(f)
        self.store.data["folders"] = new_folders
        for f in new_folders:
            if not f.get("dir"):
                f["dir"] = self.store._dir_name(f["name"], f)

        moved, where = {}, {}                                 # where: fp → its path now
        for mf, f in zip(merged["folders"], new_folders):
            fdir = os.path.join(root, f["dir"])
            cols = []
            for mc in mf["columns"]:
                groups = []
                for mg in mc["groups"]:
                    items = []
                    for fp in mg["items"]:
                        target = os.path.join(fdir, merged["books"][fp]["name"])
                        cur = paths.get(fp)
                        if not (cur and os.path.exists(cur)) and os.path.isfile(target) \
                                and self.fps.get(target) == fp.split("#")[0]:
                            cur = target                     # the very same file is already there (not in the library)
                        if cur and os.path.exists(cur):
                            if os.path.normpath(cur) != os.path.normpath(target):
                                target = _free(target)
                                os.makedirs(fdir, exist_ok=True)
                                shutil.move(cur, target)
                                moved[cur] = target
                            else:
                                target = cur
                        elif fp in staged and os.path.exists(staged[fp]):
                            os.makedirs(fdir, exist_ok=True)
                            target = _free(target)
                            os.makedirs(fdir, exist_ok=True)
                            shutil.move(staged[fp], target)
                        else:
                            continue                 # not here and not received: left for the next sync
                        where[fp] = target
                        items.append(target)
                    groups.append({"id": mg["id"], "title": mg["title"], "items": items})
                cols.append({"id": mc["id"], "title": mc["title"], "groups": groups or [{"id": mc["id"] + "g", "title": "", "items": []}]})
            f["columns"] = cols or [{"id": f["id"] + "c", "title": "", "groups": [{"id": f["id"] + "g", "title": "", "items": []}]}]

        trashed = []
        for fp, p in paths.items():
            if fp not in merged["books"] and os.path.exists(p):
                self.store._trash(p)
                trashed.append(p)
        for f in old.values():                               # folders that are gone: their (now empty) directories too
            if f["id"] not in {x["id"] for x in new_folders}:
                d = os.path.join(root, f.get("dir") or "")
                if f.get("dir") and os.path.isdir(d) and not any(e.is_file() for e in os.scandir(d)):
                    self.store._trash(d)
        self.store.save()

        self._carry(moved, trashed)
        self._write_state(merged, where)
        if "planner" in merged:
            self.write_planner(merged["planner"])
        if "map" in merged:
            self._write_map(merged["map"])
        self.settings.sync()
        return {"moved": moved, "trashed": trashed, "where": where}

    def _carry(self, moved, trashed):
        """Reading positions and recents follow moved files; trashed files lose theirs."""
        s = self.settings
        recent = list(s.value("recent", []) or [])
        for old, new in moved.items():
            s.beginGroup(f"docs/{doc_key(old)}")
            state = {k: s.value(k) for k in s.childKeys()}
            s.endGroup()
            for k, v in state.items():
                s.setValue(f"docs/{doc_key(new)}/{k}", v)
            s.remove(f"docs/{doc_key(old)}")
            recent = [new if p == old else p for p in recent]
        for p in trashed:
            s.remove(f"docs/{doc_key(p)}")
            recent = [x for x in recent if x != p]
        s.setValue("recent", recent)

    def _write_state(self, merged, where):
        """Reading positions and check marks that are newer than this computer's."""
        s = self.settings
        for fp, st in merged.get("state", {}).items():
            p = where.get(fp)
            if p is None:
                continue
            key = f"docs/{doc_key(p)}"
            local = self._state(p)
            pos = st.get("pos")
            if pos and pos.get("t", 0) > local.get("pos", {}).get("t", 0):
                # where you are in the book; zoom stays this device's own (screens differ)
                for k in ("page", "frac", "pages", "t"):
                    s.setValue(f"{key}/{k}", pos.get(k, 0))
            done = st.get("done")
            if done and done.get("t", 0) > local.get("done", {}).get("t", 0):
                s.setValue(f"{key}/done", bool(done.get("v")))
                s.setValue(f"{key}/done_t", done.get("t", 0))


def _xy(v):
    """ "x,y" as [x, y] (None if it isn't one)."""
    try:
        x, y = (float(n) for n in str(v or "").split(","))
        return [x, y]
    except ValueError:
        return None


def _free(path):
    """path, or 'name (2).ext' etc. if something is already there."""
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(f"{stem} ({n}){ext}"):
        n += 1
    return f"{stem} ({n}){ext}"

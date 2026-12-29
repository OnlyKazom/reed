"""Merging two reed libraries (the computer's and the tablet's) — plain Python, no Qt.

A *snapshot* is one device's library as plain data:

    {"changed": ms,                  # when this device's library layout last changed
     "folders": [{"id", "name", "color", "emoji",
                  "columns": [{"id", "title", "groups": [{"id", "title", "items": [fp, ...]}]}]}],
     "books":   {fp: {"name": "file.pdf", "size": n}},
     "state":   {fp: {"pos": {"page", "frac", "zoom", "fit", "pages", "t"}, "done": {"v", "t"}}},
     "map":     {"stars": {folder id: {"at": {"v": [x, y], "t"}, "icon": {"v": name or "", "t"}}},
                 "boxes": {column id: {"at": {"v": [dx, dy], "t"}}}}}       # the star map's places (optional)

Books are known by a fingerprint of their contents (fp), so renaming a book never makes it a new one.
Folders, columns and groups by their ids (shared by both devices after the first sync).

merge(base, a, b) is a three-way merge against *base*, the result of the last sync:
- something changed on one side only → that change is taken;
- changed on both sides → the side that changed its library more recently wins;
- deleted on one side and unchanged on the other → deleted on both;
- deleted on one side but changed on the other → kept (an edit beats a delete);
- the first sync (no base) only adds — it never deletes.
Reading positions and check marks carry their own time stamps: the newest wins. So do the star map's places
(each star's place and icon, each box's place): merge_map.
"""
import hashlib
import os

FP_CHUNK = 1 << 20            # fingerprint = size + first and last MiB (whole file when small)

# what a file name can't have on the tablet (Android's shared storage refuses it), each swapped for a look-alike
_LOOKALIKES = str.maketrans({":": "\ua789", "?": "\uff1f", "*": "\uff0a", '"': "\uff02", "<": "\uff1c", ">": "\uff1e",
                             "|": "\uff5c", "\\": "\uff3c"})


def safe_name(name: str) -> str:
    """A book's file name both devices can use: "lec 1: the approach.pdf" becomes "lec 1꞉ the approach.pdf" (a colon
    look-alike), and so on for ? * " < > | \\; control characters go. (The tablet can't create such files at all.)"""
    return "".join(ch for ch in name.translate(_LOOKALIKES) if ord(ch) >= 32 and ord(ch) != 127)


def fingerprint(path: str) -> str:
    size = os.path.getsize(path)
    h = hashlib.sha1(str(size).encode())
    with open(path, "rb") as f:
        if size <= 2 * FP_CHUNK:
            h.update(f.read())
        else:
            h.update(f.read(FP_CHUNK))
            f.seek(size - FP_CHUNK)
            h.update(f.read(FP_CHUNK))
    return h.hexdigest()


# ---------------------------------------------------------------------- flattening

def _records(snap):
    """Entities as {id: {field: value}} — folders, columns, groups and books, each with its place."""
    ents = {}
    for fi, f in enumerate(snap.get("folders", [])):
        ents[("F", f["id"])] = {"meta": (f.get("name", ""), f.get("color", ""), f.get("emoji", "")), "order": fi}
        for ci, c in enumerate(f.get("columns", [])):
            ents[("C", c["id"])] = {"title": c.get("title", ""), "place": (f["id"], ci)}
            for gi, g in enumerate(c.get("groups", [])):
                ents[("G", g["id"])] = {"title": g.get("title", ""), "place": (c["id"], gi)}
                for k, fp in enumerate(g.get("items", [])):
                    if fp in snap.get("books", {}):
                        ents[("B", fp)] = {"name": snap["books"][fp]["name"], "place": (g["id"], k)}
    return ents


def _core(rec):
    """What counts as really changing something: its name/title or which parent it's in — not its
    position number, which shifts whenever a neighbour moves."""
    if rec is None:
        return None
    return {k: (v[0] if k == "place" else v) for k, v in rec.items() if k != "order"}


def _parent(kind, rec):
    if kind in ("C", "G", "B"):
        return {"C": "F", "G": "C", "B": "G"}[kind], rec["place"][0]
    return None


# ---------------------------------------------------------------------- the merge

def _pick(base, a, b, a_newer, prefer=None):
    """Three-way choice for one field (None = absent)."""
    if a == b:
        return a
    if base is None:
        if a is None:
            return b
        if b is None:
            return a
    else:
        if a == base:
            return b
        if b == base:
            return a
    if prefer is not None:
        p = prefer(a, b)
        if p is not None:
            return p
    return a if a_newer else b


def _has_extension(name):
    from reed.formats import is_supported      # light: a list of extensions
    return is_supported(name)


def _prefer_name(a, b):
    """Two different names for one book: keep the one that still has a proper file extension."""
    if a and b and _has_extension(a) != _has_extension(b):
        return a if _has_extension(a) else b
    return None


def merge(base, a, b):
    """Merge snapshots a (this computer) and b (the tablet) against base (None on the first sync).
    Returns (merged, report); report lists the books the merge removes from each side."""
    base = base or {}
    first = not base
    a_newer = a.get("changed", 0) >= b.get("changed", 0)
    R0, RA, RB = _records(base), _records(a), _records(b)
    keys = set(R0) | set(RA) | set(RB)

    def survives(key):
        r0, ra, rb = R0.get(key), RA.get(key), RB.get(key)
        if first or r0 is None:
            return ra is not None or rb is not None
        if ra is not None and rb is not None:
            return True
        if ra is None and rb is None:
            return False
        return _core(rb if ra is None else ra) != _core(r0)   # deleted on one side: kept if the other really changed it

    def merged_record(key):
        r0, ra, rb = R0.get(key), RA.get(key), RB.get(key)
        # a side that doesn't have it (deleted there, yet it survives) counts as unchanged
        ra = ra if ra is not None else (r0 if r0 is not None else rb)
        rb = rb if rb is not None else (r0 if r0 is not None else ra)
        return {field: _pick(r0.get(field) if r0 else None, ra.get(field), rb.get(field), a_newer,
                             _prefer_name if field == "name" else None) for field in ra}

    recs = {key: merged_record(key) for key in keys if survives(key)}
    # whatever survives keeps its parents alive (e.g. a book added to a folder that was deleted elsewhere)
    grew = True
    while grew:
        grew = False
        for key, rec in list(recs.items()):
            par = _parent(key[0], rec)
            if par and par not in recs and par in keys:
                recs[par] = merged_record(par)
                grew = True

    merged = _rebuild(recs, a, b, base)
    merged["state"] = _merge_state(a.get("state", {}), b.get("state", {}), merged["books"])
    merged["changed"] = max(a.get("changed", 0), b.get("changed", 0))
    report = {
        "delete_a": sorted(fp for fp in a.get("books", {}) if fp not in merged["books"]),
        "delete_b": sorted(fp for fp in b.get("books", {}) if fp not in merged["books"]),
    }
    return merged, report


def _rebuild(recs, a, b, base):
    """Turn merged records back into the folders → columns → groups → books tree. Nothing is dropped:
    anything whose parent is missing goes into the first folder / column / group."""
    def size_of(fp):
        for snap in (a, b, base):
            if fp in snap.get("books", {}):
                return snap["books"][fp].get("size", 0)
        return 0

    children = {"F": [], "C": {}, "G": {}, "B": {}}
    for (kind, ident), r in recs.items():
        if kind == "F":
            children["F"].append((r["order"], ident, r))
        else:
            children[kind].setdefault(r["place"][0], []).append((r["place"][1], ident, r))
    order = lambda x: (x[0], x[1])
    folders = sorted(children["F"], key=order)
    if not folders and any(children[k] for k in "CGB"):
        folders = [(0, "recovered", {"meta": ("Recovered", "#a3a8b8", ""), "order": 0})]
    fids = {f[1] for f in folders}
    # orphans: columns of a missing folder → first folder, and so on down
    for parent, lst in list(children["C"].items()):
        if parent not in fids:
            children["C"].setdefault(folders[0][1], []).extend(lst)
            del children["C"][parent]
    cids = {c[1] for lst in children["C"].values() for c in lst}
    first_col = None
    for _, fid, _ in folders:
        cl = sorted(children["C"].get(fid, []), key=order)
        if cl:
            first_col = cl[0][1]
            break
    if first_col is None and (children["G"] or children["B"]):
        first_col = "recovered-column"
        children["C"].setdefault(folders[0][1], []).append((0, first_col, {"title": "", "place": (folders[0][1], 0)}))
        cids.add(first_col)
    for parent, lst in list(children["G"].items()):
        if parent not in cids:
            children["G"].setdefault(first_col, []).extend(lst)
            del children["G"][parent]
    gids = {g[1] for lst in children["G"].values() for g in lst}
    first_group = None
    for _, fid, _ in folders:
        for _, cid, _ in sorted(children["C"].get(fid, []), key=order):
            gl = sorted(children["G"].get(cid, []), key=order)
            if gl:
                first_group = gl[0][1]
                break
        if first_group:
            break
    if first_group is None and children["B"]:
        first_group = "recovered-group"
        children["G"].setdefault(first_col, []).append((0, first_group, {"title": "", "place": (first_col, 0)}))
    for parent, lst in list(children["B"].items()):
        if parent not in gids and parent != first_group:
            children["B"].setdefault(first_group, []).extend(lst)
            del children["B"][parent]

    out, all_books = [], {}
    for _, fid, fr in folders:
        name, color, emoji = fr["meta"]
        folder = {"id": fid, "name": name, "color": color, "emoji": emoji, "columns": []}
        taken = set()                                  # file names in one folder must be unique
        for _, cid, cr in sorted(children["C"].get(fid, []), key=order):
            col = {"id": cid, "title": cr["title"], "groups": []}
            for _, gid, gr in sorted(children["G"].get(cid, []), key=order):
                grp = {"id": gid, "title": gr["title"], "items": []}
                for _, fp, br in sorted(children["B"].get(gid, []), key=order):
                    name = _unique(safe_name(br["name"]), taken)
                    taken.add(name.lower())
                    all_books[fp] = {"name": name, "size": size_of(fp)}
                    grp["items"].append(fp)
                col["groups"].append(grp)
            folder["columns"].append(col)
        out.append(folder)
    return {"folders": out, "books": all_books}


def _unique(name, taken):
    if name.lower() not in taken:
        return name
    stem, ext = os.path.splitext(name)
    n = 2
    while f"{stem} ({n}){ext}".lower() in taken:
        n += 1
    return f"{stem} ({n}){ext}"


def _merge_state(sa, sb, books):
    """Reading positions and check marks: the newest wins. Old ones without a time stamp (t = 0)
    never overwrite anything — each device keeps its own until one of them moves on."""
    out = {}
    for fp in books:
        ea, eb = sa.get(fp, {}), sb.get(fp, {})
        rec = {}
        for field in ("pos", "done"):
            va, vb = ea.get(field), eb.get(field)
            ta = (va or {}).get("t", 0)
            tb = (vb or {}).get("t", 0)
            if ta == 0 and tb == 0:
                continue                                     # nothing to share yet
            rec[field] = va if ta >= tb else vb
        if rec:
            out[fp] = rec
    return out


# ---------------------------------------------------------------------- the star map's places

def merge_map(a, b, merged):
    """Where each star and box sits on the map, and each star's icon: per thing and field the newest wins
    (a tie keeps a's: the server's, so the first device to share its places sets them). Only things still in
    the merged library are kept."""
    fids = {f["id"] for f in merged["folders"]}
    cids = {c["id"] for f in merged["folders"] for c in f["columns"]}
    out = {"stars": {}, "boxes": {}}
    for kind, ids, fields in (("stars", fids, ("at", "icon")), ("boxes", cids, ("at",))):
        ka, kb = (a or {}).get(kind, {}), (b or {}).get(kind, {})
        for key in ids:
            rec = {}
            for field in fields:
                va, vb = ka.get(key, {}).get(field), kb.get(key, {}).get(field)
                if va is None or vb is None:
                    v = va if vb is None else vb
                else:
                    v = va if va.get("t", 0) >= vb.get("t", 0) else vb
                if v is not None:
                    rec[field] = v
            if rec:
                out[kind][key] = rec
    return out


def map_differs(mine, merged):
    """Would taking *merged*'s places and icons change any of *mine* (a device's own)?"""
    for kind in ("stars", "boxes"):
        for key, rec in (merged or {}).get(kind, {}).items():
            for field, v in rec.items():
                here = (mine or {}).get(kind, {}).get(key, {}).get(field)
                if here is None:
                    if field != "icon" or v.get("v"):
                        return True
                elif v.get("t", 0) >= here.get("t", 0) and not _same(v.get("v"), here.get("v")):
                    return True
    return False


def _same(a, b):
    """Two icon names, or two places (the same to a tenth: the computer keeps them to one decimal)."""
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(abs(x - y) < 0.06 for x, y in zip(a, b))
    return a == b


def remap_map(m, idmap):
    """First sync: the device's places follow its folders and columns to the shared ids."""
    if not m or not idmap:
        return m
    return {kind: {idmap.get(k, k): v for k, v in m.get(kind, {}).items()} for kind in ("stars", "boxes")}


# ---------------------------------------------------------------------- first sync

def adopt_ids(a, b):
    """First sync: the tablet's folders, columns and groups take the computer's ids where they match
    (folders by name, columns and groups by title, else by position).
    Returns (b with ids replaced, {tablet id: computer id}) — the tablet renames its ids the same way."""
    import copy
    b = copy.deepcopy(b)
    idmap = {}
    a_folders = {f["name"].strip().lower(): f for f in a.get("folders", [])}
    for f in b.get("folders", []):
        af = a_folders.get(f["name"].strip().lower())
        if af is None:
            continue
        idmap[f["id"]] = af["id"]
        f["id"] = af["id"]
        _match_children(af["columns"], f["columns"], "groups", idmap)
    return b, {k: v for k, v in idmap.items() if k != v}


def _match_children(a_list, b_list, child_key, idmap):
    """Same title first; whatever is left pairs up by position."""
    used, pairs = set(), {}
    for i, bc in enumerate(b_list):
        title = bc.get("title", "").strip().lower()
        if title:
            m = next((x for x in a_list if x.get("title", "").strip().lower() == title and x["id"] not in used), None)
            if m is not None:
                used.add(m["id"]); pairs[i] = m
    for i, bc in enumerate(b_list):
        if i not in pairs and i < len(a_list) and a_list[i]["id"] not in used:
            used.add(a_list[i]["id"]); pairs[i] = a_list[i]
    for i, m in pairs.items():
        idmap[b_list[i]["id"]] = m["id"]
        b_list[i]["id"] = m["id"]
        if child_key:
            _match_children(m.get(child_key, []), b_list[i].get(child_key, []), None, idmap)


# ---------------------------------------------------------------------- the planner (deadlines, to-dos)

def _planner_records(p):
    recs = {}
    for d in (p or {}).get("deadlines", []):
        recs[("D", d["id"])] = {"title": d.get("title", ""), "date": d.get("date", ""),
                                "done": (bool(d.get("done")), d.get("done_at", 0) or 0)}
    for fid, lst in (p or {}).get("todos", {}).items():
        for k, t in enumerate(lst):
            recs[("T", t["id"])] = {"text": t.get("text", ""), "done": (bool(t.get("done")), t.get("done_at", 0) or 0),
                                    "place": (fid, k)}
    return recs


def merge_planner(base, a, b):
    """Deadlines and to-dos, merged like the library: one-sided changes are taken, both-sided ones go to the
    side whose planner changed more recently, deletions carry over unless the other side edited the item,
    and the first time (no base) nothing is deleted. To-dos keep their order within each folder."""
    first = not base
    a_newer = (a or {}).get("changed", 0) >= (b or {}).get("changed", 0)
    R0, RA, RB = _planner_records(base), _planner_records(a), _planner_records(b)
    out_d, out_t = [], {}
    for key in sorted(set(R0) | set(RA) | set(RB), key=lambda k: (k[0], k[1])):
        r0, ra, rb = R0.get(key), RA.get(key), RB.get(key)
        if first or r0 is None:
            alive = ra is not None or rb is not None
        elif ra is not None and rb is not None:
            alive = True
        elif ra is None and rb is None:
            alive = False
        else:
            alive = _core(rb if ra is None else ra) != _core(r0)
        if not alive:
            continue
        ra = ra if ra is not None else (r0 if r0 is not None else rb)
        rb = rb if rb is not None else (r0 if r0 is not None else ra)
        rec = {f: _pick(r0.get(f) if r0 else None, ra.get(f), rb.get(f), a_newer) for f in ra}
        done, done_at = rec["done"]
        if key[0] == "D":
            out_d.append({"id": key[1], "title": rec["title"], "date": rec["date"], "done": done, "done_at": done_at})
        else:
            fid, k = rec["place"]
            out_t.setdefault(fid, []).append((k, key[1], {"id": key[1], "text": rec["text"], "done": done, "done_at": done_at}))
    return {"changed": max((a or {}).get("changed", 0), (b or {}).get("changed", 0)), "deadlines": out_d,
            "todos": {fid: [t for _, _, t in sorted(lst, key=lambda x: (x[0], x[1]))] for fid, lst in out_t.items()}}


def remap_planner(p, idmap):
    """First sync: the tablet's to-do lists follow its folders to the computer's ids."""
    if not p or not idmap:
        return p
    return dict(p, todos={idmap.get(fid, fid): lst for fid, lst in p.get("todos", {}).items()})


def mass_deletion(report, a, b, base):
    """Something looks wrong (a library that failed to load looks like everything was deleted):
    a side would lose a lot of its books at once."""
    for side, snap in (("delete_a", a), ("delete_b", b)):
        n, total = len(report[side]), len(snap.get("books", {}))
        if n and (n > 5 and n > total * 0.2 or n == total):
            return True
    return False

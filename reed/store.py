"""reed's library: folders → columns → groups → ordered files (PDFs, e-books, comics, images…).

Each reed folder owns a real directory, ~/Documents/reed/<folder>/, and the files
in it. Adding a file to a folder copies it there (the original is left alone);
deleting a file, group, column or folder moves its files to the trash. Columns
and groups are reed-only organization and never move files around on disk.

The structure lives in one JSON file (~/.local/share/reed/library.json), saved
atomically after every change, with the previous version kept as a .bak.

Safety rule: reed only ever deletes files inside the library root.
"""
import filecmp
import json
import os
import shutil
import uuid

from PySide6.QtCore import QFile, QObject, QStandardPaths, Signal

from reed.formats import is_supported

FOLDER_COLORS = ["#8ab4ff", "#7ad7c4", "#9ee493", "#f6d365", "#ffb37a", "#ff8fa3",
                 "#d29bff", "#a3a8b8", "#5fb3ff", "#ff7a7a", "#c7a27a", "#6be0ff"]


def _id() -> str:
    return uuid.uuid4().hex[:10]


def new_group(title: str = "") -> dict:
    return {"id": _id(), "title": title, "items": []}


def new_column(title: str = "") -> dict:
    return {"id": _id(), "title": title, "groups": [new_group()]}


def default_root() -> str:
    docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or os.path.expanduser("~/Documents")
    return os.path.join(docs, "reed")


class Store(QObject):
    changed = Signal()
    # [(old_path, new_path or None, copied)] — lets the UI carry reading positions / recents along
    pathsChanged = Signal(list)

    def __init__(self, path: str = None, root: str = None, parent=None):
        super().__init__(parent)
        if path is None:
            base = QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)
            path = os.path.join(base, "reed", "library.json")
        self.path = path
        self.root = os.path.abspath(root or default_root())
        self.data = {"version": 2, "folders": []}
        self.trash_failures = []
        self._load()

    # ------------------------------------------------------------------ persistence

    def _load(self):
        for candidate in (self.path, self.path + ".bak"):
            try:
                with open(candidate, encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and isinstance(data.get("folders"), list):
                    self.data = data
                    return
            except (OSError, ValueError):
                continue

    def reload(self):
        """Read the library again (the sync helper changed it on disk)."""
        self._load()
        self.changed.emit()

    def _tidy(self):
        # drop leftover empty untitled groups (a column keeps at least one group)
        for folder in self.folders:
            for col in folder["columns"]:
                kept = [g for g in col["groups"] if g["items"] or g["title"]]
                col["groups"] = kept or [col["groups"][0] if col["groups"] else new_group()]

    def save(self):
        self._tidy()
        self.data["version"] = 2
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)
        if os.path.exists(self.path):
            os.replace(self.path, self.path + ".bak")
        os.replace(tmp, self.path)
        self.changed.emit()

    # ------------------------------------------------------------------ disk helpers

    def folder_dir(self, folder: dict) -> str:
        return os.path.join(self.root, folder["dir"])

    def inside_root(self, path: str) -> bool:
        root = os.path.realpath(self.root)
        return os.path.realpath(path).startswith(root + os.sep)

    def _trash(self, path: str):
        """Move a file/directory inside the library to the trash. Never touches anything outside it.
        Failures are collected in trash_failures; the file stays put and sync() picks it up again."""
        if not path or not os.path.exists(path) or not self.inside_root(path):
            return
        result = QFile.moveToTrash(path)          # PySide6 returns (ok, path_in_trash)
        ok = result[0] if isinstance(result, tuple) else result
        if not ok:
            self.trash_failures.append(path)

    def _dir_name(self, name: str, folder: dict = None) -> str:
        """A directory name for a folder that no other folder (or stray directory) uses."""
        base = name.replace(os.sep, "-").strip().strip(".") or "Folder"
        taken = {f.get("dir") for f in self.folders if f is not folder}
        candidate, n = base, 2
        while candidate in taken or (os.path.exists(os.path.join(self.root, candidate))
                                     and (folder is None or folder.get("dir") != candidate)):
            candidate = f"{base} ({n})"
            n += 1
        return candidate

    def _import(self, folder: dict, src: str, changes: list) -> str:
        """Make sure src lives in the folder's directory; returns the path to use."""
        fdir = self.folder_dir(folder)
        if os.path.normpath(os.path.dirname(os.path.abspath(src))) == os.path.normpath(fdir):
            return src
        if not os.path.exists(src):
            return src           # missing link: keep it so the folder shows it as missing
        os.makedirs(fdir, exist_ok=True)
        name = os.path.basename(src)
        dst = os.path.join(fdir, name)
        stem, ext = os.path.splitext(name)
        n = 2
        while os.path.exists(dst):
            if os.path.getsize(dst) == os.path.getsize(src) and filecmp.cmp(src, dst, shallow=False):
                return dst       # the same file is already in this folder
            dst = os.path.join(fdir, f"{stem} ({n}){ext}")
            n += 1
        shutil.copy2(src, dst)
        changes.append((src, dst, True))
        return dst

    # ------------------------------------------------------------------ syncing with the disk

    def sync(self):
        """Migrate old link-only folders, and pick up files/folders added to the library root by hand."""
        changes, dirty = [], False
        os.makedirs(self.root, exist_ok=True)
        for folder in self.folders:
            if not folder.get("dir"):
                folder["dir"] = self._dir_name(folder["name"], folder)
                dirty = True
            fdir = self.folder_dir(folder)
            if not os.path.isdir(fdir) and any(os.path.exists(p) for p in self.files(folder)):
                os.makedirs(fdir, exist_ok=True)
            for col in folder["columns"]:
                for group in col["groups"]:
                    for i, p in enumerate(group["items"]):
                        new = self._import(folder, p, changes)
                        if new != p:
                            group["items"][i] = new
                            dirty = True
            # files dropped into the folder's directory from outside reed
            if os.path.isdir(fdir):
                known = {os.path.normpath(p) for p in self.files(folder)}
                extra = sorted(e.path for e in os.scandir(fdir)
                               if e.is_file() and not e.name.startswith(".") and is_supported(e.name)
                               and os.path.normpath(e.path) not in known)
                if extra:
                    self._ensure_group(folder, 0)
                    folder["columns"][0]["groups"][-1]["items"].extend(extra)
                    dirty = True
        # directories created in the library root from outside reed become folders
        owned = {f["dir"] for f in self.folders}
        for e in sorted(os.scandir(self.root), key=lambda e: e.name.lower()):
            if e.is_dir() and not e.name.startswith(".") and e.name not in owned:
                pdfs = sorted(x.path for x in os.scandir(e.path)
                              if x.is_file() and not x.name.startswith(".") and is_supported(x.name))
                folder = {"id": _id(), "name": e.name, "dir": e.name, "emoji": "",
                          "color": FOLDER_COLORS[len(self.folders) % len(FOLDER_COLORS)],
                          "columns": [new_column()]}
                folder["columns"][0]["groups"][0]["items"] = pdfs
                self.folders.append(folder)
                dirty = True
        if dirty:
            self.save()
        if changes:
            self.pathsChanged.emit(changes)

    # ------------------------------------------------------------------ folders

    @property
    def folders(self):
        return self.data["folders"]

    def folder(self, fid: str):
        return next((f for f in self.folders if f["id"] == fid), None)

    def add_folder(self, name: str, color: str = FOLDER_COLORS[0], emoji: str = "") -> dict:
        folder = {"id": _id(), "name": name, "color": color, "emoji": emoji, "columns": [new_column()]}
        folder["dir"] = self._dir_name(name, folder)
        os.makedirs(self.folder_dir(folder), exist_ok=True)
        self.folders.append(folder)
        self.save()
        return folder

    def update_folder(self, fid: str, **fields):
        folder = self.folder(fid)
        folder.update({k: v for k, v in fields.items() if k in ("name", "color", "emoji")})
        changes = []
        new_dir = self._dir_name(folder["name"], folder)
        if new_dir != folder.get("dir"):
            old_path, new_path = self.folder_dir(folder), os.path.join(self.root, new_dir)
            if os.path.isdir(old_path):
                os.rename(old_path, new_path)
            folder["dir"] = new_dir
            for col in folder["columns"]:
                for group in col["groups"]:
                    for i, p in enumerate(group["items"]):
                        if os.path.dirname(p) == old_path:
                            group["items"][i] = os.path.join(new_path, os.path.basename(p))
                            changes.append((p, group["items"][i], False))
        self.save()
        if changes:
            self.pathsChanged.emit(changes)

    def delete_folder(self, fid: str):
        """Delete the folder and move its directory (with all its files) to the trash."""
        folder = self.folder(fid)
        if folder is None:
            return
        self._trash(self.folder_dir(folder))
        self.data["folders"] = [f for f in self.folders if f["id"] != fid]
        self.save()
        self.pathsChanged.emit([(p, None, False) for p in self.files(folder)])

    def move_folder(self, fid: str, index: int):
        folder = self.folder(fid)
        old = self.folders.index(folder)
        self.folders.pop(old)
        if index > old:
            index -= 1
        self.folders.insert(max(0, min(index, len(self.folders))), folder)
        self.save()

    @staticmethod
    def files(folder: dict):
        return [p for c in folder["columns"] for g in c["groups"] for p in g["items"]]

    # ------------------------------------------------------------------ files

    @staticmethod
    def _locate(folder, path):
        for ci, col in enumerate(folder["columns"]):
            for gi, group in enumerate(col["groups"]):
                if path in group["items"]:
                    return ci, gi, group["items"].index(path)
        return None

    @staticmethod
    def _ensure_group(folder, ci):
        if not folder["columns"]:
            folder["columns"].append(new_column())
        ci = max(0, min(ci, len(folder["columns"]) - 1))
        col = folder["columns"][ci]
        if not col["groups"]:
            col["groups"].append(new_group())
        return ci

    def place_files(self, fid: str, paths, ci: int = None, gi: int = None, index: int = None):
        """Put files at a position (default: end of the first column's last group).
        Files from elsewhere are copied into the folder's directory first; a file
        already in this folder is just moved, so each file appears once per folder."""
        folder = self.folder(fid)
        if folder is None:
            return
        changes = []
        paths = [self._import(folder, p, changes) for p in paths]
        if ci is None:
            ci = 0
        ci = self._ensure_group(folder, ci)
        groups = folder["columns"][ci]["groups"]
        gi = len(groups) - 1 if gi is None else max(0, min(gi, len(groups) - 1))
        target = groups[gi]["items"]
        index = len(target) if index is None else index
        for path in paths:
            where = self._locate(folder, path)
            if where is not None:
                oci, ogi, oi = where
                folder["columns"][oci]["groups"][ogi]["items"].pop(oi)
                if (oci, ogi) == (ci, gi) and oi < index:
                    index -= 1
            index = max(0, min(index, len(target)))
            target.insert(index, path)
            index += 1
        self.save()
        if changes:
            self.pathsChanged.emit(changes)

    def remove_file(self, fid: str, path: str):
        """Forget a file without touching the disk (used for files that no longer exist)."""
        folder = self.folder(fid)
        where = self._locate(folder, path)
        if where is not None:
            ci, gi, i = where
            folder["columns"][ci]["groups"][gi]["items"].pop(i)
            self.save()

    def delete_file(self, fid: str, path: str):
        """Remove the file from the folder and move it to the trash."""
        self._trash(path)
        self.remove_file(fid, path)
        self.pathsChanged.emit([(path, None, False)])

    def rename_path(self, old: str, new: str):
        """A file was renamed on disk: update every folder that has it."""
        changed = False
        for folder in self.folders:
            for col in folder["columns"]:
                for group in col["groups"]:
                    items = group["items"]
                    for i, p in enumerate(items):
                        if p == old:
                            items[i] = new
                            changed = True
        if changed:
            self.save()

    # ------------------------------------------------------------------ groups

    def add_group(self, fid: str, ci: int, title: str) -> int:
        folder = self.folder(fid)
        ci = self._ensure_group(folder, ci)
        groups = folder["columns"][ci]["groups"]
        groups.append(new_group(title))
        self.save()
        return len(groups) - 1

    def rename_group(self, fid: str, ci: int, gi: int, title: str):
        self.folder(fid)["columns"][ci]["groups"][gi]["title"] = title
        self.save()

    def delete_group(self, fid: str, ci: int, gi: int, keep_files: bool = False):
        """Delete a group and trash its files — or, with keep_files, just dissolve it:
        its files join the group above (or below, if it was first)."""
        groups = self.folder(fid)["columns"][ci]["groups"]
        items = groups.pop(gi)["items"]
        if keep_files:
            if items:
                if groups:
                    if gi > 0:
                        groups[gi - 1]["items"].extend(items)
                    else:
                        groups[0]["items"][:0] = items
                else:
                    groups.append(new_group())
                    groups[0]["items"] = items
        else:
            for p in items:
                self._trash(p)
        self.save()
        if not keep_files and items:
            self.pathsChanged.emit([(p, None, False) for p in items])

    def move_group(self, fid: str, ci: int, gi: int, to_ci: int, index: int):
        cols = self.folder(fid)["columns"]
        group = cols[ci]["groups"].pop(gi)
        if ci == to_ci and index > gi:
            index -= 1
        dest = cols[to_ci]["groups"]
        dest.insert(max(0, min(index, len(dest))), group)
        self.save()

    # ------------------------------------------------------------------ columns

    def add_column(self, fid: str, title: str = "") -> int:
        cols = self.folder(fid)["columns"]
        cols.append(new_column(title))
        self.save()
        return len(cols) - 1

    def rename_column(self, fid: str, ci: int, title: str):
        self.folder(fid)["columns"][ci]["title"] = title
        self.save()

    def delete_column(self, fid: str, ci: int, keep_files: bool = False):
        """Delete a column and trash its files — or, with keep_files, move its groups
        to the end of the neighbouring column."""
        cols = self.folder(fid)["columns"]
        groups = cols.pop(ci)["groups"]
        items = [p for g in groups for p in g["items"]]
        if keep_files:
            if not cols:
                cols.append(new_column())
                if items:
                    cols[0]["groups"] = groups
            elif items:
                cols[ci - 1 if ci > 0 else 0]["groups"].extend(g for g in groups if g["items"] or g["title"])
        else:
            for p in items:
                self._trash(p)
            if not cols:
                cols.append(new_column())
        self.save()
        if not keep_files and items:
            self.pathsChanged.emit([(p, None, False) for p in items])

    def move_column(self, fid: str, ci: int, index: int):
        cols = self.folder(fid)["columns"]
        col = cols.pop(ci)
        if index > ci:
            index -= 1
        cols.insert(max(0, min(index, len(cols))), col)
        self.save()

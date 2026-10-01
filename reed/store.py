"""reed's own library: folders → columns → groups → ordered PDF links.

Folders only *reference* PDFs by path; organizing never touches files on disk.
Everything lives in one JSON file (~/.local/share/reed/library.json), saved
atomically after every change, with the previous version kept as a .bak.
"""
import json
import os
import uuid

from PySide6.QtCore import QObject, QStandardPaths, Signal

FOLDER_COLORS = ["#8ab4ff", "#7ad7c4", "#9ee493", "#f6d365", "#ffb37a", "#ff8fa3",
                 "#d29bff", "#a3a8b8", "#5fb3ff", "#ff7a7a", "#c7a27a", "#6be0ff"]


def _id() -> str:
    return uuid.uuid4().hex[:10]


def new_group(title: str = "") -> dict:
    return {"id": _id(), "title": title, "items": []}


def new_column(title: str = "") -> dict:
    return {"id": _id(), "title": title, "groups": [new_group()]}


class Store(QObject):
    changed = Signal()

    def __init__(self, path: str = None, parent=None):
        super().__init__(parent)
        if path is None:
            base = QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)
            path = os.path.join(base, "reed", "library.json")
        self.path = path
        self.data = {"version": 1, "folders": []}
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

    def _tidy(self):
        # drop leftover empty untitled groups (a column keeps at least one group)
        for folder in self.folders:
            for col in folder["columns"]:
                kept = [g for g in col["groups"] if g["items"] or g["title"]]
                col["groups"] = kept or [col["groups"][0] if col["groups"] else new_group()]

    def save(self):
        self._tidy()
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)
        if os.path.exists(self.path):
            os.replace(self.path, self.path + ".bak")
        os.replace(tmp, self.path)
        self.changed.emit()

    # ------------------------------------------------------------------ folders

    @property
    def folders(self):
        return self.data["folders"]

    def folder(self, fid: str):
        return next((f for f in self.folders if f["id"] == fid), None)

    def add_folder(self, name: str, color: str = FOLDER_COLORS[0], emoji: str = "") -> dict:
        folder = {"id": _id(), "name": name, "color": color, "emoji": emoji, "columns": [new_column()]}
        self.folders.append(folder)
        self.save()
        return folder

    def update_folder(self, fid: str, **fields):
        folder = self.folder(fid)
        folder.update({k: v for k, v in fields.items() if k in ("name", "color", "emoji")})
        self.save()

    def delete_folder(self, fid: str):
        self.data["folders"] = [f for f in self.folders if f["id"] != fid]
        self.save()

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
        A file already in this folder is moved there, so each file appears once per folder."""
        folder = self.folder(fid)
        if folder is None:
            return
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

    def remove_file(self, fid: str, path: str):
        folder = self.folder(fid)
        where = self._locate(folder, path)
        if where is not None:
            ci, gi, i = where
            folder["columns"][ci]["groups"][gi]["items"].pop(i)
            self.save()

    def rename_path(self, old: str, new: str):
        """A file was renamed/moved on disk: update every folder that links to it."""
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

    def forget_everywhere(self, path: str):
        for folder in self.folders:
            where = self._locate(folder, path)
            if where is not None:
                ci, gi, i = where
                folder["columns"][ci]["groups"][gi]["items"].pop(i)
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

    def delete_group(self, fid: str, ci: int, gi: int):
        """Remove a group; its files join the group above (or below, if it was first)."""
        groups = self.folder(fid)["columns"][ci]["groups"]
        items = groups.pop(gi)["items"]
        if items:
            if groups:
                target = groups[gi - 1] if gi > 0 else groups[0]
                if gi > 0:
                    target["items"].extend(items)
                else:
                    target["items"][:0] = items
            else:
                groups.append(new_group())
                groups[0]["items"] = items
        self.save()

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

    def delete_column(self, fid: str, ci: int):
        """Remove a column; its groups move to the end of the neighbouring column."""
        cols = self.folder(fid)["columns"]
        groups = cols.pop(ci)["groups"]
        has_files = any(g["items"] for g in groups)
        if not cols:
            cols.append(new_column())
            if has_files:
                cols[0]["groups"] = groups
        elif has_files:
            cols[ci - 1 if ci > 0 else 0]["groups"].extend(g for g in groups if g["items"] or g["title"])
        self.save()

    def move_column(self, fid: str, ci: int, index: int):
        cols = self.folder(fid)["columns"]
        col = cols.pop(ci)
        if index > ci:
            index -= 1
        cols.insert(max(0, min(index, len(cols))), col)
        self.save()

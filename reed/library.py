"""The library: browse folders of PDFs as a grid of cards and organize them."""
import hashlib
import os
import re
import shutil
from dataclasses import dataclass

import pymupdf
from PySide6.QtCore import (QAbstractListModel, QFileSystemWatcher, QMimeData, QModelIndex, QPoint, QRect,
                            QRectF, QSize, QStandardPaths, Qt, QTimer, QUrl, Signal)
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QFontMetrics, QImage, QKeySequence, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListView, QMenu, QMessageBox, QPushButton, QSlider, QStyle, QStyledItemDelegate,
                               QToolButton, QVBoxLayout, QWidget, QWidgetAction)

from reed import icons, theme

CARD_W, THUMB_H, TEXT_H = 164, 214, 46
SEARCH_LIMIT = 400


def natural_key(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def is_pdf(path: str) -> bool:
    return path.lower().endswith(".pdf")


def unique_path(folder: str, name: str) -> str:
    base, ext = os.path.splitext(name)
    candidate, n = os.path.join(folder, name), 2
    while os.path.exists(candidate):
        candidate = os.path.join(folder, f"{base} ({n}){ext}")
        n += 1
    return candidate


@dataclass
class Entry:
    path: str
    is_dir: bool
    name: str
    subtitle: str = ""


def scan(folder: str, query: str = ""):
    """Folders first, then PDFs; with a query, search recursively by name."""
    dirs, pdfs = [], []
    if query:
        q = query.lower()
        for root, dnames, fnames in os.walk(folder):
            dnames[:] = [d for d in dnames if not d.startswith(".")]
            rel = os.path.relpath(root, folder)
            sub = "" if rel == "." else rel
            for d in dnames:
                if q in d.lower():
                    dirs.append(Entry(os.path.join(root, d), True, d, sub))
            for f in fnames:
                if is_pdf(f) and q in f.lower():
                    pdfs.append(Entry(os.path.join(root, f), False, f[:-4], sub))
            if len(dirs) + len(pdfs) > SEARCH_LIMIT:
                break
    else:
        try:
            items = list(os.scandir(folder))
        except OSError:
            items = []
        for it in items:
            if it.name.startswith("."):
                continue
            try:
                if it.is_dir():
                    dirs.append(Entry(it.path, True, it.name, _folder_summary(it.path)))
                elif is_pdf(it.name):
                    pdfs.append(Entry(it.path, False, it.name[:-4]))
            except OSError:
                pass
    dirs.sort(key=lambda e: natural_key(e.name))
    pdfs.sort(key=lambda e: natural_key(e.name))
    return dirs + pdfs


def _folder_summary(path: str) -> str:
    try:
        n_pdf = n_dir = 0
        for it in os.scandir(path):
            if it.name.startswith("."):
                continue
            if it.is_dir():
                n_dir += 1
            elif is_pdf(it.name):
                n_pdf += 1
    except OSError:
        return ""
    parts = []
    if n_dir:
        parts.append(f"{n_dir} folder{'s' * (n_dir != 1)}")
    parts.append(f"{n_pdf} PDF{'s' * (n_pdf != 1)}")
    return " · ".join(parts)


class Thumbnails:
    """First-page thumbnails cached on disk, keyed by path + mtime + size."""

    def __init__(self):
        base = QStandardPaths.writableLocation(QStandardPaths.GenericCacheLocation)
        self.dir = os.path.join(base, "reed", "thumbs")
        os.makedirs(self.dir, exist_ok=True)
        self.memory = {}

    def _file(self, path: str):
        try:
            st = os.stat(path)
        except OSError:
            return None
        key = f"{path}|{st.st_mtime_ns}|{st.st_size}".encode()
        return os.path.join(self.dir, hashlib.sha1(key).hexdigest() + ".png")

    def cached(self, path: str):
        if path in self.memory:
            return self.memory[path]
        f = self._file(path)
        if f and os.path.exists(f):
            pm = QPixmap(f)
            if not pm.isNull():
                self.memory[path] = pm
                return pm
        return None

    def generate(self, path: str):
        f = self._file(path)
        pm = QPixmap()
        try:
            with pymupdf.open(path) as doc:
                if doc.needs_pass or doc.page_count == 0:
                    raise ValueError
                page = doc[0]
                scale = (CARD_W * 2) / page.rect.width
                pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
                pm = QPixmap.fromImage(img)
                if f:
                    pm.save(f, "PNG")
        except Exception:
            pm = QPixmap()       # unreadable / encrypted: remembered as null so we don't retry
        self.memory[path] = pm
        return pm


class LibraryModel(QAbstractListModel):
    EntryRole = Qt.UserRole + 1
    ThumbRole = Qt.UserRole + 2
    ProgressRole = Qt.UserRole + 3

    def __init__(self, thumbs: Thumbnails, progress, parent=None):
        super().__init__(parent)
        self.entries = []
        self.thumbs = thumbs
        self.progress = progress        # callable(path) -> float | None
        self._queue = []
        self._timer = QTimer(self, interval=0)
        self._timer.timeout.connect(self._generate_one)

    def set_entries(self, entries):
        self.beginResetModel()
        self.entries = entries
        self.endResetModel()
        self._queue = [e.path for e in entries if not e.is_dir and self.thumbs.cached(e.path) is None]
        if self._queue:
            self._timer.start()

    def _generate_one(self):
        if not self._queue:
            self._timer.stop()
            return
        path = self._queue.pop(0)
        self.thumbs.generate(path)
        for row, e in enumerate(self.entries):
            if e.path == path:
                idx = self.index(row)
                self.dataChanged.emit(idx, idx, [self.ThumbRole])
                break

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.entries)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        e = self.entries[index.row()]
        if role == Qt.DisplayRole:
            return e.name
        if role == Qt.ToolTipRole:
            return e.path
        if role == self.EntryRole:
            return e
        if role == self.ThumbRole:
            return None if e.is_dir else self.thumbs.memory.get(e.path)
        if role == self.ProgressRole:
            return None if e.is_dir else self.progress(e.path)
        return None

    def flags(self, index):
        f = super().flags(index)
        if index.isValid():
            f |= Qt.ItemIsDragEnabled
            if self.entries[index.row()].is_dir:
                f |= Qt.ItemIsDropEnabled
        return f

    def mimeTypes(self):
        return ["text/uri-list"]

    def mimeData(self, indexes):
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(self.entries[i.row()].path) for i in indexes])
        return md

    def supportedDragActions(self):
        return Qt.MoveAction | Qt.CopyAction


class CardDelegate(QStyledItemDelegate):
    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def sizeHint(self, option, index):
        return QSize(CARD_W + 16, THUMB_H + TEXT_H + 22)

    def paint(self, p: QPainter, option, index):
        e: Entry = index.data(LibraryModel.EntryRole)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        cell = QRectF(option.rect)
        hovered = bool(option.state & QStyle.State_MouseOver)
        selected = bool(option.state & QStyle.State_Selected)
        drop_target = self.view.drop_row == index.row()

        if selected or hovered or drop_target:
            bg = QColor(theme.ACCENT)
            bg.setAlphaF(0.30 if drop_target else 0.16 if selected else 0.0)
            if not selected and not drop_target:
                bg = QColor(255, 255, 255, 16)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(cell.adjusted(2, 2, -2, -2), 14, 14)

        thumb = QRectF(cell.left() + 8, cell.top() + 8, CARD_W, THUMB_H)
        if e.is_dir:
            self._paint_folder(p, thumb, hovered)
        else:
            self._paint_pdf(p, thumb, index)

        # title (two lines, elided) and subtitle
        text_rect = QRectF(cell.left() + 10, thumb.bottom() + 8, CARD_W - 4, TEXT_H)
        fm = QFontMetrics(option.font)
        lines = self._wrap(e.name, fm, int(text_rect.width()), 2 if not e.subtitle else 1)
        p.setPen(theme.TEXT)
        y = text_rect.top()
        for line in lines:
            p.drawText(QRectF(text_rect.left(), y, text_rect.width(), fm.height()), Qt.AlignHCenter, line)
            y += fm.height()
        if e.subtitle:
            p.setPen(theme.TEXT_DIM)
            sub = fm.elidedText(e.subtitle, Qt.ElideMiddle, int(text_rect.width()))
            p.drawText(QRectF(text_rect.left(), y, text_rect.width(), fm.height()), Qt.AlignHCenter, sub)
        p.restore()

    @staticmethod
    def _wrap(text, fm, width, max_lines):
        words, lines, cur = text.split(" "), [], ""
        for i, w in enumerate(words):
            trial = f"{cur} {w}".strip()
            if fm.horizontalAdvance(trial) <= width or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
                if len(lines) == max_lines - 1:
                    cur = " ".join(words[i:])
                    break
        lines.append(cur)
        lines = lines[:max_lines]
        lines[-1] = fm.elidedText(lines[-1], Qt.ElideRight, width)
        return lines

    def _paint_folder(self, p: QPainter, r: QRectF, hovered: bool):
        w, h = r.width() * 0.78, r.width() * 0.62
        x, y = r.center().x() - w / 2, r.center().y() - h / 2 + (-3 if hovered else 0)
        tab = QPainterPath()
        tab.addRoundedRect(QRectF(x, y - 12, w * 0.42, 30), 8, 8)
        back = QColor(theme.ACCENT).darker(165)
        p.setPen(Qt.NoPen)
        p.setBrush(back)
        p.drawPath(tab)
        p.drawRoundedRect(QRectF(x, y, w, h), 12, 12)
        # a sheet of paper peeking out
        p.setBrush(QColor(240, 242, 248, 230))
        p.drawRoundedRect(QRectF(x + 12, y + 8, w - 24, h * 0.6), 6, 6)
        front = QRectF(x, y + h * 0.22, w, h * 0.78)
        grad = QLinearGradient(front.topLeft(), front.bottomLeft())
        grad.setColorAt(0, QColor(theme.ACCENT).lighter(105))
        grad.setColorAt(1, QColor(theme.ACCENT).darker(125))
        p.setBrush(grad)
        p.drawRoundedRect(front, 12, 12)
        p.setPen(QPen(QColor(255, 255, 255, 70), 1))
        p.drawLine(front.topLeft() + QPoint(12, 1), front.topRight() + QPoint(-12, 1))

    def _paint_pdf(self, p: QPainter, r: QRectF, index):
        pm: QPixmap = index.data(LibraryModel.ThumbRole)
        if pm is not None and not pm.isNull():
            size = pm.size().scaled(r.size().toSize(), Qt.KeepAspectRatio)
            target = QRectF(r.center().x() - size.width() / 2, r.bottom() - size.height(),
                            size.width(), size.height())
        else:
            target = QRectF(r.center().x() - r.width() * 0.39, r.top() + 10, r.width() * 0.78, r.height() - 10)
        for k, a in ((6, 22), (3, 34), (1, 60)):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, a))
            p.drawRoundedRect(target.adjusted(-k, -k + 3, k, k + 3), 6 + k, 6 + k)
        clip = QPainterPath()
        clip.addRoundedRect(target, 6, 6)
        p.save()
        p.setClipPath(clip)
        if pm is not None and not pm.isNull():
            p.drawPixmap(target, pm, QRectF(pm.rect()))
        else:
            p.fillRect(target, QColor(58, 62, 78))
            p.setPen(theme.TEXT_DIM)
            p.drawText(target, Qt.AlignCenter, "PDF")
        progress = index.data(LibraryModel.ProgressRole)
        if progress:
            bar = QRectF(target.left(), target.bottom() - 4, target.width(), 4)
            p.fillRect(bar, QColor(0, 0, 0, 120))
            bar.setWidth(target.width() * min(progress, 1.0))
            p.fillRect(bar, theme.ACCENT)
        p.restore()


class LibraryGrid(QListView):
    """Card grid; drop files on a folder card to move them, or on empty space to add them here."""
    filesDropped = Signal(list, str, bool)    # paths, target folder (or "" = current), move?

    def __init__(self, parent=None):
        super().__init__(parent)
        self.drop_row = -1
        self.setViewMode(QListView.IconMode)
        self.setMovement(QListView.Static)
        self.setResizeMode(QListView.Adjust)
        self.setWrapping(True)
        self.setUniformItemSizes(True)
        self.setSpacing(6)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setMouseTracking(True)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(30)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.viewport().setAutoFillBackground(False)

    def _drop_info(self, event):
        md = event.mimeData()
        if not md.hasUrls():
            return None
        paths = [u.toLocalFile() for u in md.urls() if u.isLocalFile()]
        internal = event.source() is self
        if not internal:
            paths = [p for p in paths if is_pdf(p)]
        if not paths:
            return None
        idx = self.indexAt(event.position().toPoint())
        if idx.isValid():
            e = idx.data(LibraryModel.EntryRole)
            if e.is_dir and e.path not in paths:
                return paths, e.path, idx.row(), internal
        if internal:
            return None
        return paths, "", -1, False

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        info = self._drop_info(event)
        row = info[2] if info else -1
        if row != self.drop_row:
            self.drop_row = row
            self.viewport().update()
        if info is None:
            event.ignore()
            return
        event.setDropAction(Qt.MoveAction if info[3] else Qt.CopyAction)
        event.accept()

    def dragLeaveEvent(self, event):
        self.drop_row = -1
        self.viewport().update()

    def dropEvent(self, event):
        info = self._drop_info(event)
        self.drop_row = -1
        self.viewport().update()
        if info is None:
            event.ignore()
            return
        paths, target, _, internal = info
        event.setDropAction(Qt.MoveAction if internal else Qt.CopyAction)
        event.accept()
        self.filesDropped.emit(paths, target, internal)


class Crumb(QPushButton):
    """Breadcrumb button that also accepts dropped files (moves them into that folder)."""
    dropped = Signal(list, str)

    def __init__(self, text, path, current=False):
        super().__init__(text)
        self.path = path
        self.setObjectName("crumb")
        self.setProperty("current", current)
        self.setCursor(Qt.PointingHandCursor)
        self.setAcceptDrops(not current)

    def _set_target(self, on):
        self.setProperty("dropTarget", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.setDropAction(Qt.MoveAction)
            event.accept()
            self._set_target(True)

    def dragLeaveEvent(self, event):
        self._set_target(False)

    def dropEvent(self, event):
        self._set_target(False)
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        event.setDropAction(Qt.MoveAction)
        event.accept()
        self.dropped.emit(paths, self.path)


def tool_button(name, tip, slot=None, checkable=False):
    b = QToolButton()
    b.setIcon(icons.icon(name))
    b.setIconSize(QSize(20, 20))
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    if slot:
        b.clicked.connect(slot)
    return b


class LibraryView(QWidget):
    openRequested = Signal(str)
    opacityChanged = Signal(float)
    helpRequested = Signal()

    def __init__(self, settings, progress, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.root = settings.value("library_root", "") or self._default_root()
        last = settings.value("last_folder", "") or self.root
        inside = os.path.normpath(last).startswith(os.path.normpath(self.root))
        self.current = last if inside and os.path.isdir(last) else self.root

        self.thumbs = Thumbnails()
        self.model = LibraryModel(self.thumbs, progress, self)
        self.grid = LibraryGrid()
        self.grid.setModel(self.model)
        self.grid.setItemDelegate(CardDelegate(self.grid))
        self.grid.activated.connect(self._activate)
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._context_menu)
        self.grid.filesDropped.connect(self._on_drop)

        self.watcher = QFileSystemWatcher(self)
        self.watcher.directoryChanged.connect(lambda _: self._refresh_timer.start())
        self._refresh_timer = QTimer(self, singleShot=True, interval=250)
        self._refresh_timer.timeout.connect(self.refresh)

        # header: breadcrumb on the left, actions on the right
        self.crumbs = QHBoxLayout()
        self.crumbs.setSpacing(0)
        self.search = QLineEdit(placeholderText="Search this folder…", clearButtonEnabled=True)
        self.search.setFixedWidth(240)
        self.search.addAction(icons.icon("search", theme.TEXT_DIM.name()), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(lambda _: self._search_timer.start())
        self._search_timer = QTimer(self, singleShot=True, interval=180)
        self._search_timer.timeout.connect(self.refresh)

        self.recent_btn = tool_button("clock", "Recently read")
        self.recent_btn.setPopupMode(QToolButton.InstantPopup)
        self.recent_menu = QMenu(self)
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        self.recent_btn.setMenu(self.recent_menu)
        settings_btn = tool_button("sliders", "Settings")
        settings_btn.setPopupMode(QToolButton.InstantPopup)
        settings_btn.setMenu(self._settings_menu())

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)
        header.addLayout(self.crumbs)
        header.addStretch(1)
        header.addWidget(self.search)
        header.addSpacing(6)
        header.addWidget(tool_button("folder-plus", "New folder  (Ctrl+Shift+N)", self.new_folder))
        header.addWidget(tool_button("import", "Add PDFs  (Ctrl+O)", self.import_files))
        header.addWidget(self.recent_btn)
        header.addWidget(settings_btn)
        header.addWidget(tool_button("help", "Keyboard shortcuts  (F1)", self.helpRequested.emit))

        self.empty = QLabel(objectName="emptyHint", alignment=Qt.AlignCenter)
        self.empty.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 20, 8)
        layout.setSpacing(14)
        layout.addLayout(header)
        layout.addWidget(self.grid, 1)
        layout.addWidget(self.empty, 1)

        self._make_shortcuts()
        self.navigate(self.current)

    @staticmethod
    def _default_root():
        docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        return docs if os.path.isdir(docs) else os.path.expanduser("~")

    def _make_shortcuts(self):
        def add(keys, slot):
            a = QAction(self)
            a.setShortcuts([QKeySequence(k) for k in keys])
            a.setShortcutContext(Qt.WidgetWithChildrenShortcut)
            a.triggered.connect(slot)
            self.addAction(a)

        add(["Backspace", "Alt+Up"], self.go_up)
        add(["Alt+Home"], lambda: self.navigate(self.root))
        add(["Ctrl+F", "/"], self._focus_search)
        add(["F2"], self.rename_selected)
        add(["Delete"], self.trash_selected)
        add(["Ctrl+Shift+N"], self.new_folder)
        add(["Ctrl+O"], self.import_files)
        add(["F5"], self.refresh)
        self.search.installEventFilter(self)

    def eventFilter(self, obj, event):
        if obj is self.search and event.type() == event.Type.KeyPress:
            if event.key() == Qt.Key_Escape:
                self.search.clear()
                self.grid.setFocus()
                return True
            if event.key() in (Qt.Key_Down, Qt.Key_Return, Qt.Key_Enter):
                self.grid.setFocus()
                if not self.grid.currentIndex().isValid() and self.model.rowCount():
                    self.grid.setCurrentIndex(self.model.index(0))
                return True
            if event.key() == Qt.Key_Backspace and not self.search.text():
                self.go_up()
                return True
        return super().eventFilter(obj, event)

    def _focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    # ------------------------------------------------------------------ navigation

    def navigate(self, folder: str, select: str = None):
        folder = os.path.normpath(folder)
        if not os.path.isdir(folder):
            folder = self.root
        if self.watcher.directories():
            self.watcher.removePaths(self.watcher.directories())
        self.watcher.addPath(folder)
        self.current = folder
        self.settings.setValue("last_folder", folder)
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._build_crumbs()
        self.refresh(select)
        self.grid.setFocus()

    def go_up(self) -> bool:
        if os.path.normpath(self.current) == os.path.normpath(self.root):
            return False
        prev = self.current
        self.navigate(os.path.dirname(self.current), select=prev)
        return True

    def refresh(self, select: str = None):
        if select is None:
            idx = self.grid.currentIndex()
            select = idx.data(LibraryModel.EntryRole).path if idx.isValid() else None
        query = self.search.text().strip()
        self.model.set_entries(scan(self.current, query))
        self.search.setPlaceholderText(f"Search {os.path.basename(self.current) or 'library'}…")
        empty = self.model.rowCount() == 0
        self.grid.setVisible(not empty)
        self.empty.setVisible(empty)
        if query:
            self.empty.setText(f"Nothing matches “{query}”.")
        else:
            self.empty.setText("This folder is empty.\n\nDrop PDFs here, or press Ctrl+O to add some.")
        if select:
            for row, e in enumerate(self.model.entries):
                if e.path == select:
                    idx = self.model.index(row)
                    self.grid.setCurrentIndex(idx)
                    self.grid.scrollTo(idx)
                    break

    def _build_crumbs(self):
        while self.crumbs.count():
            w = self.crumbs.takeAt(0).widget()
            if w:
                w.deleteLater()
        rel = os.path.relpath(self.current, self.root)
        parts = [] if rel == "." else rel.split(os.sep)
        home = tool_button("home", "Library root  (Alt+Home)", lambda: self.navigate(self.root))
        self.crumbs.addWidget(home)
        path = self.root
        names = [os.path.basename(self.root) or self.root] + parts
        for n, name in enumerate(names):
            if n:
                path = os.path.join(path, name)
                sep = QLabel("›", objectName="dim")
                self.crumbs.addWidget(sep)
            crumb = Crumb(name, path, current=(n == len(names) - 1))
            crumb.clicked.connect(lambda _=False, p=path: self.navigate(p))
            crumb.dropped.connect(self._move_into)
            self.crumbs.addWidget(crumb)

    def _activate(self, index):
        e = index.data(LibraryModel.EntryRole)
        if e.is_dir:
            self.navigate(e.path)
        else:
            self.openRequested.emit(e.path)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.grid.currentIndex().isValid():
            self._activate(self.grid.currentIndex())
        else:
            super().keyPressEvent(event)

    # ------------------------------------------------------------------ file operations

    def _selected(self):
        return [i.data(LibraryModel.EntryRole) for i in self.grid.selectionModel().selectedIndexes()]

    def _error(self, msg):
        QMessageBox.warning(self, "reed", msg)

    def new_folder(self):
        name, ok = QInputDialog.getText(self, "New folder", "Folder name:", text="New folder")
        name = name.strip()
        if not ok or not name:
            return
        path = os.path.join(self.current, name)
        try:
            os.makedirs(path)
        except OSError as exc:
            return self._error(f"Couldn't create the folder:\n{exc}")
        self.refresh(select=path)

    def import_files(self):
        start = self.settings.value("import_dir", os.path.expanduser("~"))
        paths, _ = QFileDialog.getOpenFileNames(self, "Add PDFs to this folder", start, "PDF files (*.pdf)")
        if paths:
            self.settings.setValue("import_dir", os.path.dirname(paths[0]))
            self._copy_into(paths, self.current)

    def _copy_into(self, paths, folder):
        last = None
        for src in paths:
            try:
                last = unique_path(folder, os.path.basename(src))
                shutil.copy2(src, last)
            except OSError as exc:
                self._error(f"Couldn't copy {os.path.basename(src)}:\n{exc}")
        self.refresh(select=last)

    def _move_into(self, paths, folder):
        for src in paths:
            if os.path.normpath(os.path.dirname(src)) == os.path.normpath(folder):
                continue
            if os.path.isdir(src) and os.path.normpath(folder).startswith(os.path.normpath(src) + os.sep):
                continue    # can't move a folder into itself
            try:
                shutil.move(src, unique_path(folder, os.path.basename(src)))
            except OSError as exc:
                self._error(f"Couldn't move {os.path.basename(src)}:\n{exc}")
        self.refresh()

    def _on_drop(self, paths, target, move):
        if move:
            self._move_into(paths, target)
        else:
            self._copy_into(paths, target or self.current)

    def rename_selected(self):
        sel = self._selected()
        if len(sel) != 1:
            return
        e = sel[0]
        name, ok = QInputDialog.getText(self, "Rename", "New name:", text=e.name)
        name = name.strip()
        if not ok or not name or name == e.name:
            return
        new = os.path.join(os.path.dirname(e.path), name + ("" if e.is_dir else ".pdf"))
        if os.path.exists(new):
            return self._error("Something with that name already exists.")
        try:
            os.rename(e.path, new)
        except OSError as exc:
            return self._error(f"Couldn't rename:\n{exc}")
        self.refresh(select=new)

    def trash_selected(self):
        sel = self._selected()
        if not sel:
            return
        what = f"“{sel[0].name}”" if len(sel) == 1 else f"{len(sel)} items"
        if QMessageBox.question(self, "Move to trash", f"Move {what} to the trash?") != QMessageBox.Yes:
            return
        from PySide6.QtCore import QFile
        for e in sel:
            if not QFile.moveToTrash(e.path):
                self._error(f"Couldn't move “{e.name}” to the trash.")
        self.refresh()

    def move_selected_to(self):
        sel = self._selected()
        if not sel:
            return
        folder = QFileDialog.getExistingDirectory(self, "Move to folder", self.root)
        if folder:
            self._move_into([e.path for e in sel], folder)

    def _context_menu(self, pos):
        idx = self.grid.indexAt(pos)
        menu = QMenu(self)
        if idx.isValid():
            if not self.grid.selectionModel().isSelected(idx):
                self.grid.setCurrentIndex(idx)
            e = idx.data(LibraryModel.EntryRole)
            menu.addAction("Open", lambda: self._activate(idx))
            menu.addAction("Rename…", self.rename_selected).setShortcut("F2")
            menu.addAction("Move to…", self.move_selected_to)
            menu.addAction("Show in file manager", lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(e.path if e.is_dir else os.path.dirname(e.path))))
            menu.addSeparator()
            menu.addAction("Move to trash", self.trash_selected).setShortcut("Del")
        else:
            menu.addAction("New folder…", self.new_folder).setShortcut("Ctrl+Shift+N")
            menu.addAction("Add PDFs…", self.import_files).setShortcut("Ctrl+O")
            menu.addAction("Show in file manager",
                           lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.current)))
        menu.exec(self.grid.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------ menus

    def _fill_recent(self):
        self.recent_menu.clear()
        recent = [p for p in (self.settings.value("recent", []) or []) if os.path.exists(p)]
        if not recent:
            self.recent_menu.addAction("Nothing read yet").setEnabled(False)
        for path in recent[:12]:
            self.recent_menu.addAction(os.path.basename(path)[:-4],
                                       lambda p=path: self.openRequested.emit(p))

    def _settings_menu(self):
        menu = QMenu(self)
        menu.addAction("Change library folder…", self.choose_root)
        anim = menu.addAction("Animate opening and closing files")
        anim.setCheckable(True)
        anim.setChecked(self.settings.value("animations", True, type=bool))
        anim.toggled.connect(lambda on: self.settings.setValue("animations", on))
        menu.addSeparator()
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(12, 6, 12, 8)
        lay.addWidget(QLabel("Window transparency", objectName="dim"))
        slider = QSlider(Qt.Horizontal)
        slider.setRange(0, 60)
        slider.setValue(round((1 - float(self.settings.value("opacity", theme.default_opacity()))) * 100))
        slider.setMinimumWidth(200)
        slider.valueChanged.connect(lambda v: self.opacityChanged.emit(1 - v / 100))
        lay.addWidget(slider)
        wa = QWidgetAction(menu)
        wa.setDefaultWidget(box)
        menu.addAction(wa)
        return menu

    def choose_root(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose library folder", self.root)
        if folder:
            self.root = folder
            self.settings.setValue("library_root", folder)
            self.navigate(folder)

    def reveal(self, path: str):
        """Show the folder containing path (if it's inside the library) with it selected."""
        folder = os.path.dirname(path)
        root = os.path.normpath(self.root)
        if folder == root or folder.startswith(root + os.sep):
            self.navigate(folder, select=path)
        else:
            self.refresh()

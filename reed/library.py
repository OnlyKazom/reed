"""The library: reed's own folders (independent of the file system) plus recently opened files."""
import os
import re
import shutil

from PySide6.QtCore import (QEasingCurve, QEvent, QPoint, QRect, QRectF, QSize, QStandardPaths, Qt, QTimer, QUrl,
                            QVariantAnimation, Signal)
from PySide6.QtGui import QAction, QDesktopServices, QFont, QFontMetrics, QImageReader, QKeySequence, QPainter, QPalette
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLayout,
                               QLineEdit, QMessageBox,
                               QPushButton, QScrollArea, QSlider, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
                               QWidgetAction)

from reed import anim, frames, icons, theme
from reed.frames import Menu, Splitter
from reed.board import CHECK_W, Board, InAppDrag, _Draggable, paint_check, read_mime
from reed.formats import dialog_filter, display_name, is_supported
from reed.folderstyle import FolderDialog, emoji_font, paint_folder
from reed.reader import doc_key, is_done, set_done
from reed.store import FOLDER_COLORS, Store
from reed.thumbs import Thumbnails, paint_thumb


def background_path() -> str:
    """Where the background picture you chose is kept (a copy, so moving the original doesn't lose it)."""
    base = QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)
    return os.path.join(base, "reed", "background")

CARD_W, CARD_H = 172, 196
THUMB_W = 34


def natural_key(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


class FlowLayout(QLayout):
    """Wrapping left-to-right layout (for the folder cards)."""

    def __init__(self, parent=None, spacing=14):
        super().__init__(parent)
        self.items = []
        self.setSpacing(spacing)

    def addItem(self, item):
        self.items.append(item)

    def count(self):
        return len(self.items)

    def itemAt(self, i):
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i):
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self.items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _arrange(self, rect, apply):
        m = self.contentsMargins()
        r = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h = r.x(), r.y(), 0
        for item in self.items:
            hint = item.sizeHint()
            if x + hint.width() > r.right() + 1 and line_h > 0:
                x, y, line_h = r.x(), y + line_h + self.spacing(), 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self.spacing()
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y() + m.bottom()


class DragHost:
    """Mixin: run a drag and apply the resulting change only once the drag is over."""

    def start_drag(self, widget, payload, hotspot, actions=Qt.MoveAction):
        InAppDrag(self, widget, payload, hotspot, actions)

    def run_drop(self, action):
        if getattr(self, "_dragging", False):
            self._deferred = action
        else:
            QTimer.singleShot(0, action)


# ---------------------------------------------------------------------- home: folder cards

class FolderCard(_Draggable):
    def __init__(self, home, folder, count):
        super().__init__(home)
        self.folder, self.count = folder, count
        self.drop_target = False
        self.setFixedSize(CARD_W, CARD_H)
        self.setCursor(Qt.PointingHandCursor)
        self._open = 0.0                        # hover: the folder opens a little (see paint_folder)
        self._anim = QVariantAnimation(self)
        self._anim.valueChanged.connect(self._set_open)

    def _set_open(self, v):
        self._open = v
        self.update()

    def _animate_open(self, to):
        self._anim.stop()
        self._anim.setStartValue(self._open)
        self._anim.setEndValue(float(to))
        self._anim.setDuration(460 if to else 260)
        curve = QEasingCurve(QEasingCurve.OutBack if to else QEasingCurve.OutCubic)
        if to:
            curve.setOvershoot(2.2)                  # a small bounce as it opens
        self._anim.setEasingCurve(curve)
        self._anim.start()

    def enterEvent(self, event):
        super().enterEvent(event)
        self._animate_open(1)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._animate_open(0)

    def payload(self):
        return {"kind": "folder", "id": self.folder["id"]}

    def clicked(self):
        self.board.view.open_folder(self.folder["id"])

    def contextMenuEvent(self, event):
        view, fid = self.board.view, self.folder["id"]
        menu = Menu(self)
        menu.addAction("Open", lambda: view.open_folder(fid))
        menu.addAction("Customize…", lambda: view.customize_folder(fid))
        menu.addAction("Show in file manager", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(view.store.folder_dir(self.folder))))
        menu.addSeparator()
        menu.addAction("Delete folder", lambda: view.delete_folder(fid))
        menu.exec(event.globalPos())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        hovered = self.underMouse()
        if hovered or self.drop_target:
            p.setPen(Qt.NoPen)
            p.setBrush(theme.tone(0.5) if self.drop_target else theme.accent(0.06))     # dropping: screentone
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 16, 16)
        paint_folder(p, QRectF(14, 12, r.width() - 28, r.height() - 72), self.folder["color"],
                     self.folder.get("emoji", ""), open_t=1.0 if self.drop_target else self._open)
        fm = QFontMetrics(self.font())
        dark = self.board.view.dark_behind(self, QRect(0, self.height() - 56, self.width(), 50))
        p.setPen(theme.ON_DARK if dark else theme.TEXT)
        name = fm.elidedText(self.folder["name"], Qt.ElideRight, int(r.width() - 16))
        p.drawText(QRectF(8, r.height() - 54, r.width() - 16, 22), Qt.AlignHCenter | Qt.AlignVCenter, name)
        p.setPen(theme.ON_DARK_DIM if dark else theme.TEXT_DIM)
        label = "Drop to add" if self.drop_target else f"{self.count} file{'s' * (self.count != 1)}"
        p.drawText(QRectF(8, r.height() - 32, r.width() - 16, 20), Qt.AlignHCenter | Qt.AlignVCenter, label)


class NewFolderCard(QPushButton):
    def __init__(self, slot):
        super().__init__()
        self.setFixedSize(CARD_W, CARD_H)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.clicked.connect(slot)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(10, 10, -10, -42)
        view = getattr(self.parentWidget(), "view", None)
        dark = view is not None and view.dark_behind(self, QRect(10, 10, self.width() - 20, self.height() - 52))
        dark_label = view is not None and view.dark_behind(self, QRect(0, self.height() - 44, self.width(), 22))
        pen = p.pen()
        pen.setColor((theme.ON_DARK if dark else theme.INK) if self.underMouse() else (theme.ON_DARK_DIM if dark else theme.accent(0.5)))
        pen.setStyle(Qt.DashLine)
        pen.setWidthF(1.5)
        p.setPen(pen)
        p.drawRoundedRect(r, 16, 16)
        p.setPen((theme.ON_DARK if dark else theme.TEXT) if self.underMouse() else (theme.ON_DARK_DIM if dark else theme.TEXT_DIM))
        font = QFont(self.font())
        font.setPointSizeF(font.pointSizeF() * 2.4)
        p.setFont(font)
        p.drawText(r, Qt.AlignCenter, "+")
        p.setFont(self.font())
        p.setPen((theme.ON_DARK if dark_label else theme.TEXT) if self.underMouse() else (theme.ON_DARK_DIM if dark_label else theme.TEXT_DIM))
        p.drawText(QRectF(0, self.height() - 44, self.width(), 22), Qt.AlignCenter, "New folder")


class HomeGrid(DragHost, QWidget):
    def __init__(self, view):
        super().__init__()
        self.view = view
        self.cards = []
        self.setAcceptDrops(True)
        self.flow = FlowLayout(self)
        self.flow.setContentsMargins(24, 6, 24, 24)
        self.indicator = QFrame(self, objectName="dropIndicator")
        self.indicator.hide()
        self._hover_card = None

    def rebuild(self):
        self._hover_card = None
        while self.flow.count():
            w = self.flow.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        self.cards = []
        store = self.view.store
        for folder in store.folders:
            card = FolderCard(self, folder, len(store.files(folder)))
            self.cards.append(card)
            self.flow.addWidget(card)
        self.flow.addWidget(NewFolderCard(self.view.new_folder))
        self.indicator.raise_()
        self.updateGeometry()

    def contextMenuEvent(self, event):
        menu = Menu(self)
        menu.addAction("New folder…", self.view.new_folder)
        menu.addAction("Import a folder from disk…", self.view.import_folder)
        menu.exec(event.globalPos())

    def _card_at(self, pos):
        for card in self.cards:
            if card.geometry().contains(pos):
                return card
        return None

    def _set_hover(self, card):
        if self._hover_card is not card:
            if self._hover_card is not None:
                self._hover_card.drop_target = False
                self._hover_card.update()
            self._hover_card = card
            if card is not None:
                card.drop_target = True
                card.update()

    def drag_off(self):
        self.indicator.hide()
        self._set_hover(None)

    def _reorder_target(self, pos):
        if not self.cards:
            return 0, None
        best = min(self.cards, key=lambda c: (abs(c.geometry().center().y() - pos.y()) > CARD_H / 2,
                                              abs(c.geometry().center().x() - pos.x())))
        g = best.geometry()
        after = pos.x() > g.center().x()
        index = self.cards.index(best) + (1 if after else 0)
        x = g.right() + 6 if after else g.left() - 9
        return index, QRect(x, g.top() + 8, 3, g.height() - 16)

    def dragEnterEvent(self, event):
        payload = read_mime(event.mimeData())
        if payload and payload["kind"] in ("folder", "file", "files"):
            event.acceptProposedAction()
        else:
            event.ignore()

    def drag_over(self, payload, pos) -> bool:
        """Show where a drop at pos would land (False: it can't land here)."""
        if payload is None or payload["kind"] not in ("folder", "file", "files"):
            self.drag_off()
            return False
        if payload["kind"] == "folder":
            _, rect = self._reorder_target(pos)
            if rect is not None:
                self.indicator.setGeometry(rect)
                self.indicator.show()
                self.indicator.raise_()
            return True
        card = self._card_at(pos)
        self._set_hover(card)
        return card is not None

    def drop_action(self, payload, pos):
        """What a drop at pos does, as a callable to run once the drag is over (None: nothing lands)."""
        store = self.view.store
        self.drag_off()
        if payload is None or payload["kind"] not in ("folder", "file", "files"):
            return None
        if payload["kind"] == "folder":
            index, _ = self._reorder_target(pos)
            return lambda: store.move_folder(payload["id"], index)
        card = self._card_at(pos)
        if card is None:
            return None
        paths = payload["paths"] if payload["kind"] == "files" else [payload["path"]]
        fid = card.folder["id"]
        return lambda: store.place_files(fid, paths)

    # system drags: files from a file manager, or our own items brought back from outside the window

    def dragMoveEvent(self, event):
        payload = read_mime(event.mimeData())
        if not self.drag_over(payload, event.position().toPoint()):
            event.ignore()
            return
        event.setDropAction(Qt.MoveAction if payload["kind"] == "folder" else Qt.CopyAction)
        event.accept()

    def dragLeaveEvent(self, event):
        self.drag_off()

    def dropEvent(self, event):
        payload = read_mime(event.mimeData())
        action = self.drop_action(payload, event.position().toPoint())
        if action is None:
            event.ignore()
            return
        event.setDropAction(Qt.MoveAction if payload["kind"] == "folder" else Qt.CopyAction)
        event.accept()
        self.run_drop(action)


# ---------------------------------------------------------------------- recently opened

class RecentRow(_Draggable):
    def __init__(self, panel, path, folders):
        super().__init__(panel)
        self.path, self.folders = path, folders
        self.done = is_done(panel.view.settings, path)
        self.setFixedHeight(54)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(path + "\n\nDrag into a folder to add it there.")

    def payload(self):
        return {"kind": "file", "folder": None, "path": self.path}

    def mousePressEvent(self, event):
        self._press_x = event.position().x()
        super().mousePressEvent(event)

    def clicked(self):
        if getattr(self, "_press_x", 0) >= self.width() - CHECK_W - 4:
            self.board.view.toggle_done(self.path)          # the check-mark spot
        else:
            self.board.view.openRequested.emit(self.path)

    def contextMenuEvent(self, event):
        self.board.row_menu(self, event.globalPos())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect())
        if self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(theme.ink(self, 0.09))
            p.drawRoundedRect(r, 10, 10)
        thumb = QRectF(8, (r.height() - 44) / 2, THUMB_W, 44)
        paint_thumb(p, thumb, self.board.view.thumbs.get(self.path))
        x = thumb.right() + 10
        w = r.width() - x - CHECK_W - 4
        if paint_check(p, QRectF(r.width() - CHECK_W - 4, 0, CHECK_W, r.height()), self.done, self.underMouse(), self.path, theme.ink(self)):
            QTimer.singleShot(16, self.update)
        fm = QFontMetrics(self.font())
        p.setPen(theme.text(self))
        p.drawText(QRectF(x, 8, w, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(display_name(self.path), Qt.ElideRight, int(w)))
        bits = []
        if self.folders:
            bits.append(" · ".join(self.folders))
        p.setPen(theme.dim(self))
        p.drawText(QRectF(x, 27, w, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText("  ·  ".join(bits) or "not in a folder", Qt.ElideRight, int(w)))


class RecentPanel(DragHost, QFrame):
    def __init__(self, view):
        super().__init__()
        self.view = view
        view.thumbs.ready.connect(self._thumb_ready)

        title = QLabel("Recently opened", objectName="panelTitle")
        hint = QLabel("Drag a file onto a folder to file it", objectName="dim")
        self.rows_box = QWidget()
        self.rows = QVBoxLayout(self.rows_box)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(2)
        self.rows.addStretch(1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.rows_box)
        self.scroll.viewport().setAutoFillBackground(False)
        self.empty = QLabel("Files you open will show up here.", objectName="dim", alignment=Qt.AlignCenter)
        self.empty.setWordWrap(True)
        open_btn = QPushButton("  Open a file…")
        open_btn.setIcon(icons.icon("file"))
        open_btn.setProperty("iconName", "file")              # (redrawn white inside dark glass)
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.setFocusPolicy(Qt.NoFocus)
        open_btn.setToolTip("Open a file from your computer  (Ctrl+O)")
        open_btn.clicked.connect(view.open_file_dialog)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 14, 10, 10)
        lay.setSpacing(4)
        self.clear_btn = QPushButton("Clear", objectName="ghost")
        self.clear_btn.setCursor(Qt.PointingHandCursor)
        self.clear_btn.setFocusPolicy(Qt.NoFocus)
        self.clear_btn.setToolTip("Clear the recently opened list (the files themselves stay)")
        self.clear_btn.clicked.connect(view.clear_recent)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.addWidget(title, 1)
        head.addWidget(self.clear_btn)
        lay.addLayout(head)
        lay.addWidget(hint)
        lay.addSpacing(6)
        lay.addWidget(self.scroll, 1)
        lay.addWidget(self.empty, 1)
        lay.addSpacing(6)
        lay.addWidget(open_btn)

    def paintEvent(self, event):
        frames.paint(self, "side")

    def refresh(self):
        while self.rows.count() > 1:
            w = self.rows.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        recent = self.view.recent()
        where = {}
        for folder in self.view.store.folders:
            for path in self.view.store.files(folder):
                where.setdefault(path, []).append(folder["name"])
        for i, path in enumerate(recent):
            self.rows.insertWidget(i, RecentRow(self, path, where.get(path, [])))
        self.empty.setVisible(not recent)
        self.scroll.setVisible(bool(recent))
        self.clear_btn.setVisible(bool(recent))
        self.view.thumbs.request(recent)

    def _thumb_ready(self, path):
        for i in range(self.rows.count() - 1):
            w = self.rows.itemAt(i).widget()
            if w is not None and w.path == path:
                w.update()

    def row_menu(self, row, pos):
        view = self.view
        menu = Menu(self)
        menu.addAction("Open", lambda: view.openRequested.emit(row.path))
        menu.addAction("Rename file…", lambda: view.rename_file(row.path))
        menu.addAction("Remove check mark" if row.done else "Mark as done", lambda: view.toggle_done(row.path))
        add = menu.addMenu("Add to folder")
        for folder in view.store.folders:
            label = f"{folder.get('emoji', '')}  {folder['name']}".strip()
            add.addAction(label, lambda fid=folder["id"]: view.store.place_files(fid, [row.path]))
        if not view.store.folders:
            add.addAction("No folders yet").setEnabled(False)
        menu.addAction("Show in file manager", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(os.path.dirname(row.path))))
        menu.addSeparator()
        menu.addAction("Remove from recent", lambda: view.forget_recent(row.path))
        menu.exec(pos)

    def start_drag(self, widget, payload, hotspot, actions=Qt.CopyAction):
        super().start_drag(widget, payload, hotspot, actions)


# ---------------------------------------------------------------------- search

class SearchRow(_Draggable):
    """A search hit: a folder (opens it) or a file (opens it; draggable like a recent file)."""

    def __init__(self, results, kind, title, subtitle, path=None, folder=None):
        super().__init__(results)
        self.kind, self.title, self.subtitle, self.path, self.folder = kind, title, subtitle, path, folder
        self.setFixedHeight(54)
        self.setCursor(Qt.PointingHandCursor)
        if path:
            self.setToolTip(path)

    def payload(self):
        return {"kind": "file", "folder": None, "path": self.path} if self.path else None

    def clicked(self):
        view = self.board.view
        if self.kind == "folder":
            view.search.clear()
            view.open_folder(self.folder["id"])
        else:
            view.openRequested.emit(self.path)

    def contextMenuEvent(self, event):
        if self.path:
            menu = Menu(self)
            menu.addAction("Open", self.clicked)
            menu.addAction("Rename file…", lambda: self.board.view.rename_file(self.path))
            menu.addAction("Show in file manager", lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(os.path.dirname(self.path))))
            menu.exec(event.globalPos())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        if self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(theme.accent(0.09))
            p.drawRoundedRect(r, 10, 10)
        icon = QRectF(10, 6, 42, r.height() - 12)
        if self.kind == "folder":
            paint_folder(p, icon, self.folder["color"], self.folder.get("emoji", ""))
        else:
            paint_thumb(p, icon.adjusted(4, 0, -4, 0), self.board.view.thumbs.get(self.path))
        x = icon.right() + 14
        w = r.width() - x - 10
        fm = QFontMetrics(self.font())
        dark = self.board.view.dark_behind(self)
        p.setPen(theme.ON_DARK if dark else theme.TEXT)
        p.drawText(QRectF(x, 8, w, 20), Qt.AlignLeft | Qt.AlignVCenter, fm.elidedText(self.title, Qt.ElideRight, int(w)))
        p.setPen(theme.ON_DARK_DIM if dark else theme.TEXT_DIM)
        p.drawText(QRectF(x, 27, w, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(self.subtitle, Qt.ElideRight, int(w)))


class SearchResults(DragHost, QWidget):
    def __init__(self, view):
        super().__init__()
        self.view = view
        self.rows = []
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(24, 0, 24, 24)
        self.lay.setSpacing(2)
        view.thumbs.ready.connect(self._thumb_ready)

    def start_drag(self, widget, payload, hotspot, actions=Qt.CopyAction):
        super().start_drag(widget, payload, hotspot, actions)

    def _thumb_ready(self, path):
        for row in self.rows:
            if row.path == path:
                row.update()

    def show_results(self, query):
        while self.lay.count():
            w = self.lay.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        self.rows = []
        words = query.lower().split()
        match = lambda text: all(w in text.lower() for w in words)
        store = self.view.store
        folders = [f for f in store.folders if match(f["name"])]
        files, seen = [], set()
        for folder in store.folders:
            multi = len(folder["columns"]) > 1
            for ci, col in enumerate(folder["columns"]):
                for group in col["groups"]:
                    for path in group["items"]:
                        if match(display_name(path)):
                            where = [folder["name"]]
                            if multi and col["title"]:
                                where.append(col["title"])
                            if group["title"]:
                                where.append(group["title"])
                            files.append((path, " › ".join(where)))
                            seen.add(path)
        for path in self.view.recent():
            if path not in seen and match(display_name(path)):
                files.append((path, "Recently opened"))
                seen.add(path)

        def heading(text):
            label = QLabel(text, objectName="dim")
            label.setContentsMargins(10, 10, 0, 4)
            self.lay.addWidget(label)

        if folders:
            heading("Folders")
            for folder in folders:
                n = len(store.files(folder))
                row = SearchRow(self, "folder", folder["name"], f"{n} file{'s' * (n != 1)}", folder=folder)
                self.rows.append(row)
                self.lay.addWidget(row)
        if files:
            heading("Files")
            for path, where in files[:200]:
                row = SearchRow(self, "file", display_name(path), where, path=path)
                self.rows.append(row)
                self.lay.addWidget(row)
            self.view.thumbs.request([p for p, _ in files[:200]])
        if not self.rows:
            empty = QLabel(f"Nothing in your library matches “{query}”.", objectName="emptyHint",
                           alignment=Qt.AlignCenter)
            empty.setContentsMargins(0, 60, 0, 0)
            self.lay.addWidget(empty)
        self.lay.addStretch(1)

    def first(self):
        return self.rows[0] if self.rows else None


# ---------------------------------------------------------------------- the view

def tool_button(name, tip, slot=None):
    b = QToolButton()
    b.setProperty("iconName", name)               # (redrawn white over a dark background picture)
    b.setIcon(icons.icon(name))
    b.setIconSize(QSize(20, 20))
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    if slot:
        b.clicked.connect(slot)
    return b


class LibraryView(QWidget):
    openRequested = Signal(str)
    pictureChanged = Signal()           # a background picture was chosen or removed
    panelTransparencyChanged = Signal(float)
    helpRequested = Signal()

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.store = Store()
        self.thumbs = Thumbnails(self)
        self.fid = None
        self.setFocusPolicy(Qt.StrongFocus)
        self._refresh_timer = QTimer(self, singleShot=True, interval=0)
        self._refresh_timer.timeout.connect(self.refresh)
        self.store.changed.connect(self._refresh_timer.start)
        self.store.pathsChanged.connect(self._carry_over)

        # header
        self.back_btn = tool_button("back", "All folders  (Backspace / mouse back)", self.go_home)
        self.title = QLabel(objectName="heading")
        self.title_emoji = QLabel()
        self.title_emoji.setFont(emoji_font(26))
        from reed.syncbridge import SyncButton
        self.sync_btn = SyncButton()
        settings_btn = tool_button("sliders", "Settings")
        settings_btn.setPopupMode(QToolButton.InstantPopup)
        settings_btn.setMenu(self._settings_menu())

        self.home_actions = [
            tool_button("folder-plus", "New folder  (Ctrl+Shift+N)", self.new_folder),
            tool_button("import", "Import a folder from disk", self.import_folder),
        ]
        self.folder_actions = [
            tool_button("file", "Add files to this folder  (Ctrl+Shift+O)", self.add_files),
            tool_button("group-plus", "New group  (Ctrl+Shift+G)", lambda: self.board.new_group(0)),
            tool_button("columns", "New column", lambda: self.board.new_column()),
            tool_button("edit", "Customize folder  (F2)", lambda: self.customize_folder(self.fid)),
        ]
        header = QHBoxLayout()
        self._header = header
        header.setContentsMargins(24, 0, 0, 0)
        header.setSpacing(6)
        header.addWidget(self.back_btn)
        header.addWidget(self.title_emoji)
        header.addWidget(self.title)
        header.addStretch(1)
        self.search = QLineEdit(placeholderText="Search your library…", clearButtonEnabled=True)
        self.search.setFixedWidth(260)
        self.search_icon = self.search.addAction(icons.icon("search", theme.TEXT_DIM.name()), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(lambda _: self._search_timer.start())
        self.search.installEventFilter(self)
        self._search_timer = QTimer(self, singleShot=True, interval=120)
        self._search_timer.timeout.connect(self._run_search)
        header.addWidget(self.search)
        header.addSpacing(6)
        for b in self.home_actions + self.folder_actions:
            header.addWidget(b)
        header.addWidget(self.sync_btn)
        header.addWidget(settings_btn)
        header.addWidget(tool_button("help", "Keyboard shortcuts  (F1)", self.helpRequested.emit))

        # pages
        self.home = HomeGrid(self)
        self.home_scroll = QScrollArea()
        self.home_scroll.setWidget(self.home)
        self.home_scroll.setWidgetResizable(True)
        self.home_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.home_scroll.viewport().setAutoFillBackground(False)
        self.board_scroll = QScrollArea()
        self.board = Board(self.store, lambda p: is_done(self.settings, p), self.board_scroll, self.thumbs)
        self.board.settings = settings                    # remembers the widths you give columns
        self.board.openRequested.connect(self.openRequested)
        self.board.renameRequested.connect(self.rename_file)
        self.board.doneToggled.connect(self.toggle_done)
        self.board.deleted.connect(self._report_trash_failures)
        self.board_scroll.setWidget(self.board)
        self.board_scroll.horizontalScrollBar().valueChanged.connect(lambda _: self.retint())   # columns slide over the picture
        self.board_scroll.setWidgetResizable(True)
        self.board_scroll.viewport().setAutoFillBackground(False)
        self.results = SearchResults(self)
        self.results_scroll = QScrollArea()
        self.results_scroll.setWidget(self.results)
        self.results_scroll.setWidgetResizable(True)
        self.results_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.results_scroll.viewport().setAutoFillBackground(False)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.home_scroll)
        self.pages.addWidget(self.board_scroll)
        self.pages.addWidget(self.results_scroll)

        main_box = QWidget()
        main = QVBoxLayout(main_box)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(14)
        main.addLayout(header)
        main.addWidget(self.pages, 1)

        self.recent_panel = RecentPanel(self)
        # the right side: the planner (deadlines / this folder's to-dos) above, recently opened below
        from reed.planner import Planner, PlannerPanel
        self.planner = Planner()
        self.planner_panel = PlannerPanel(self, self.planner)
        # both gaps can be dragged: how wide the right side is, and where the two panels meet
        self.side_split = Splitter(Qt.Vertical)
        self.side_split.addWidget(self.planner_panel)
        self.side_split.addWidget(self.recent_panel)
        self.main_split = Splitter(Qt.Horizontal)
        self.main_split.addWidget(main_box)
        self.main_split.addWidget(self.side_split)
        self.main_split.setStretchFactor(0, 1)
        self.main_split.setStretchFactor(1, 0)
        main_box.setMinimumWidth(420)
        for panel in (self.planner_panel, self.recent_panel):      # (a splitter takes its limits from what's in it)
            panel.setMinimumSize(240, 150)
            panel.setMaximumWidth(620)
        if not self.main_split.restoreState(settings.value("split_main", b"")):
            self.main_split.setSizes([1000, 300])
        if not self.side_split.restoreState(settings.value("split_side", b"")):
            self.side_split.setSizes([1, 1])
        self.main_split.splitterMoved.connect(lambda *_: settings.setValue("split_main", self.main_split.saveState()))
        self.side_split.splitterMoved.connect(lambda *_: settings.setValue("split_side", self.side_split.saveState()))
        outer = QHBoxLayout(self)
        outer.setContentsMargins(4, 16, 14, 14)
        outer.addWidget(self.main_split)

        self._make_shortcuts()
        self.store.sync()            # migrate old link-only folders, pick up files added by hand
        last = settings.value("open_folder", "")
        if last and self.store.folder(last):
            self.open_folder(last)
        else:
            self.go_home()

    def _make_shortcuts(self):
        def add(keys, slot):
            a = QAction(self)
            a.setShortcuts([QKeySequence(k) for k in keys])
            a.setShortcutContext(Qt.WidgetWithChildrenShortcut)
            a.triggered.connect(slot)
            self.addAction(a)

        add(["Backspace", "Alt+Up", "Alt+Left"], self.go_up)
        add(["Ctrl+O"], self.open_file_dialog)
        add(["Ctrl+Shift+N"], self.new_folder)
        add(["Ctrl+Shift+O"], lambda: self.add_files() if self.fid else None)
        add(["Ctrl+Shift+G"], lambda: self.board.new_group(0) if self.fid else None)
        add(["F2"], lambda: self.customize_folder(self.fid) if self.fid else None)
        add(["F5"], self.refresh)
        add(["Ctrl+F", "/"], self.focus_search)

    def focus_search(self):
        if self.fid is not None:
            self.go_home()
        self.search.setFocus()
        self.search.selectAll()

    def eventFilter(self, obj, event):
        if obj is self.search and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Escape:
                self.search.clear()
                self.setFocus()
                return True
            if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.search.text().strip():
                first = self.results.first()
                if first is not None:
                    first.clicked()
                return True
        return super().eventFilter(obj, event)

    def _run_search(self):
        query = self.search.text().strip()
        if self.fid is not None:
            return
        if query:
            self.results.show_results(query)
            self.results_scroll.verticalScrollBar().setValue(0)
            self.pages.setCurrentWidget(self.results_scroll)
        else:
            self.pages.setCurrentWidget(self.home_scroll)

    # ------------------------------------------------------------------ navigation

    def open_folder(self, fid):
        self.store.sync()
        if self.store.folder(fid) is None:
            return
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.fid = fid
        self.settings.setValue("open_folder", fid)
        self.board.set_folder(fid)
        self.board_scroll.horizontalScrollBar().setValue(0)
        self.board_scroll.verticalScrollBar().setValue(0)
        self.pages.setCurrentWidget(self.board_scroll)
        self._update_header()
        self.recent_panel.refresh()
        self.planner_panel.set_folder(fid)
        self.setFocus()

    def go_home(self):
        self.store.sync()
        self.fid = None
        self.settings.setValue("open_folder", "")
        self.home.rebuild()
        self._run_search()
        self._update_header()
        self.recent_panel.refresh()
        self.planner_panel.set_folder(None)
        self.setFocus()

    def go_up(self) -> bool:
        if self.fid is None:
            return False
        self.go_home()
        return True

    def _update_header(self):
        folder = self.store.folder(self.fid) if self.fid else None
        self.back_btn.setVisible(folder is not None)
        self.search.setVisible(folder is None)
        for b in self.home_actions:
            b.setVisible(folder is None)
        for b in self.folder_actions:
            b.setVisible(folder is not None)
        self.title.setText(folder["name"] if folder else "Library")
        self.planner_panel.refresh_soon()                 # (the to-do list shows the folder's name)
        self.title_emoji.setText(folder.get("emoji", "") if folder else "")
        self.title_emoji.setVisible(bool(folder and folder.get("emoji")))
        QTimer.singleShot(0, self.retint)              # once the header is laid out again

    # ------------------------------------------------------------------ over a background picture

    def dark_behind(self, w: QWidget, rect: QRect = None) -> bool:
        """Is the background picture dark behind w (or rect, in w's coordinates)? Then what's drawn there
        straight on the background (no panel behind it) is drawn white."""
        backdrop = getattr(self.window(), "backdrop", None)
        if backdrop is None or not backdrop.isAncestorOf(w):
            return False
        r = rect if rect is not None else w.rect()
        return backdrop.luminance(QRect(w.mapTo(backdrop, r.topLeft()), r.size())) < 0.45

    def retint(self):
        """The header's text and icons turn white where the picture behind them is dark (and back to ink)."""
        for i in range(self._header.count()):
            w = self._header.itemAt(i).widget()
            if w is None or not w.isVisible():
                continue
            dark = self.dark_behind(w)
            if getattr(w, "_on_dark", False) == dark:
                continue
            w._on_dark = dark
            ink, dim = (theme.ON_DARK, theme.ON_DARK_DIM) if dark else (theme.TEXT, theme.TEXT_DIM)
            if w is self.search:
                w.setProperty("onDark", dark)
                pal = w.palette()
                pal.setColor(QPalette.PlaceholderText, dim)
                w.setPalette(pal)
                w.style().unpolish(w)
                w.style().polish(w)
                self.search_icon.setIcon(icons.icon("search", dim.name()))
            elif w is self.sync_btn:
                w.on_dark = dark
                w._paint()
            elif isinstance(w, QToolButton) and w.property("iconName"):
                w.setIcon(icons.icon(w.property("iconName"), ink.name()))
            elif isinstance(w, QLabel):
                w.setStyleSheet(f"color: {ink.name()};" if dark else "")
        # glass panels: what's inside them turns white where the picture behind them is dark
        backdrop = getattr(self.window(), "backdrop", None)
        on_picture = backdrop is not None and backdrop.has_picture()
        for panel in list(self.board.columns) + [self.planner_panel, self.recent_panel]:
            panel.setProperty("glass", on_picture)       # what's painted inside decides its own colour (theme.text)
            # labels, buttons and fields each look at the picture right behind themselves
            for w in panel.findChildren(QWidget):
                if isinstance(w, (QLabel, QPushButton, QToolButton, QLineEdit)) and w.isVisible():
                    dark = on_picture and self.dark_behind(w)
                    if bool(w.property("glassDark")) != dark:
                        w.setProperty("glassDark", dark)
                        w.style().unpolish(w)
                        w.style().polish(w)
                        if w.property("iconName"):
                            w.setIcon(icons.icon(w.property("iconName"), (theme.ON_DARK if dark else theme.TEXT).name()))
                w.update()
        for card in self.home.cards:
            card.update()
        self.home.update()
        self.results.update()
        for row in self.results.rows:
            row.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self.retint)

    def refresh(self):
        self.store.sync()
        if self.fid is not None and self.store.folder(self.fid) is None:
            self.fid = None
        if self.fid is None:
            self.home.rebuild()
            self._run_search()
        else:
            self.board.rebuild()
        self._update_header()
        self.recent_panel.refresh()

    def reveal(self, path: str):
        """Called when coming back from the reader: progress and recents have changed."""
        self.refresh()

    def focus_main(self):
        self.setFocus()

    def prepare_snapshot(self):
        QApplication.sendPostedEvents(None, QEvent.LayoutRequest)

    # ------------------------------------------------------------------ recents

    def recent(self):
        return [p for p in (self.settings.value("recent", []) or []) if os.path.exists(p)][:30]

    def clear_recent(self):
        """Empty the recently opened list. It only holds links, so no file is touched."""
        if QMessageBox.question(self, "Clear recently opened",
                                "Clear the list of recently opened files?\n\nThe files themselves aren't deleted.") == QMessageBox.Yes:
            self.settings.setValue("recent", [])
            self.recent_panel.refresh()

    def toggle_done(self, path):
        done = not is_done(self.settings, path)
        set_done(self.settings, path, done)
        anim.check_toggled(path, done)      # the rebuilt row draws the check mark appearing / fading
        self._refresh_timer.start()       # after the click that asked for it has finished

    def forget_recent(self, path):
        self.settings.setValue("recent", [p for p in (self.settings.value("recent", []) or []) if p != path])
        self.recent_panel.refresh()

    def open_file_dialog(self):
        start = self.settings.value("import_dir", os.path.expanduser("~"))
        path, _ = QFileDialog.getOpenFileName(self, "Open a file", start, dialog_filter())
        if path:
            self.settings.setValue("import_dir", os.path.dirname(path))
            self.openRequested.emit(path)

    # ------------------------------------------------------------------ files

    def rename_file(self, path):
        """Rename the file on disk (keeping its extension) and carry everything that refers to it over."""
        if not os.path.exists(path):
            QMessageBox.warning(self, "Rename file", f"Couldn't find\n{path}")
            return
        name, ok = QInputDialog.getText(self, "Rename file", "New name:", text=display_name(path))
        ext = os.path.splitext(path)[1]
        name = name.strip() if ok else ""
        if name.lower().endswith(ext.lower()) and ext:
            name = name[:-len(ext)].strip()
        if not name or name == display_name(path):
            return
        if "/" in name:
            QMessageBox.warning(self, "Rename file", "A file name can't contain “/”.")
            return
        new = os.path.join(os.path.dirname(path), name + ext)
        if os.path.exists(new):
            QMessageBox.warning(self, "Rename file", f"There's already a file called “{name}{ext}” there.")
            return
        try:
            os.rename(path, new)
        except OSError as exc:
            QMessageBox.warning(self, "Rename file", f"Couldn't rename the file:\n{exc}")
            return
        self._carry_over([(path, new, False)])
        self.store.rename_path(path, new)
        self.refresh()

    def _carry_over(self, changes):
        """Files were copied / renamed / deleted: move reading positions and recents along."""
        recent = list(self.settings.value("recent", []) or [])
        for old, new, copied in changes:
            old_key = f"docs/{doc_key(old)}"
            self.settings.beginGroup(old_key)
            state = {k: self.settings.value(k) for k in self.settings.childKeys()}
            self.settings.endGroup()
            if new is not None:
                for k, v in state.items():
                    self.settings.setValue(f"docs/{doc_key(new)}/{k}", v)
            if not copied:
                self.settings.remove(old_key)      # renamed or deleted: the old entry is gone
                self.thumbs.forget(old)
                recent = [new if p == old else p for p in recent if new is not None or p != old]
        self.settings.setValue("recent", recent)

    def _report_trash_failures(self):
        failed, self.store.trash_failures = self.store.trash_failures, []
        if failed:
            names = "\n".join(os.path.basename(p) for p in failed[:10])
            QMessageBox.warning(self, "Couldn't delete everything",
                                f"These couldn't be moved to the trash and were kept:\n\n{names}")
            self.refresh()

    # ------------------------------------------------------------------ folders

    def new_folder(self):
        color = FOLDER_COLORS[len(self.store.folders) % len(FOLDER_COLORS)]
        dlg = FolderDialog(self, "New folder", "", color, "")
        if dlg.exec():
            name, color, emoji = dlg.values()
            self.store.add_folder(name, color, emoji)

    def customize_folder(self, fid):
        folder = self.store.folder(fid)
        if folder is None:
            return
        dlg = FolderDialog(self, "Customize folder", folder["name"], folder["color"], folder.get("emoji", ""))
        if dlg.exec():
            name, color, emoji = dlg.values()
            self.store.update_folder(fid, name=name, color=color, emoji=emoji)

    def delete_folder(self, fid):
        folder = self.store.folder(fid)
        if folder is None:
            return
        n = len(self.store.files(folder))
        msg = f"Delete the folder “{folder['name']}”"
        msg += f" and its {n} file{'s' * (n != 1)}?" if n else "?"
        msg += f"\n\nThis moves {self.store.folder_dir(folder)} to the trash."
        if QMessageBox.question(self, "Delete folder", msg) == QMessageBox.Yes:
            self.store.delete_folder(fid)
            if self.planner.data["todos"].pop(fid, None) is not None:      # its to-do list goes with it
                self.planner.save()
            self._report_trash_failures()

    def add_files(self):
        if self.fid is None:
            return
        start = self.settings.value("import_dir", os.path.expanduser("~"))
        paths, _ = QFileDialog.getOpenFileNames(self, "Add files to this folder", start, dialog_filter())
        if paths:
            self.settings.setValue("import_dir", os.path.dirname(paths[0]))
            self.store.place_files(self.fid, sorted(paths, key=lambda p: natural_key(os.path.basename(p))))

    def import_folder(self):
        """Make a reed folder from a folder on disk; its sub-folders become groups."""
        start = self.settings.value("import_dir", os.path.expanduser("~"))
        root = QFileDialog.getExistingDirectory(self, "Import a folder of files", start)
        if root:
            self.settings.setValue("import_dir", root)
            self.import_path(root)

    def import_path(self, root):
        groups = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted((d for d in dirnames if not d.startswith(".")), key=natural_key)
            found = sorted((f for f in filenames if not f.startswith(".") and is_supported(f)), key=natural_key)
            if found:
                rel = os.path.relpath(dirpath, root)
                groups.append(("" if rel == "." else rel.replace(os.sep, " › "),
                               [os.path.join(dirpath, f) for f in found]))
        if not groups:
            QMessageBox.information(self, "Import folder", "No supported files found in that folder.")
            return
        color = FOLDER_COLORS[len(self.store.folders) % len(FOLDER_COLORS)]
        QApplication.setOverrideCursor(Qt.WaitCursor)      # copying can take a moment
        try:
            fid = self.store.add_folder(os.path.basename(root.rstrip(os.sep)) or root, color, "")["id"]
            for title, paths in groups:
                if title:
                    gi = self.store.add_group(fid, 0, title)
                    self.store.place_files(fid, paths, 0, gi)
                else:
                    self.store.place_files(fid, paths, 0, 0, 0)
        finally:
            QApplication.restoreOverrideCursor()
        self.open_folder(fid)

    # ------------------------------------------------------------------ settings

    def _pair_tablet(self):
        from reed.syncbridge import PairDialog
        PairDialog(self).exec()

    def _settings_menu(self):
        menu = Menu(self)
        menu.addAction("Sync with a tablet…").triggered.connect(self._pair_tablet)
        menu.addSeparator()
        anim = menu.addAction("Animate opening and closing files")
        anim.setCheckable(True)
        anim.setChecked(self.settings.value("animations", True, type=bool))
        anim.toggled.connect(lambda on: self.settings.setValue("animations", on))
        menu.addSeparator()
        menu.addAction("Background picture…").triggered.connect(self._choose_picture)
        plain = menu.addAction("No picture (plain paper)")
        plain.triggered.connect(self._remove_picture)
        menu.aboutToShow.connect(lambda: plain.setEnabled(os.path.exists(background_path())))
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(12, 6, 12, 8)
        lay.addWidget(QLabel("Panel transparency", objectName="dim"))
        slider = QSlider(Qt.Horizontal)
        slider.setRange(0, 70)                 # how see-through bars, panels, columns and menus are (%)
        slider.setValue(round((1 - theme.panel_opacity) * 100))
        slider.setMinimumWidth(200)
        slider.setToolTip("How much of the background picture shows through the panels")
        slider.valueChanged.connect(lambda v: self.panelTransparencyChanged.emit(v / 100))
        lay.addWidget(slider)
        wa = QWidgetAction(menu)
        wa.setDefaultWidget(box)
        menu.addAction(wa)
        return menu

    def _choose_picture(self):
        kinds = " ".join(f"*.{bytes(f).decode()}" for f in QImageReader.supportedImageFormats())
        path, _ = QFileDialog.getOpenFileName(self, "Background picture", os.path.expanduser("~/Pictures"),
                                              f"Pictures ({kinds})")
        if not path:
            return
        if QImageReader(path).read().isNull():
            QMessageBox.warning(self, "Background picture", f"“{os.path.basename(path)}” couldn't be opened as a picture.")
            return
        os.makedirs(os.path.dirname(background_path()), exist_ok=True)
        shutil.copyfile(path, background_path())
        self.pictureChanged.emit()

    def _remove_picture(self):
        if os.path.exists(background_path()):
            os.remove(background_path())
        self.pictureChanged.emit()

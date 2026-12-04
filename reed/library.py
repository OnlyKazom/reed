"""The library: reed's own folders (independent of the file system) plus recently opened files."""
import os
import re

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QRectF, Qt, QTimer, QUrl, QVariantAnimation, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFontMetrics, QKeySequence, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QApplication, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QMessageBox,
                               QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

from reed import anim, icons, outline, theme
from reed.frames import Menu, paint_box
from reed.board import CHECK_W, HOVER, InAppDrag, _Draggable, paint_check
from reed.formats import dialog_filter, display_name, is_supported
from reed.folderstyle import paint_folder
from reed.reader import doc_key, is_done, set_done
from reed.starmap import StarMap
from reed.store import FOLDER_COLORS, Store
from reed.thumbs import Thumbnails, paint_thumb


THUMB_W = 34


def natural_key(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


class DragHost:
    """Mixin: lists whose rows can be dragged out (onto a star or into a box)."""

    def start_drag(self, widget, payload, hotspot, actions=Qt.MoveAction):
        InAppDrag(self, widget, payload, hotspot, actions)


# ---------------------------------------------------------------------- recently opened

class RecentRow(_Draggable):
    def __init__(self, panel, path, folders):
        super().__init__(panel)
        self.path, self.folders = path, folders
        self.done = is_done(panel.view.settings, path)
        self.setFixedHeight(54)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(path + "\n\nDrag onto a star or into a box to add it there.")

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
            p.setBrush(HOVER)
            p.drawRoundedRect(r, 10, 10)
        thumb = QRectF(8, (r.height() - 44) / 2, THUMB_W, 44)
        paint_thumb(p, thumb, self.board.view.thumbs.get(self.path))
        x = thumb.right() + 10
        w = r.width() - x - CHECK_W - 4
        if paint_check(p, QRectF(r.width() - CHECK_W - 4, 0, CHECK_W, r.height()), self.done, self.underMouse(), self.path):
            QTimer.singleShot(16, self.update)
        fm = QFontMetrics(self.font())
        outline.text(p, QRectF(x, 8, w, 20), Qt.AlignLeft | Qt.AlignVCenter,
                     fm.elidedText(display_name(self.path), Qt.ElideRight, int(w)))
        bits = []
        if self.folders:
            bits.append(" · ".join(self.folders))
        outline.text(p, QRectF(x, 27, w, 20), Qt.AlignLeft | Qt.AlignVCenter,
                     fm.elidedText("  ·  ".join(bits) or "not in a folder", Qt.ElideRight, int(w)), theme.TEXT_DIM)


class RecentPanel(DragHost, QFrame):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        view.thumbs.ready.connect(self._thumb_ready)

        title = QLabel("Recently opened", objectName="panelTitle")
        hint = QLabel("Drag a file onto a star to file it", objectName="dim")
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
        paint_box(QPainter(self), QRectF(self.rect()))

    def enterEvent(self, event):
        self.view.recent_edge.stay()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.view.recent_edge.leave_soon()
        super().leaveEvent(event)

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


class RecentEdge(QWidget):
    """The little arrow on the window's right edge. Point at it: Recently opened slides in (and away again once
    you move off it). Click it: the list stays (pinned, remembered); click again: it goes."""
    W, H = 26, 96
    PANEL_W = 330
    TOP = 76                    # (below the sync star)

    def __init__(self, view):
        super().__init__(view)
        self.view, self.panel = view, view.recent_panel
        self.pinned = view.settings.value("recent_pinned", False, type=bool)
        self.shown = 0.0                            # 0 = away, 1 = in
        self.setFixedSize(self.W, self.H)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Recently opened  ·  click to keep it open")
        self._away = QTimer(self, singleShot=True, interval=350)
        self._away.timeout.connect(self._maybe_away)
        self._anim = None
        self._slide(1.0 if self.pinned else 0.0, animate=False)

    def place(self):
        v = self.view
        self.move(v.width() - self.W, (v.height() - self.H) // 2)
        x = v.width() - self.W - round(self.PANEL_W * self.shown)
        self.panel.setGeometry(x, self.TOP, self.PANEL_W, max(150, v.height() - self.TOP - 14))
        v.map.right_inset = self.PANEL_W if self.pinned else 0

    def _slide(self, to, animate=True):
        if self._anim is not None:
            self._anim.stop()
            self._anim = None
        if to > 0:
            self.panel.show()
            self.panel.raise_()
            self.raise_()
        if not animate or not self.view.settings.value("animations", True, type=bool) or not self.isVisible():
            self._set_shown(to)
            return
        a = QVariantAnimation(self, startValue=self.shown, endValue=float(to), duration=240 if to else 200)
        a.setEasingCurve(QEasingCurve.OutCubic if to else QEasingCurve.InCubic)
        a.valueChanged.connect(self._set_shown)
        self._anim = a
        a.start()

    def _set_shown(self, v):
        self.shown = v
        self.place()
        self.update()
        if v == 0:
            self.panel.hide()

    def show_list(self):
        self._away.stop()
        if self.shown < 1 and (self._anim is None or self._anim.endValue() != 1.0):
            self._slide(1.0)

    def stay(self):
        self._away.stop()

    def leave_soon(self):
        if not self.pinned:
            self._away.start()

    def _maybe_away(self):
        if self.pinned or self.panel.underMouse() or self.underMouse():
            return
        if getattr(self.panel, "_dragging", False) or QApplication.activePopupWidget() or QApplication.activeModalWidget():
            self._away.start()                      # a drag, menu or question from the list: wait for it
            return
        self._slide(0.0)

    def set_pinned(self, pinned):
        self.pinned = pinned
        self.view.settings.setValue("recent_pinned", pinned)
        self._slide(1.0 if pinned else 0.0)

    def enterEvent(self, event):
        self.show_list()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.leave_soon()
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.set_pinned(not self.pinned)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 22))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(3, 0, -3, 0), 9, 9)
        cx, cy, d = self.W / 2, self.H / 2, 5.0
        k = 1 if self.shown > 0.5 else -1           # ‹ while it's away (it comes from here), › while it's in
        path = QPainterPath(QPointF(cx - k * d / 2, cy - d * 1.6))
        path.lineTo(cx + k * d / 2, cy)
        path.lineTo(cx - k * d / 2, cy + d * 1.6)
        outline.line(p, path, 1.8)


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
            p.setBrush(HOVER)
            p.drawRoundedRect(r, 10, 10)
        icon = QRectF(10, 6, 42, r.height() - 12)
        if self.kind == "folder":
            paint_folder(p, icon, self.folder["color"], self.folder.get("emoji", ""))
        else:
            paint_thumb(p, icon.adjusted(4, 0, -4, 0), self.board.view.thumbs.get(self.path))
        x = icon.right() + 14
        w = r.width() - x - 10
        fm = QFontMetrics(self.font())
        outline.text(p, QRectF(x, 8, w, 20), Qt.AlignLeft | Qt.AlignVCenter, fm.elidedText(self.title, Qt.ElideRight, int(w)))
        outline.text(p, QRectF(x, 27, w, 20), Qt.AlignLeft | Qt.AlignVCenter,
                     fm.elidedText(self.subtitle, Qt.ElideRight, int(w)), theme.TEXT_DIM)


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

class WindowButton(QAbstractButton):
    """Minimise, full screen or close, top right of the library: a thin white sign that gets a soft round glow
    under the pointer (a red one for close)."""
    SIZE = 34

    def __init__(self, kind, tip, slot, parent):
        super().__init__(parent)
        self.kind = kind
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setToolTip(tip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAttribute(Qt.WA_Hover)
        self.clicked.connect(slot)

    def event(self, event):
        if event.type() in (QEvent.HoverEnter, QEvent.HoverLeave):
            self.update()
        return super().event(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        hover = self.underMouse()
        if hover:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(200, 70, 62, 200 if self.isDown() else 160) if self.kind == "close"
                       else QColor(255, 255, 255, 46 if self.isDown() else 26))
            p.drawEllipse(c, self.SIZE / 2 - 1, self.SIZE / 2 - 1)
        p.setPen(QPen(QColor(255, 255, 255, 255 if hover else 205), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        a = 5.5                                     # half the sign's size
        if self.kind == "minimize":
            p.drawLine(c + QPointF(-a, 0), c + QPointF(a, 0))
        elif self.kind == "close":
            p.drawLine(c + QPointF(-a, -a), c + QPointF(a, a))
            p.drawLine(c + QPointF(a, -a), c + QPointF(-a, a))
        else:                                       # four corners: pointing out, or in when already full screen
            k, inward = 3.0, self.window().isFullScreen()
            for sx in (-1, 1):
                for sy in (-1, 1):
                    if inward:                      # the bend near the middle, its arms going out
                        v = c + QPointF(sx * (a - k), sy * (a - k))
                        arms = (QPointF(sx * k, 0), QPointF(0, sy * k))
                    else:                           # the bend at the corner, its arms going in
                        v = c + QPointF(sx * a, sy * a)
                        arms = (QPointF(-sx * k, 0), QPointF(0, -sy * k))
                    p.drawPolyline([v + arms[0], v, v + arms[1]])


class LibraryView(QWidget):
    openRequested = Signal(str)
    helpRequested = Signal()

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setProperty("night", True)          # (night-look fields, buttons and scrollbars inside: theme, outline)
        self.settings = settings
        self.store = Store()
        self.thumbs = Thumbnails(self)
        self.setFocusPolicy(Qt.StrongFocus)
        self._refresh_timer = QTimer(self, singleShot=True, interval=0)
        self._refresh_timer.timeout.connect(self.refresh)
        self.store.changed.connect(self._refresh_timer.start)
        self.store.pathsChanged.connect(self._carry_over)

        # the map fills the library; on it float the sync star (top right), the search field (top, while you
        # search: Ctrl+F or /) and the arrow on the right edge for Recently opened
        self.map = StarMap(self)
        self.results = SearchResults(self)
        self.results_scroll = QScrollArea()
        self.results_scroll.setWidget(self.results)
        self.results_scroll.setWidgetResizable(True)
        self.results_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.results_scroll.viewport().setAutoFillBackground(False)
        self.results_scroll.setViewportMargins(0, 70, 0, 0)          # (room for the search field above)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.map)
        self.pages.addWidget(self.results_scroll)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.pages)

        from reed.syncbridge import SyncButton
        self.sync_btn = SyncButton(self)
        w = self.window
        self.win_buttons = [WindowButton("minimize", "Minimize", lambda: w().showMinimized(), self),
                            WindowButton("fullscreen", "Full screen  (F11)", lambda: w().toggle_fullscreen(), self),
                            WindowButton("close", "Close reed", lambda: w().close(), self)]
        self.search = QLineEdit(self, placeholderText="Search your library…", clearButtonEnabled=True)
        self.search.setFixedWidth(420)
        self.search.addAction(icons.icon("search", theme.TEXT_DIM.name()), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(lambda _: self._search_timer.start())
        self.search.installEventFilter(self)
        self.search.hide()
        self._search_timer = QTimer(self, singleShot=True, interval=120)
        self._search_timer.timeout.connect(self._run_search)
        self.recent_panel = RecentPanel(self)
        self.recent_edge = RecentEdge(self)

        self._make_shortcuts()
        self.store.sync()            # migrate old link-only folders, pick up files added by hand
        self.go_home()

    def _make_shortcuts(self):
        def add(keys, slot):
            a = QAction(self)
            a.setShortcuts([QKeySequence(k) for k in keys])
            a.setShortcutContext(Qt.WidgetWithChildrenShortcut)
            a.triggered.connect(slot)
            self.addAction(a)

        add(["Ctrl+O"], self.open_file_dialog)
        add(["Ctrl+Shift+N"], self.new_folder)
        add(["F5"], self.refresh)
        add(["Ctrl+F", "/"], self.focus_search)

    def focus_search(self):
        self.search.show()
        self.search.raise_()
        self.search.setFocus()
        self.search.selectAll()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        x, mid = self.width() - 12, 34                  # top right: the window buttons, then the sync star
        for b in reversed(self.win_buttons):
            x -= b.width()
            b.move(x, mid - b.height() // 2)
            b.update()                                  # (full screen's sign follows the window)
            x -= 4
        self.sync_btn.move(x - self.sync_btn.width() + 8, mid - self.sync_btn.height() // 2)
        self.search.move((self.width() - self.search.width()) // 2, 18)
        self.recent_edge.place()

    def eventFilter(self, obj, event):
        if obj is self.search and event.type() == QEvent.FocusOut and not self.search.text():
            self.search.hide()                      # nothing typed: it goes again
        if obj is self.search and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Escape:
                self.search.clear()
                self.search.hide()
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
        if query:
            self.results.show_results(query)
            self.results_scroll.verticalScrollBar().setValue(0)
            self.pages.setCurrentWidget(self.results_scroll)
        else:
            self.pages.setCurrentWidget(self.map)

    # ------------------------------------------------------------------ navigation

    def open_folder(self, fid):
        """Show a folder: back to the map, its star open and in view."""
        self.store.sync()
        if self.store.folder(fid) is None:
            return
        self.search.clear()
        self.go_home()
        self.map.center_on(fid)
        self.map.open_star(fid)

    def go_home(self):
        self.store.sync()
        self.map.refresh()
        self._run_search()
        self.recent_panel.refresh()
        self.setFocus()

    def refresh(self):
        self.store.sync()
        self.map.refresh()
        self._run_search()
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
        self.map.add_star()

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
            self._report_trash_failures()

    def add_files(self, fid):
        start = self.settings.value("import_dir", os.path.expanduser("~"))
        paths, _ = QFileDialog.getOpenFileNames(self, "Add files to this folder", start, dialog_filter())
        if paths:
            self.settings.setValue("import_dir", os.path.dirname(paths[0]))
            self.store.place_files(fid, sorted(paths, key=lambda p: natural_key(os.path.basename(p))))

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

    def _sync_settings(self):
        self.sync_btn.open_settings()

    def _settings_menu(self, parent=None):
        menu = Menu(parent or self)
        menu.setTitle("Settings")
        menu.addAction("Sync…").triggered.connect(self._sync_settings)
        menu.addSeparator()
        anim = menu.addAction("Animate opening and closing files")
        anim.setCheckable(True)
        anim.setChecked(self.settings.value("animations", True, type=bool))
        anim.toggled.connect(lambda on: self.settings.setValue("animations", on))
        menu.addSeparator()
        menu.addAction("Keyboard shortcuts  (F1)").triggered.connect(self.helpRequested.emit)
        return menu

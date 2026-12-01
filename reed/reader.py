"""Distraction-free reader: just the pages, with all controls folded behind one small button."""
import hashlib
import time
import os

from PySide6.QtCore import (QEasingCurve, QEvent, QModelIndex, QObject, QPersistentModelIndex, QPropertyAnimation,
                            QRect, QRectF, QSize, Qt, QVariantAnimation, Signal)
from PySide6.QtGui import QAction, QColor, QCursor, QIntValidator, QKeySequence, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QHeaderView,
                               QInputDialog, QLabel, QLineEdit,
                               QScrollBar, QToolButton, QTreeWidget, QTreeWidgetItem, QTreeWidgetItemIterator, QVBoxLayout, QWidget)

from reed import icons, theme
from reed.frames import Frame, FrameButton
from reed.formats import default_fit, display_name
from reed.pdfcanvas import PdfCanvas
from reed.renderclient import RenderClient

PAD = 12          # distance of floating panels from the window edge
BAR_H = 50
TOC_W = 320       # contents panel width until you drag its edge
TOC_MIN_W = 220


def doc_key(path: str) -> str:
    return hashlib.sha1(os.path.abspath(path).encode()).hexdigest()[:16]


def is_done(settings, path: str) -> bool:
    """Has the file been marked with a check mark? (Kept with its reading position, so it moves along on renames.)"""
    return settings.value(f"docs/{doc_key(path)}/done", False, type=bool)


def now_ms() -> int:
    return int(time.time() * 1000)


def set_done(settings, path: str, done: bool):
    """Tick or untick. Both are kept with the time, so syncing knows which change was the latest."""
    key = f"docs/{doc_key(path)}"
    settings.setValue(f"{key}/done", bool(done))
    settings.setValue(f"{key}/done_t", now_ms())


def _button(name, tip, slot=None, checkable=False, color=None):
    b = QToolButton()
    b.setIcon(icons.icon(name, color or "#e6e8f0"))
    b.setIconSize(QSize(19, 19))
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    if slot:
        (b.toggled if checkable else b.clicked).connect(slot)
    return b


def _separator():
    s = QFrame()
    s.setFixedSize(1, 22)
    s.setStyleSheet(f"background: {theme.BORDER};")
    return s


class Panel(Frame):
    """Rounded translucent floating panel that fades in and out — and, with slide, also glides in
    from the left (the contents panel)."""

    def __init__(self, parent, slide: int = 0):
        super().__init__("panel", parent)
        self.slide = slide                       # how far it travels (px) while it fades in
        self._home = None                        # where it rests when fully shown
        self._shown = 1.0
        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(1.0)
        self.setGraphicsEffect(self._effect)
        self._anim = QVariantAnimation(self)
        self._anim.valueChanged.connect(self._step)
        self._anim.finished.connect(self._done)
        self._target = True
        self.hide()

    def setGeometry(self, *args):
        r = QRect(*args) if len(args) == 4 else QRect(args[0])
        self._home = r
        super().setGeometry(self._placed())

    def _placed(self):
        r = QRect(self._home)
        if self.slide:
            r.translate(-round(self.slide * (1 - self._shown)), 0)
        return r

    def _step(self, v):
        self._shown = v
        self._effect.setOpacity(v)
        if self.slide and self._home is not None:
            self.move(self._placed().topLeft())

    def fade(self, show: bool):
        if show == self._target and (self.isVisible() == show):
            return
        self._target = show
        self._anim.stop()
        start = self._shown if self.isVisible() else 0.0        # (asked before show() makes it visible)
        if show:
            self._step(start)
            self.show()
            self.raise_()
        self._anim.setStartValue(start)
        self._anim.setEndValue(1.0 if show else 0.0)
        self._anim.setDuration(200 if show else 140)
        self._anim.setEasingCurve(QEasingCurve.OutCubic if show else QEasingCurve.InCubic)
        self._anim.start()

    def _done(self):
        if not self._target:
            self.hide()


class ContentsTree(QTreeWidget):
    """The contents list. Hovering lights up the whole row, arrow and title alike, as one
    rounded band (Qt's own styling paints the arrow and the title separately)."""

    def __init__(self):
        super().__init__()
        self._hover = QPersistentModelIndex()
        self.setSelectionMode(QAbstractItemView.NoSelection)     # a click goes to the chapter; nothing stays selected
        self.viewport().setMouseTracking(True)
        self.verticalScrollBar().valueChanged.connect(self._update_hover)

    def _update_hover(self, *_):
        pos = self.viewport().mapFromGlobal(QCursor.pos())
        idx = self.indexAt(pos) if self.viewport().rect().contains(pos) else QModelIndex()
        if QModelIndex(self._hover) != idx:
            self._hover = QPersistentModelIndex(idx)
            self.viewport().update()

    def viewportEvent(self, event):
        if event.type() in (QEvent.MouseMove, QEvent.Leave, QEvent.Enter):
            self._update_hover()
        return super().viewportEvent(event)

    def drawRow(self, painter, option, index):
        if self._hover.isValid() and QModelIndex(self._hover) == index:
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.secondary(0.22))
            painter.drawRoundedRect(QRectF(option.rect).adjusted(2, 1, -2, -1), 7, 7)
            painter.restore()
        super().drawRow(painter, option, index)


class _EdgeGrip(QWidget):
    """A strip on a panel's right edge: drag it to make the panel wider or narrower."""

    def __init__(self, panel, on_drag, on_done):
        super().__init__(panel)
        self.on_drag, self.on_done = on_drag, on_done
        self._start = None
        self.setCursor(Qt.SizeHorCursor)
        self.setToolTip("Drag to change the width")
        self.setAttribute(Qt.WA_Hover)

    def place(self):
        p = self.parentWidget()
        self.setGeometry(p.width() - 10, 14, 10, max(p.height() - 28, 10))

    def mousePressEvent(self, event):
        self._start = (event.globalPosition().x(), self.parentWidget().width())

    def mouseMoveEvent(self, event):
        if self._start is not None:
            self.on_drag(round(self._start[1] + event.globalPosition().x() - self._start[0]))

    def mouseReleaseEvent(self, event):
        if self._start is not None:
            self._start = None
            self.on_done()
            self.update()

    def event(self, event):
        if event.type() in (QEvent.HoverEnter, QEvent.HoverLeave):
            self.update()
        return super().event(event)

    def paintEvent(self, event):
        if not (self.underMouse() or self._start is not None):
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(theme.secondary(0.9))
        h = min(56, self.height())
        p.drawRoundedRect(QRectF(self.width() / 2 - 2, (self.height() - h) / 2, 4, h), 2, 2)


class _PressWatcher(QObject):
    """Reports mouse presses anywhere in the app. Installed only while a popup panel is open,
    so it costs nothing the rest of the time. It never swallows the press."""

    def __init__(self, callback, parent=None):
        super().__init__(parent)
        self.callback = callback

    def eventFilter(self, obj, event):
        if event.type() == QEvent.MouseButtonPress and isinstance(obj, QWidget):
            self.callback(obj)
        return False


class ReaderView(QWidget):
    backRequested = Signal()
    helpRequested = Signal()

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.path = None
        self.ui_visible = False
        self._find_open = False
        self._watching = False
        self._watcher = _PressWatcher(self._on_press_anywhere, self)

        self.client = RenderClient(self)          # the background process that does the PDF work
        self.canvas = PdfCanvas(self.client, self)
        self.canvas.searchFinished.connect(self._search_done)
        self.canvas.searchProgress.connect(self._search_progress)
        self.canvas.pageChanged.connect(self._on_page)
        self.canvas.zoomChanged.connect(self._on_zoom)
        self.canvas.set_night(settings.value("night", False, type=bool))

        # --- the only thing visible while reading
        self.menu_btn = FrameButton(self, objectName="menuButton")
        self.menu_btn.setIcon(icons.icon("menu", "#c9cdd8"))
        self.menu_btn.setIconSize(QSize(18, 18))
        self.menu_btn.setFixedSize(38, 38)
        self.menu_btn.setCheckable(True)
        self.menu_btn.setCursor(Qt.PointingHandCursor)
        self.menu_btn.setFocusPolicy(Qt.NoFocus)
        self.menu_btn.setToolTip("Show controls  (Ctrl+M)")
        self.menu_btn.toggled.connect(self.set_ui_visible)
        self._btn_effect = QGraphicsOpacityEffect(self.menu_btn)
        self._btn_effect.setOpacity(0.45)
        self.menu_btn.setGraphicsEffect(self._btn_effect)

        # --- top toolbar
        self.bar = Panel(self)
        self.title = QLabel(objectName="docTitle")
        self.page_field = QLineEdit(objectName="pageField", alignment=Qt.AlignCenter)
        self.page_field.setFixedWidth(52)
        self.page_field.setValidator(QIntValidator(1, 1_000_000))
        self.page_field.returnPressed.connect(self._page_entered)
        self.page_total = QLabel(objectName="dim")
        self.zoom_label = QToolButton()
        self.zoom_label.setToolTip("Fit width  (Ctrl+0)")
        self.zoom_label.setFocusPolicy(Qt.NoFocus)
        self.zoom_label.setCursor(Qt.PointingHandCursor)
        self.zoom_label.setFixedWidth(58)
        self.zoom_label.clicked.connect(lambda: self.canvas.set_fit("width"))
        self.toc_btn = _button("toc", "Contents  (C)", self._toc_toggled, checkable=True)
        self.night_btn = _button("moon", "Night pages  (Ctrl+I)", self.set_night, checkable=True)
        self.night_btn.setChecked(self.canvas.night)
        self.black = settings.value("black_bg", False, type=bool)
        self.black_btn = _button("contrast", "Black background  (B)", self.set_black, checkable=True)
        self.black_btn.setChecked(self.black)

        lay = QHBoxLayout(self.bar)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(2)
        lay.addWidget(_button("back", "Back to library  (Esc / mouse back)", self.backRequested.emit))
        lay.addWidget(self.title, 1)
        lay.addWidget(self.page_field)
        lay.addWidget(self.page_total)
        lay.addSpacing(8)
        lay.addWidget(_separator())
        lay.addWidget(_button("zoom-out", "Zoom out  (Ctrl+−)", lambda: self.canvas.zoom_by(1 / 1.15)))
        lay.addWidget(self.zoom_label)
        lay.addWidget(_button("zoom-in", "Zoom in  (Ctrl++)", lambda: self.canvas.zoom_by(1.15)))
        lay.addWidget(_separator())
        lay.addWidget(self.toc_btn)
        self.find_btn = _button("search", "Find  (Ctrl+F)", self.show_find)
        lay.addWidget(self.find_btn)
        lay.addWidget(self.night_btn)
        lay.addWidget(self.black_btn)
        lay.addWidget(_button("fullscreen", "Full screen  (F11)", lambda: self.window().toggle_fullscreen()))
        lay.addWidget(_button("help", "Keyboard shortcuts  (F1)", self.helpRequested.emit))

        # --- table of contents
        self.toc_panel = Panel(self, slide=56)                    # glides in from the left
        self.toc = ContentsTree()
        self.toc.setHeaderHidden(True)
        self.toc.setColumnCount(2)                                 # title · page number
        self.toc.header().setStretchLastSection(False)
        self.toc.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.toc.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.toc.setIndentation(18)
        self.toc.setFocusPolicy(Qt.NoFocus)
        self.toc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.toc.itemClicked.connect(self._toc_clicked)           # left click: go there (right click: see eventFilter)
        tl = QVBoxLayout(self.toc_panel)
        tl.setContentsMargins(8, 10, 4, 8)
        heading = QLabel("Contents", objectName="dim")
        heading.setContentsMargins(6, 0, 0, 4)
        tl.addWidget(heading)
        tl.addWidget(self.toc)
        self.toc_width = int(settings.value("toc_width", TOC_W))
        self.toc_grip = _EdgeGrip(self.toc_panel, self._set_toc_width,
                                  lambda: self.settings.setValue("toc_width", self.toc_width))

        # --- overlay scrollbar, mirrors the canvas
        self.scroll_panel = Panel(self)
        self.scroll_panel.frame_kind = None           # just the scrollbar, no panel behind it
        self.scrollbar = QScrollBar(Qt.Vertical, self.scroll_panel)
        self.scrollbar.setCursor(Qt.PointingHandCursor)
        sl = QVBoxLayout(self.scroll_panel)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(self.scrollbar)
        vsb = self.canvas.verticalScrollBar()
        vsb.rangeChanged.connect(self.scrollbar.setRange)
        vsb.valueChanged.connect(self.scrollbar.setValue)
        self.scrollbar.valueChanged.connect(vsb.setValue)
        self.scrollbar.rangeChanged.connect(lambda *_: self.scrollbar.setPageStep(vsb.pageStep()))

        # --- find bar (independent of the menu so search never forces the toolbar open)
        self.find_panel = Panel(self)
        self.find_field = QLineEdit(placeholderText="Find in document")
        self.find_field.setFixedWidth(220)
        self.find_field.returnPressed.connect(lambda: self.find(forward=True))
        self.find_field.textChanged.connect(lambda _: self.find_status.setText(""))
        self.find_status = QLabel(objectName="dim")
        fl = QHBoxLayout(self.find_panel)
        fl.setContentsMargins(8, 6, 6, 6)
        fl.setSpacing(2)
        fl.addWidget(self.find_field)
        fl.addWidget(self.find_status)
        fl.addWidget(_button("up", "Previous  (Shift+Enter)", lambda: self.find(forward=False)))
        fl.addWidget(_button("down", "Next  (Enter)", lambda: self.find(forward=True)))
        fl.addWidget(_button("close", "Close  (Esc)", lambda: self.hide_find()))

        for w in (self.menu_btn, self.page_field, self.find_field, self.toc.viewport()):
            w.installEventFilter(self)
        self._make_shortcuts()

    # ------------------------------------------------------------------ layout

    def resizeEvent(self, event):
        w, h = self.width(), self.height()
        self.canvas.setGeometry(self.rect())
        self.menu_btn.move(PAD + 2, PAD + 6)
        left = PAD + 2 + 38 + 10
        self.bar.setGeometry(left, PAD, max(w - left - PAD, 200), BAR_H)
        below = PAD + BAR_H + 10
        self.toc_panel.setGeometry(PAD, below, self._toc_panel_width(), max(h - below - PAD, 100))
        self.toc_grip.place()
        self.scroll_panel.setGeometry(w - 16, below, 12, max(h - below - PAD, 100))
        self._place_find()

    def _toc_panel_width(self):
        return max(min(self.toc_width, round(self.width() * 0.7)), min(TOC_MIN_W, self.width() // 2))

    def _set_toc_width(self, width):
        self.toc_width = max(TOC_MIN_W, min(width, round(self.width() * 0.7)))
        self.toc_panel.resize(self._toc_panel_width(), self.toc_panel.height())
        self.toc_grip.place()

    def _place_find(self):
        self.find_panel.adjustSize()
        y = PAD + BAR_H + 10 if self.ui_visible else PAD
        self.find_panel.move(self.width() - self.find_panel.width() - PAD - (16 if self.ui_visible else 0), y)

    def eventFilter(self, obj, event):
        if obj is self.toc.viewport() and event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick) \
                and event.button() == Qt.RightButton:
            return self._toc_right_clicked(event.position().toPoint())
        if obj is self.toc.viewport() and event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            # a left click on a chapter's fold arrow goes there too (folding is the right button's job)
            pos = event.position().toPoint()
            item = self.toc.itemAt(pos)
            if item is not None and pos.x() < self.toc.visualItemRect(item).left():
                self._toc_clicked(item, 0)
                return True
        if obj is self.menu_btn:
            if event.type() == QEvent.Enter:
                self._btn_effect.setOpacity(1.0)
            elif event.type() == QEvent.Leave:
                self._btn_effect.setOpacity(1.0 if self.ui_visible else 0.45)
        elif event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape and obj in (self.page_field,
                                                                                            self.find_field):
            if obj is self.find_field:
                self.hide_find()
            else:
                self._on_page(self.canvas.current_page())
                self.canvas.setFocus()
            return True
        elif obj is self.find_field and event.type() == QEvent.KeyPress and \
                event.key() in (Qt.Key_Return, Qt.Key_Enter) and event.modifiers() & Qt.ShiftModifier:
            self.find(forward=False)
            return True
        return super().eventFilter(obj, event)

    # ------------------------------------------------------------------ overlay UI

    def set_ui_visible(self, visible: bool):
        self.ui_visible = visible
        if self.menu_btn.isChecked() != visible:
            self.menu_btn.setChecked(visible)
            return          # toggled signal re-enters
        self.menu_btn.setToolTip(("Hide" if visible else "Show") + " controls  (Ctrl+M)")
        self._btn_effect.setOpacity(1.0 if visible or self.menu_btn.underMouse() else 0.45)
        self.bar.fade(visible)
        self.scroll_panel.fade(visible and self.canvas.verticalScrollBar().maximum() > 0)
        self._place_find()
        if not visible and self.focusWidget() is self.page_field:
            self.canvas.setFocus()

    def toggle_ui(self):
        self.set_ui_visible(not self.ui_visible)

    def _toc_toggled(self, on):
        if on:
            self._reveal_current_chapter()
        self.toc_panel.fade(on and self.toc.topLevelItemCount() > 0)
        self._update_watch()

    def toggle_toc(self):
        if self.toc.topLevelItemCount():
            self.toc_btn.setChecked(not self.toc_btn.isChecked())

    def close_toc(self):
        if self.toc_btn.isChecked():
            self.toc_btn.setChecked(False)

    def copy_or_contents(self):
        """Ctrl+C copies selected text; with nothing selected it opens/closes the contents."""
        if self.canvas.has_selection():
            self.canvas.copy_selection()
        else:
            self.toggle_toc()

    def _reveal_current_chapter(self):
        """Contents open with every chapter folded and the main chapter you're reading in marked
        (unfold it and the sub-chapters you're in are marked too)."""
        self.toc.collapseAll()
        self.toc.clearSelection()
        page, current = self.canvas.current_page(), None
        it = QTreeWidgetItemIterator(self.toc)
        while it.value():
            p = it.value().data(0, Qt.UserRole)
            if p is not None and 0 <= p <= page:
                current = it.value()
            it += 1
        for old in getattr(self, "_toc_marked", ()):
            old.setData(0, Qt.FontRole, None)
            old.setData(0, Qt.ForegroundRole, None)
            old.setData(1, Qt.FontRole, None)
            old.setForeground(1, theme.TEXT_DIM)
        self._toc_marked = []
        if current is None:
            return
        font = self.toc.font()
        font.setBold(True)
        item = current
        while item is not None:            # mark the whole path: main chapter → … → where you are
            for col in (0, 1):
                item.setData(col, Qt.FontRole, font)
                item.setData(col, Qt.ForegroundRole, QColor(theme.SECONDARY))
            self._toc_marked.append(item)
            main, item = item, item.parent()
        self.toc.scrollToItem(main, QAbstractItemView.PositionAtCenter)

    def _toc_right_clicked(self, pos):
        item = self.toc.itemAt(pos)
        if item is not None and item.childCount():
            item.setExpanded(not item.isExpanded())
        return True

    def _toc_clicked(self, item, _col):
        page = item.data(0, Qt.UserRole)
        if page is not None and page >= 0:
            # to the heading itself: several sub-chapters can start on one page
            self.canvas.go_to_page(page, animate=False, y_pt=item.data(0, Qt.UserRole + 1))
        self.close_toc()
        self.canvas.setFocus()

    # ------------------------------------------------------------------ popups close when you click elsewhere

    def _update_watch(self):
        need = self.toc_btn.isChecked() or self._find_open
        app = QApplication.instance()
        if need and not self._watching:
            app.installEventFilter(self._watcher)
        elif not need and self._watching:
            app.removeEventFilter(self._watcher)
        self._watching = need

    @staticmethod
    def _inside(obj, *widgets):
        return any(w is obj or w.isAncestorOf(obj) for w in widgets)

    def _on_press_anywhere(self, obj):
        if not self.isVisible():
            return
        if self.toc_btn.isChecked() and not self._inside(obj, self.toc_panel, self.toc_btn):
            self.close_toc()
        if self._find_open and not self._inside(obj, self.find_panel, self.find_btn):
            self.hide_find(clear=False)       # the bar goes away; the highlighted matches stay until Esc

    def _fill_toc(self, toc):
        self.toc.clear()
        self._toc_marked = []
        stack = [(0, self.toc.invisibleRootItem())]
        nxt, y_nxt = -1, None
        resolved = []
        for level, title, page, y in reversed(toc):    # an entry without a page of its own goes where the
            if page > 0:                                # next one does (its first sub-chapter, usually)
                nxt, y_nxt = page, y
            resolved.append((level, title, nxt, y_nxt if page <= 0 else y))
        for level, title, page, y in reversed(resolved):
            while stack and stack[-1][0] >= level:
                stack.pop()
            parent = stack[-1][1] if stack else self.toc.invisibleRootItem()
            item = QTreeWidgetItem(parent, [title.strip() or "—", str(page) if page > 0 else ""])
            item.setData(0, Qt.UserRole, page - 1)
            item.setData(0, Qt.UserRole + 1, y)            # where the heading is on its page (points)
            item.setToolTip(0, f"{title}  —  page {page}")
            item.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            item.setForeground(1, theme.TEXT_DIM)
            stack.append((level, item))
        self.toc_btn.setEnabled(self.toc.topLevelItemCount() > 0)

    def set_black(self, on: bool):
        """Pure black behind the pages instead of the translucent backdrop; remembered across files."""
        if self.black_btn.isChecked() != on:
            self.black_btn.setChecked(on)
            return
        self.black = on
        self.settings.setValue("black_bg", on)
        self.update()

    def paintEvent(self, event):
        if self.black:
            QPainter(self).fillRect(self.rect(), Qt.black)

    def set_night(self, on: bool):
        if self.night_btn.isChecked() != on:
            self.night_btn.setChecked(on)
            return
        self.canvas.set_night(on)
        self.settings.setValue("night", on)

    def _on_page(self, page):
        if self.focusWidget() is not self.page_field:
            self.page_field.setText(str(page + 1))

    def _on_zoom(self, zoom):
        self.zoom_label.setText(f"{round(zoom * 100)}%")
        if self.ui_visible:
            self.scroll_panel.fade(self.canvas.verticalScrollBar().maximum() > 0)

    def _page_entered(self):
        text = self.page_field.text()
        if text:
            self.canvas.go_to_page(int(text) - 1)
        self.canvas.setFocus()

    def go_to_page_prompt(self):
        if not self.ui_visible:
            self.set_ui_visible(True)
        self.page_field.setFocus()
        self.page_field.selectAll()

    # ------------------------------------------------------------------ find

    def show_find(self):
        self._find_open = True
        self._update_watch()
        self._place_find()
        self.find_panel.fade(True)
        sel = self.canvas.selected_text().strip()
        if sel and "\n" not in sel and len(sel) < 80:
            self.find_field.setText(sel)
        self.find_field.setFocus()
        self.find_field.selectAll()

    def hide_find(self, clear=True):
        self._find_open = False
        self._update_watch()
        self.find_panel.fade(False)
        if clear:
            self.canvas.clear_search()
        self.canvas.setFocus()

    def find(self, forward=True):
        query = self.find_field.text().strip()
        if not query:
            return
        if not self._find_open:
            self.show_find()
        self.find_status.setText("Searching…")
        self._relayout_find()
        self.canvas.find(query, forward)

    def _search_progress(self, checked, total):
        self.find_status.setText(f"Searching… {round(100 * checked / max(total, 1))}%")
        self._relayout_find()

    def _search_done(self, found):
        self.find_status.setText("" if found else "No matches")
        self._relayout_find()

    def _relayout_find(self):
        self.find_panel.adjustSize()
        self._place_find()

    # ------------------------------------------------------------------ shortcuts

    def _make_shortcuts(self):
        def add(keys, slot):
            a = QAction(self)
            a.setShortcuts([QKeySequence(k) for k in keys])
            a.setShortcutContext(Qt.WidgetWithChildrenShortcut)
            a.triggered.connect(slot)
            self.addAction(a)

        add(["Ctrl+M", "M"], self.toggle_ui)
        add(["Backspace", "Alt+Left", "Ctrl+W"], self.backRequested.emit)
        add(["Ctrl+F", "/"], self.show_find)
        add(["F3"], lambda: self.find(True))
        add(["Shift+F3"], lambda: self.find(False))
        add(["Ctrl+G"], self.go_to_page_prompt)
        add(["Ctrl+=", "Ctrl++", "+"], lambda: self.canvas.zoom_by(1.15))
        add(["Ctrl+-", "-"], lambda: self.canvas.zoom_by(1 / 1.15))
        add(["Ctrl+0", "W"], lambda: self.canvas.set_fit("width"))
        add(["Ctrl+1"], lambda: self.canvas.set_zoom(self.logicalDpiX() / 72))
        add(["Ctrl+2", "P"], lambda: self.canvas.set_fit("page"))
        add(["C"], self.toggle_toc)
        add(["Ctrl+I", "N"], lambda: self.set_night(not self.canvas.night))
        add(["Ctrl+B", "B"], lambda: self.set_black(not self.black))
        add(["Ctrl+C"], self.copy_or_contents)
        add(["Ctrl+A"], self.canvas.select_page)
        add(["Ctrl+Home"], lambda: self.canvas.scroll_to(0))
        add(["Ctrl+End"], lambda: self.canvas.scroll_to(self.canvas.verticalScrollBar().maximum()))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            # peel back one layer at a time: find bar → contents → full screen → search highlights → selection
            # → controls → library
            if self._find_open:
                self.hide_find()
            elif self.toc_btn.isChecked():
                self.close_toc()
            elif self.window().isFullScreen():
                self.window().toggle_fullscreen()
            elif self.canvas.has_search():
                self.canvas.clear_search()
            elif self.canvas.has_selection():
                self.canvas.clear_selection()
            elif self.ui_visible:
                self.set_ui_visible(False)
            else:
                self.backRequested.emit()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------ document

    def open(self, path: str, render_path: str = None) -> bool:
        """Open path. For files that had to be converted first (slides), render_path is the PDF
        to draw; the title, reading position and everything else stay with the original path."""
        rp = render_path or path
        password = None
        while True:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                info = self.client.request({"op": "open", "path": rp, "password": password}, "opened")
            finally:
                QApplication.restoreOverrideCursor()
            if info is None:
                raise OSError(f"Opening {os.path.basename(path)} took too long.")
            if info["ok"]:
                break
            if not info["needs_pass"]:
                raise OSError(f"Couldn't open {os.path.basename(path)}:\n{info['error']}")
            password, ok = QInputDialog.getText(self, "Password required",
                                                f"“{os.path.basename(path)}” is protected.\nPassword:",
                                                QLineEdit.Password)
            if not ok:
                return False
        self.save_state()
        self.path = path
        self._fill_toc(info["toc"])
        self.title.setText(display_name(path) if render_path else (info["title"] or display_name(path)))
        self.canvas.open(rp, info, password)
        self.page_total.setText(f"/ {self.canvas.page_count}")
        self._restore_state()
        self._on_page(self.canvas.current_page())
        self.close_toc()
        self.hide_find()
        self.set_ui_visible(False)
        self.canvas.setFocus()
        return True

    def close_document(self):
        self.save_state()
        self.canvas.close()
        self.close_toc()
        self.hide_find()
        self.toc.clear()
        self._toc_marked = []
        self.find_panel.hide()
        self.path = None

    def save_state(self):
        if not self.path or not self.canvas.page_count:
            return
        page, frac = self.canvas.position()
        key = f"docs/{doc_key(self.path)}"
        if (page, round(frac, 3)) != getattr(self, "_restored", None):
            self.settings.setValue(f"{key}/t", now_ms())      # you really moved on (syncing goes by this)
            self._restored = (page, round(frac, 3))
        self.settings.setValue(f"{key}/page", page)
        self.settings.setValue(f"{key}/frac", frac)
        self.settings.setValue(f"{key}/pages", self.canvas.page_count)
        self.settings.setValue(f"{key}/zoom", self.canvas.zoom)
        self.settings.setValue(f"{key}/fit", self.canvas.fit_mode or "")

    def _restore_state(self):
        key = f"docs/{doc_key(self.path)}"
        fit = self.settings.value(f"{key}/fit", default_fit(self.path))
        if fit:
            self.canvas.set_fit(fit)
        else:
            self.canvas.set_zoom(float(self.settings.value(f"{key}/zoom", 1.0)))
        self.canvas.set_position(int(self.settings.value(f"{key}/page", 0)),
                                 float(self.settings.value(f"{key}/frac", 0.0)))
        self._restored = self.canvas.position()
        self._restored = (self._restored[0], round(self._restored[1], 3))

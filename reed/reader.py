"""Distraction-free reader: just the pages. The controls drop down when you point at the top edge
(or press M), and go away again when you move back down to the page (or click it)."""
import hashlib
import html
import time
import os

from PySide6.QtCore import (QEasingCurve, QEvent, QModelIndex, QObject, QPersistentModelIndex, QPropertyAnimation, QTimer,
                            QPoint, QRect, QRectF, QSize, Qt, QVariantAnimation, Signal)
from PySide6.QtGui import QAction, QColor, QCursor, QIntValidator, QKeySequence, QPainter, QPainterPath, QPixmap, QRegion
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QHeaderView,
                               QInputDialog, QLabel, QLineEdit, QScrollArea,
                               QScrollBar, QToolButton, QTreeWidget, QTreeWidgetItem, QTreeWidgetItemIterator, QVBoxLayout, QWidget)

from reed import icons, outline, theme, translate
from reed.frames import Frame, Menu, blurred, draw_exact, glass_rim
from reed.formats import default_fit, display_name
from reed.pdfcanvas import PdfCanvas
from reed.renderclient import RenderClient

PAD = 12          # distance of floating panels from the window edge
GLASS_SCALE = 0.5   # the page behind a bar is blurred at half its size…
GLASS_BLUR = 6      # …lightly, by this much (px): clear glass, the page still recognisable
GLASS_TINT = QColor(15, 18, 23, 190)   # …under a dark wash, like the library's boxes (white text on it, unoutlined)
BAR_H = 50
REVEAL_ZONE = 10  # pointing this close to the top edge…
REVEAL_MS = 140   # …for this long brings the controls (just passing through doesn't)
HIDE_GAP = 28     # moving this far below them puts them away again…
HIDE_MS = 220     # …after this long
TOC_W = 320       # contents panel width until you drag its edge
TOC_MIN_W = 220
TRANSLATE_W = 460  # the translation box's width (less in a narrow window)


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


def _button(name, tip, slot=None, checkable=False, color=None, object_name=""):
    b = QToolButton(objectName=object_name)
    b.setIcon(icons.icon(name, color or theme.TEXT.name()))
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
    from the left (the contents panel), with drop from above (the toolbar)."""

    def __init__(self, parent, slide: int = 0, drop: int = 0):
        super().__init__("panel", parent)
        self.slide = slide                       # how far it travels (px) while it fades in
        self.drop = drop
        self.paper_factor = 0.8                  # thinner paper: the blurred page behind shows through (frames.paint)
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
        r.translate(-round(self.slide * (1 - self._shown)), -round(self.drop * (1 - self._shown)))
        return r

    def _step(self, v):
        self._shown = v
        self._effect.setOpacity(v)
        if (self.slide or self.drop) and self._home is not None:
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

    def paintEvent(self, event):
        """Over the pages: dark glass, the page behind it lightly blurred, and a bright rim (no paper)."""
        canvas = getattr(self.parentWidget(), "canvas", None)
        if self.frame_kind != "panel" or canvas is None or self.width() <= 4 or self.height() <= 4:
            return super().paintEvent(event)
        behind = canvas.picture_of(QRect(self.mapTo(self.parentWidget(), QPoint(0, 0)), self.size()), GLASS_SCALE)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        clip = QPainterPath()
        clip.addRoundedRect(r, 12, 12)
        p.save()
        p.setClipPath(clip)
        p.drawImage(QRectF(self.rect()), blurred(behind, GLASS_BLUR * GLASS_SCALE))
        p.fillRect(self.rect(), GLASS_TINT)       # dark enough that white text reads over a white page
        p.restore()
        glass_rim(p, r, 12)


class _ClickAway(QObject):
    """While a popup is open: a press anywhere outside it (the mouse back button too) or Esc closes it, and does
    nothing else; the wheel outside it closes it and still scrolls."""

    def __init__(self, popup, close):
        super().__init__(popup)
        self.popup, self.close = popup, close

    def _inside(self, event):
        return self.popup.rect().contains(self.popup.mapFromGlobal(event.globalPosition().toPoint()))

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            if event.button() == Qt.BackButton or not self._inside(event):
                self.close()
                return True
        elif kind == QEvent.Wheel and not self._inside(event):
            self.close()
        elif kind == QEvent.KeyPress and event.key() == Qt.Key_Escape:
            self.close()
            return True
        return False


class ContentsTree(QTreeWidget):
    """The contents list. Hovering lights up the whole row, arrow and title alike, as one
    rounded band (Qt's own styling paints the arrow and the title separately)."""

    def __init__(self):
        super().__init__()
        self._hover = QPersistentModelIndex()
        self.setSelectionMode(QAbstractItemView.NoSelection)     # a click goes to the chapter; nothing stays selected
        self.setItemDelegate(outline.Items(self))                 # white titles with a black outline
        self.viewport().setMouseTracking(True)
        self.verticalScrollBar().valueChanged.connect(self._update_hover)
        self._changes = 0            # counts every change to what the list shows
        self._picture = (None, None)     # (what it was painted for, the list painted)
        model = self.model()
        for signal in (model.dataChanged, model.layoutChanged, model.modelReset, model.rowsInserted, model.rowsRemoved,
                       self.expanded, self.collapsed):
            signal.connect(self._changed)

    def _changed(self, *_):
        self._changes += 1

    def changeEvent(self, event):
        self._changed()                  # (fonts, colours, …)
        super().changeEvent(event)

    def paintEvent(self, event):
        """The rows are painted into a picture, painted again only when they change: the glass behind them is
        repainted all the time while the page scrolls."""
        vp, dpr = self.viewport(), self.devicePixelRatioF()
        self.executeDelayedItemsLayout()
        now = (self._changes, vp.size(), dpr, self.verticalScrollBar().value(), QModelIndex(self._hover),
               self.header().sectionSize(0), self.header().sectionSize(1), self.isActiveWindow())
        if self._picture[0] != now:
            pm = QPixmap(vp.size() * dpr)
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            p.setFont(vp.font())
            self.drawTree(p, QRegion(vp.rect()))
            p.end()
            self._picture = (now, pm)
        draw_exact(QPainter(vp), self._picture[1], dpr)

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
            painter.setBrush(theme.accent(0.11))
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
        p.setBrush(theme.accent(0.9))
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
        self.setProperty("night", True)          # plain white text and signs, no black outlines (see Panel's tint)
        self.settings = settings
        self.path = None
        self.ui_visible = False
        self._ui_pinned = False       # opened with M: stays until M again or a click on the page
        self._at_top = False          # the pointer is at the top edge
        self._reveal_timer = QTimer(self, singleShot=True, interval=REVEAL_MS)
        self._reveal_timer.timeout.connect(lambda: self.set_ui_visible(True, pinned=False))
        self._hide_timer = QTimer(self, singleShot=True, interval=HIDE_MS)
        self._hide_timer.timeout.connect(lambda: self.set_ui_visible(False))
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

        # --- top toolbar (drops down from the top edge)
        self.bar = Panel(self, drop=18)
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
        lay.addWidget(_button("help", "Keyboard shortcuts  (F1)", self.helpRequested.emit))
        lay.addSpacing(6)
        lay.addWidget(_separator())
        lay.addSpacing(6)
        # the window's own buttons, for full screen (where the title bar is gone)
        lay.addWidget(_button("minimize", "Minimize", lambda: self.window().showMinimized(), object_name="winButton"))
        self.fullscreen_btn = _button("fullscreen", "Full screen  (F11)", lambda: self.window().toggle_fullscreen(),
                                      object_name="winButton")
        lay.addWidget(self.fullscreen_btn)
        lay.addWidget(_button("close", "Close reed", lambda: self.window().close(), object_name="winClose"))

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

        # --- translation box (T, or right-click the selected text)
        self.translate_panel = Panel(self)
        self.translate_scroll = QScrollArea(self.translate_panel, frameShape=QFrame.NoFrame, widgetResizable=True)
        self.translate_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.translate_scroll.viewport().setAutoFillBackground(False)
        self.translate_label = QLabel(wordWrap=True, textFormat=Qt.RichText)
        self.translate_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.translate_label.setAlignment(Qt.AlignTop)
        self.translate_scroll.setWidget(self.translate_label)
        xl = QVBoxLayout(self.translate_panel)
        xl.setContentsMargins(16, 12, 8, 12)
        xl.addWidget(self.translate_scroll)
        self.translator = translate.Translator(self)
        self.translator.done.connect(self._show_translation)
        self.translator.failed.connect(lambda msg: self._fill_translation(f"<p>{html.escape(msg)}</p>"))
        self._click_away = _ClickAway(self.translate_panel, self.hide_translation)
        self._translate_open = False
        self._translated = ""
        self._translate_anchor = None
        self.canvas.selectionMenuRequested.connect(self._selection_menu)
        for sb in (self.canvas.verticalScrollBar(), self.canvas.horizontalScrollBar()):
            sb.valueChanged.connect(lambda *_: self.hide_translation())     # the text it belongs to moved away

        for w in (self.page_field, self.find_field, self.toc.viewport(), self.canvas.viewport()):
            w.installEventFilter(self)
        self._make_shortcuts()
        # the glassy bars show the page behind them, blurred: they follow it as it moves or arrives sharp
        for signal in (self.canvas.contentChanged, self.canvas.zoomChanged, self.canvas.verticalScrollBar().valueChanged,
                       self.canvas.horizontalScrollBar().valueChanged):
            signal.connect(self._refresh_glass)

    # ------------------------------------------------------------------ layout

    def resizeEvent(self, event):
        w, h = self.width(), self.height()
        self.canvas.setGeometry(self.rect())
        self.bar.setGeometry(PAD, PAD, max(w - 2 * PAD, 200), BAR_H)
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

    def _refresh_glass(self, *_):
        for panel in (self.bar, self.toc_panel, self.find_panel, self.translate_panel):
            if panel.isVisible():
                panel.update()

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
        if obj is self.canvas.viewport():
            if event.type() == QEvent.MouseMove:
                self._pointer_at(event.position().y(), event.buttons())
            elif event.type() == QEvent.Leave:
                self._reveal_timer.stop()
                self._at_top = False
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

    def set_ui_visible(self, visible: bool, pinned: bool = True):
        """Show or hide the controls. Pinned (M, Ctrl+G): they stay until M again or a click on the page;
        otherwise (pointing at the top edge) they go once you move back down to the page."""
        self._reveal_timer.stop()
        self._hide_timer.stop()
        self.ui_visible = visible
        self._ui_pinned = visible and pinned
        if visible:
            self._sync_window_buttons()
        self.bar.fade(visible)
        self.scroll_panel.fade(visible and self.canvas.verticalScrollBar().maximum() > 0)
        self._place_find()
        self._update_watch()
        if not visible and self.focusWidget() is self.page_field:
            self.canvas.setFocus()

    def toggle_ui(self):
        self.set_ui_visible(not self.ui_visible)

    def _pointer_at(self, y, buttons):
        """The pointer moved over the page: at the top edge the controls come; well below them they go
        (unless they were opened with M, or you're typing a page number)."""
        at_top = y <= REVEAL_ZONE and buttons == Qt.NoButton
        if at_top and not self._at_top and not self.ui_visible:
            self._reveal_timer.start()
        elif not at_top:
            self._reveal_timer.stop()
        self._at_top = at_top
        if self.ui_visible and not self._ui_pinned and self.focusWidget() is not self.page_field:
            if y > self.bar.geometry().bottom() + HIDE_GAP:
                if not self._hide_timer.isActive():
                    self._hide_timer.start()
            else:
                self._hide_timer.stop()

    def _sync_window_buttons(self):
        full = self.window().isFullScreen()
        self.fullscreen_btn.setIcon(icons.icon("fullscreen-exit" if full else "fullscreen"))
        self.fullscreen_btn.setToolTip(("Leave full screen" if full else "Full screen") + "  (F11)")

    def showEvent(self, event):
        super().showEvent(event)
        handle = self.window().windowHandle()
        if handle is not None and not getattr(self, "_state_hooked", False):
            handle.windowStateChanged.connect(lambda *_: self._sync_window_buttons())
            self._state_hooked = True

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
                item.setData(col, Qt.ForegroundRole, QColor(theme.TEXT))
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
        need = self.toc_btn.isChecked() or self._find_open or self._ui_pinned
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
        if self._ui_pinned and obj.window() is self.window() and \
                not self._inside(obj, self.bar, self.toc_panel, self.find_panel, self.scroll_panel):
            self.set_ui_visible(False)        # a click on the page puts the controls away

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

    def paintEvent(self, event):
        QPainter(self).fillRect(self.rect(), Qt.black)       # the pages always sit on black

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

    # ------------------------------------------------------------------ translate / search the selected text

    def _selection_menu(self, pos):
        menu = Menu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.addAction("Translate\tT", self.translate_selection)
        menu.addAction("Search Google\tS", self.search_selection)
        menu.addAction("Copy\tCtrl+C", self.canvas.copy_selection)
        self._menu = menu
        menu.popup(self.canvas.viewport().mapToGlobal(pos.toPoint()))

    def search_selection(self):
        text = translate.clean(self.canvas.selected_text())
        if text:
            translate.search(text)

    def translate_selection(self):
        text = translate.clean(self.canvas.selected_text())
        if not text:
            return
        self._translated = text
        self._translate_anchor = self.canvas.selection_box() or (self.height() / 3, self.height() / 3, self.width() / 2)
        self._fill_translation(f'<p style="color:{theme.TEXT_DIM.name()}">Translating…</p>')
        if not self._translate_open:
            self._translate_open = True
            QApplication.instance().installEventFilter(self._click_away)
            self.translate_panel.fade(True)
        self.translator.translate(text)

    def hide_translation(self):
        if not self._translate_open:
            return
        self._translate_open = False
        QApplication.instance().removeEventFilter(self._click_away)
        self.translator.cancel()
        self.translate_panel.fade(False)

    def _show_translation(self, result):
        dim = theme.TEXT_DIM.name()
        esc = html.escape
        big = round(self.translate_label.font().pointSizeF() * 1.4, 1)
        parts = [f'<p style="font-size:{big}pt">{esc(result["translation"])}</p>']
        for pos, words in result["meanings"]:
            parts.append(f'<p><span style="color:{dim}">{esc(pos)}</span>&nbsp;&nbsp;{esc("، ".join(words))}</p>')
        definitions = [(pos, gloss) for pos, glosses in result["definitions"] for gloss in glosses]
        if definitions:
            parts.append(f'<p style="color:{dim}; margin-top:10px">Definitions</p>')
            parts += [f'<p><span style="color:{dim}">{esc(pos)}</span>&nbsp;&nbsp;{esc(gloss)}</p>'
                      for pos, gloss in definitions]
        self._fill_translation("".join(parts))

    def _fill_translation(self, body):
        original = self._translated if len(self._translated) <= 160 else self._translated[:157] + "…"
        self.translate_label.setText(f'<p style="color:{theme.TEXT_DIM.name()}">{html.escape(original)}</p>' + body)
        self._place_translation()

    def _place_translation(self):
        """Just below the selection (above it if there's no room), as tall as its text up to half the window."""
        w = min(TRANSLATE_W, self.width() - 2 * PAD)
        h = min(self.translate_label.heightForWidth(w - 16 - 8 - 14) + 24 + 2, round(self.height() * 0.55))
        top, bottom, x = self._translate_anchor
        y = bottom + 12 if bottom + 12 + h <= self.height() - PAD else top - 12 - h
        y = min(max(round(y), PAD), self.height() - PAD - h)
        x = min(max(round(x - w / 2), PAD), self.width() - PAD - w)
        self.translate_panel.setGeometry(x, y, w, h)

    def hideEvent(self, event):
        self.hide_translation()
        super().hideEvent(event)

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
        add(["Ctrl+C"], self.copy_or_contents)
        add(["T"], self.translate_selection)
        add(["S"], self.search_selection)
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
        self.canvas.set_fit(default_fit(self.path))     # books always open filling the width (whatever zoom you left)
        self.canvas.set_position(int(self.settings.value(f"{key}/page", 0)),
                                 float(self.settings.value(f"{key}/frac", 0.0)))
        self._restored = self.canvas.position()
        self._restored = (self._restored[0], round(self._restored[1], 3))

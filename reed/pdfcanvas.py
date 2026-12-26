"""Continuous-scroll PDF view with text selection and drag-to-pan.

All PDF work (rendering, text, search) happens in the render worker process; this
widget asks for what's on screen and paints whatever has arrived, so scrolling and
zooming never wait on MuPDF. While a sharp page is on its way, the previous
rendering is shown stretched (or a blank sheet on first view).
"""
import bisect
import ctypes
import gc
import itertools
import math
import unicodedata
from collections import Counter, OrderedDict

from PySide6.QtCore import (QEasingCurve, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer, QUrl,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QColor, QDesktopServices, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QPixmap,
                           QClipboard, QRegion)
from PySide6.QtWidgets import QAbstractScrollArea, QFrame

from reed import anim, outline, theme
from reed.frames import draw_exact


GAP = 18            # vertical space between pages (px)
MARGIN = 32         # horizontal space around pages (px)
MIN_ZOOM, MAX_ZOOM = 0.2, 6.0
CACHE_PIXELS = 40_000_000        # total rendered pixels kept in memory (~160 MB)
BASE_PIXELS = 8_000_000          # whole-page images stay below this; deeper zoom gets a sharp
                                 # "detail" image of just the visible region on top
DETAIL_MARGIN = 0.5              # detail covers the view plus this fraction of it around, so small pans stay sharp
WHEEL_STEP = 110                 # px per mouse-wheel notch
ZOOM_SETTLE_MS = 120             # while zooming, wait this long before asking for sharp pages
LINK_URI = 2                     # MuPDF link kind for web links
REFLOW_MAX_FIT = 1.6             # e-book pages are laid out for reading size; "fit width" stops growing here
FLIP_MS = 280                    # ← / → glide to the next whole page this fast
HANDLE_R = 6.5                   # radius of the round grips at both ends of selected text (px)
KEEP_IN_WORDS = "%‰#&@§"         # punctuation that belongs to the word it's on (a double-click keeps it)

SEARCH_HIT = QColor(255, 210, 80, 110)
SEARCH_CURRENT = QColor(255, 150, 40, 150)



def release_memory():
    """Hand freed memory back to the system (glibc keeps it for reuse otherwise)."""
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass

class PageText:
    """Characters of one page in reading order, in display (rotated) PDF coordinates."""

    def __init__(self, chars):
        self.chars = chars      # (x0, y0, x1, y1, char, line_no) — extracted by the render worker
        self.row = self._rows(chars)

    @staticmethod
    def _rows(chars):
        """Which printed line each character is on. MuPDF sometimes cuts one printed line into
        pieces (e.g. justified slides store every word separately, without spaces); pieces that
        follow each other on the same baseline, not too far apart, count as one line here."""
        pieces = []                                   # [line_no, x0, y0, x1, y1]
        for x0, y0, x1, y1, _, line in chars:
            if pieces and pieces[-1][0] == line:
                p = pieces[-1]
                p[1], p[2], p[3], p[4] = min(p[1], x0), min(p[2], y0), max(p[3], x1), max(p[4], y1)
            else:
                pieces.append([line, x0, y0, x1, y1])
        row_of, row, prev = {}, 0, None
        for p in pieces:
            if prev is not None:
                h = min(p[4] - p[2], prev[4] - prev[2])
                overlap = min(p[4], prev[4]) - max(p[2], prev[2])
                gap = p[1] - prev[3] if p[1] >= prev[3] - 1 else (prev[1] - p[3] if p[3] <= prev[1] + 1 else None)
                if not (h > 0 and overlap > 0.5 * h and gap is not None and gap <= 2.5 * h):
                    row += 1                          # (right-to-left text continues to the left)
            row_of[p[0]] = row
            prev = p
        return [row_of[c[5]] for c in chars]

    def char_at(self, x: float, y: float, tol: float = 1.5):
        for i, (x0, y0, x1, y1, _, _) in enumerate(self.chars):
            if x0 - tol <= x <= x1 + tol and y0 - tol <= y <= y1 + tol:
                return i
        return None

    def nearest(self, x: float, y: float):
        best, best_d = None, math.inf
        for i, (x0, y0, x1, y1, _, _) in enumerate(self.chars):
            dx = max(x0 - x, 0, x - x1)
            dy = max(y0 - y, 0, y - y1)
            d = dy * 4 + dx     # strongly prefer the line under the pointer
            if d < best_d:
                best, best_d = i, d
        return best

    def word_bounds(self, i: int):
        line = self.chars[i][5]
        lo = hi = i
        while lo > 0 and self.chars[lo - 1][5] == line and not self.chars[lo - 1][4].isspace():
            lo -= 1
        while hi < len(self.chars) - 1 and self.chars[hi + 1][5] == line and not self.chars[hi + 1][4].isspace():
            hi += 1
        # not the full stop, comma, bracket or quote around it (inside it stays: don't, COVID-19; so do 50%, #3)
        punct = [unicodedata.category(c).startswith("P") and c not in KEEP_IN_WORDS
                 for c in (self.chars[k][4] for k in range(lo, hi + 1))]
        if all(punct):
            return lo, hi                     # nothing but punctuation (a dash, an ellipsis): that, then
        return lo + punct.index(False), hi - punct[::-1].index(False)

    def line_bounds(self, i: int):
        row = self.row[i]
        lo = hi = i
        while lo > 0 and self.row[lo - 1] == row:
            lo -= 1
        while hi < len(self.chars) - 1 and self.row[hi + 1] == row:
            hi += 1
        return lo, hi

    def text(self, lo: int, hi: int) -> str:
        out, prev = [], None
        for i in range(lo, hi + 1):
            c, line = self.chars[i][4], self.chars[i][5]
            if prev is not None and line != self.chars[prev][5]:
                if self.row[i] != self.row[prev]:
                    out.append("\n")
                elif not (c.isspace() or self.chars[prev][4].isspace()):
                    out.append(" ")                   # words stored as separate pieces of one line
            out.append(c)
            prev = i
        return "".join(out)

    def rects(self, lo: int, hi: int):
        """Merged highlight rectangles, one per printed line (gaps between its words filled)."""
        rects, cur, cur_line = [], None, None
        for (x0, y0, x1, y1, _, _), line in zip(self.chars[lo:hi + 1], self.row[lo:hi + 1]):
            if cur is not None and line == cur_line:
                cur = [min(cur[0], x0), min(cur[1], y0), max(cur[2], x1), max(cur[3], y1)]
            else:
                if cur is not None:
                    rects.append(cur)
                cur, cur_line = [x0, y0, x1, y1], line
        if cur is not None:
            rects.append(cur)
        return rects


class PageRects:
    """Where every page is, in canvas pixels, at one zoom. Each is worked out when it's asked for, so zooming
    a book of thousands of pages costs no more than zooming a short one."""

    def __init__(self, shown=(), heights=(), zoom=1.0, content_w=0.0, top=0.0):
        self.shown, self.heights = shown, heights     # page sizes; heights[i]: of all the pages before i together
        self.zoom, self.content_w, self.first_top = zoom, content_w, top

    def __len__(self):
        return len(self.shown)

    def top(self, i):
        return self.first_top + self.heights[i] * self.zoom + i * GAP

    def __getitem__(self, i):
        w, h = self.shown[i]                          # (past the end: IndexError, which also ends a for loop)
        pw = w * self.zoom
        return QRectF((self.content_w - pw) / 2, self.top(i), pw, h * self.zoom)

    def at(self, y):
        """The page at height y (or the last one above it)."""
        return min(max(bisect.bisect_right(range(len(self)), y, key=self.top) - 1, 0), len(self) - 1)


class PdfCanvas(QAbstractScrollArea):
    pageChanged = Signal(int)        # 0-based page nearest the top of the view
    zoomChanged = Signal(float)
    layoutChanged = Signal()
    searchFinished = Signal(bool)    # found / not found
    searchProgress = Signal(int, int)  # pages checked, total
    contentChanged = Signal()          # a page arrived sharp or night pages changed (the reader's glassy bars follow)
    selectionMenuRequested = Signal(QPointF)   # right-click on the selected text (view point): translate / search

    def __init__(self, client, parent=None):
        super().__init__(parent)
        self.client = client
        client.message.connect(self._on_message)
        client.restarted.connect(self._on_worker_restart)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setContextMenuPolicy(Qt.PreventContextMenu)     # the right button selects/pans like the left
        self.viewport().setMouseTracking(True)
        # it paints all of itself (pages on black), so Qt doesn't paint the reader and the starry sky behind it too
        self.viewport().setAttribute(Qt.WA_OpaquePaintEvent)
        self.viewport().setCursor(Qt.OpenHandCursor)

        self.path = None
        self.password = None
        self._max_fit = MAX_ZOOM
        self.night = False
        self._sizes = []         # page sizes in points
        self._k = []             # per page: how much it's scaled so that every page shows as wide as most are
        self._shown = []         # page sizes in points after that scaling (what the layout works with)
        self._heights = []       # per page: the heights of all pages before it, added up (points)
        self._max_h = 0          # the tallest page's height (points)
        self._rects = PageRects()    # page rects in canvas pixels
        self._zoom = 1.0
        self._fit = "width"      # "width", "page" or None (free zoom)
        self._cache = OrderedDict()   # page -> (key, QPixmap)            whole page
        self._cache_pixels = 0
        self._detail = {}             # page -> (key, QRectF clip in points, QPixmap, (x, y) of its corner on the
                                      # page in its own pixels)                        visible region, deep zoom
        self._text = {}               # page -> PageText (arrives from the worker)
        self._links = {}              # page -> [link dict]
        self._last_want = self._last_text = None
        self._current_page = -1

        self._sel = None         # ((page, idx), (page, idx)) anchor/cursor
        self._drag = None        # dict describing the active mouse gesture
        self._click_count = 0
        self._last_click = (0, QPointF())

        self._query = ""
        self._hits = {}          # page -> list of rects
        self._cur_hit = None     # (page, index)
        self._sid = 0            # id of the newest search request
        self._search_forward = True

        self._want_timer = QTimer(self, singleShot=True)
        self._want_timer.timeout.connect(self._send_wants)
        self._want_delay = 0
        self._scroll_anim = QPropertyAnimation(self.verticalScrollBar(), b"value", self)
        self._scroll_anim.setDuration(170)
        self._scroll_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._autoscroll = anim.FrameTimer(self, self._do_autoscroll)
        self._kinetic = anim.FrameTimer(self, self._do_kinetic)
        self._carry = QPointF()       # the part of a pixel the last glide step couldn't scroll by
        self._velocity = QPointF()
        self._flip = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=FLIP_MS,
                                       easingCurve=QEasingCurve.OutCubic)
        self._flip.valueChanged.connect(self._flip_step)
        self._flip.finished.connect(self._flip_done)
        self._flip_path = None   # (page, zoom from, zoom to, screen pos from, screen pos to, fit at the end)
        self._flip_rest = None   # (page, h, v, zoom) where the last ← / → left the view
        self.verticalScrollBar().valueChanged.connect(self._on_scroll)
        self.horizontalScrollBar().valueChanged.connect(self.viewport().update)

    # ------------------------------------------------------------------ document

    def open(self, path: str, info: dict, password: str = None):
        """Show a document the worker has opened (info = its "opened" reply)."""
        self.close()
        self.path, self.password = path, password
        self._max_fit = REFLOW_MAX_FIT if info.get("reflowable") else MAX_ZOOM
        self._sizes = [tuple(s) for s in info["sizes"]]
        # A few pages wider (or narrower) than the rest — a fold-out table, a landscape figure — would otherwise
        # set the zoom for the whole book and leave every other page with empty space at its sides.
        common = Counter(round(w, 1) for w, _ in self._sizes).most_common(1)[0][0]
        self._k = [common / w for w, _ in self._sizes]
        self._shown = [(common, h * k) for (_, h), k in zip(self._sizes, self._k)]
        self._heights = list(itertools.accumulate((h for _, h in self._shown[:-1]), initial=0.0))
        self._max_h = max(h for _, h in self._shown)
        self._fit = "width"
        self._relayout()
        self.verticalScrollBar().setValue(0)
        self._on_scroll()

    def close(self):
        self._want_timer.stop()
        self._stop_motion()
        self._flip_rest = None
        if self.path is not None:
            self.client.send({"op": "close", "path": self.path})
        self.path = None
        self._sizes, self._k, self._shown, self._heights, self._rects = [], [], [], [], PageRects()
        self._cache.clear()
        self._cache_pixels = 0
        self._detail.clear()
        self._text.clear()
        self._links.clear()
        self._last_want = self._last_text = None
        QTimer.singleShot(0, release_memory)      # once the page images are really gone
        self._sel = None
        self._drag = None
        self.clear_search()
        self._current_page = -1
        self.viewport().update()

    @property
    def page_count(self) -> int:
        return len(self._sizes)

    @property
    def zoom(self) -> float:
        return self._zoom

    @property
    def fit_mode(self):
        return self._fit

    def current_page(self) -> int:
        return max(self._current_page, 0)

    def page_scale(self, i: int) -> float:
        """View pixels per point of page i."""
        return self._zoom * self._k[i]

    def set_night(self, on: bool):
        self.night = on
        self._schedule_wants()
        self.viewport().update()
        self.contentChanged.emit()

    # ------------------------------------------------------------------ layout

    def _relayout(self):
        vw, vh = self.viewport().width(), self.viewport().height()
        if not self._sizes:
            self.verticalScrollBar().setRange(0, 0)
            self.horizontalScrollBar().setRange(0, 0)
            return
        max_w = self._shown[0][0]                     # (all pages show equally wide)
        if self._fit == "width":
            self._zoom = self._width_zoom()
        elif self._fit == "page":
            self._zoom = min((vw - 2 * MARGIN) / max_w, (vh - 2 * GAP) / self._max_h, self._max_fit)
        self._zoom = min(max(self._zoom, MIN_ZOOM), MAX_ZOOM)
        z = self._zoom
        content_w = max(vw, max_w * z + 2 * MARGIN)
        # pages shorter than the view get room above/below, so the first and last can sit centred too
        self._rects = PageRects(self._shown, self._heights, z, content_w, max(GAP, (vh - self._shown[0][1] * z) / 2))
        content_h = self._rects[len(self._rects) - 1].bottom() + max(GAP, (vh - self._shown[-1][1] * z) / 2)
        vsb, hsb = self.verticalScrollBar(), self.horizontalScrollBar()
        vsb.setRange(0, max(0, math.ceil(content_h - vh)))
        vsb.setPageStep(vh)
        vsb.setSingleStep(48)
        hsb.setRange(0, max(0, math.ceil(content_w - vw)))
        hsb.setPageStep(vw)
        hsb.setSingleStep(48)
        self.zoomChanged.emit(self._zoom)
        self.layoutChanged.emit()
        self.viewport().update()

    def _width_zoom(self):
        """The zoom at which pages fill the view's width."""
        z = min((self.viewport().width() - 2 * MARGIN) / self._shown[0][0], self._max_fit)
        return min(max(z, MIN_ZOOM), MAX_ZOOM)

    def _page_at_y(self, y: float) -> int:
        return self._rects.at(y)

    def position(self):
        """Scroll position as (page, fraction of page height) — zoom independent."""
        if not self._rects:
            return 0, 0.0
        y = self.verticalScrollBar().value()
        i = self._page_at_y(y)
        r = self._rects[i]
        return i, (y - r.top()) / r.height()

    def set_position(self, page: int, frac: float = 0.0):
        if not self._rects:
            return
        page = min(max(page, 0), len(self._rects) - 1)
        r = self._rects[page]
        # the very start also shows the room above the first page
        self.verticalScrollBar().setValue(0 if page == 0 and frac <= 0 else round(r.top() + frac * r.height()))

    def resizeEvent(self, event):
        page, frac = self.position()
        flipped = self._flipped_page()
        super().resizeEvent(event)
        self._relayout()
        if flipped is not None:
            self.show_page(flipped, animate=False)    # a page shown whole with ← / → stays whole
        else:
            self.set_position(page, frac)

    # ------------------------------------------------------------------ zoom

    def set_fit(self, mode):
        self._stop_motion()
        page, frac = self.position()
        self._fit = mode
        self._relayout()
        self.set_position(page, frac)

    def set_zoom(self, zoom: float, anchor: QPointF = None):
        if not self._rects:
            return
        self._stop_motion()
        zoom = min(max(zoom, MIN_ZOOM), MAX_ZOOM)
        if anchor is None:
            anchor = QPointF(self.viewport().width() / 2, self.viewport().height() / 2)
        hsb, vsb = self.horizontalScrollBar(), self.verticalScrollBar()
        cx, cy = anchor.x() + hsb.value(), anchor.y() + vsb.value()
        i = self._page_at_y(cy)
        r = self._rects[i]
        px, py = (cx - r.left()) / self._zoom, (cy - r.top()) / self._zoom
        self._fit = None
        self._zoom = zoom
        self._want_delay = ZOOM_SETTLE_MS     # don't render every intermediate zoom level
        self._relayout()
        r = self._rects[i]
        hsb.setValue(round(r.left() + px * self._zoom - anchor.x()))
        vsb.setValue(round(r.top() + py * self._zoom - anchor.y()))

    def zoom_by(self, factor: float, anchor: QPointF = None):
        self.set_zoom(self._zoom * factor, anchor)

    # ------------------------------------------------------------------ navigation

    def _on_scroll(self):
        if self._rects:
            page = self._page_at_y(self.verticalScrollBar().value() + self.viewport().height() * 0.3)
            if page != self._current_page:
                self._current_page = page
                self.pageChanged.emit(page)
        self.viewport().update()

    def scroll_to(self, value: float, animate: bool = True):
        self._kinetic.stop()
        self._flip.stop()
        vsb = self.verticalScrollBar()
        value = min(max(round(value), vsb.minimum()), vsb.maximum())
        if not animate:
            self._scroll_anim.stop()
            vsb.setValue(value)
            return
        self._scroll_anim.stop()
        self._scroll_anim.setStartValue(vsb.value())
        self._scroll_anim.setEndValue(value)
        self._scroll_anim.start()

    def scroll_by(self, dy: float, animate: bool = True):
        base = self.verticalScrollBar().value()
        if self._scroll_anim.state() == QPropertyAnimation.Running:
            base = self._scroll_anim.endValue()
        self.scroll_to(base + dy, animate)

    def go_to_page(self, page: int, animate: bool = False, y_pt: float = None):
        if not self._rects:
            return
        page = min(max(page, 0), len(self._rects) - 1)
        r = self._rects[page]
        y = r.top() - GAP / 2 if y_pt is None else r.top() + y_pt * self.page_scale(page) - 40
        self.scroll_to(y, animate)

    def _stop_motion(self):
        self._kinetic.stop()
        self._scroll_anim.stop()
        self._flip.stop()

    def _page_fit_zoom(self, i):
        """The zoom at which page i fits the view whole."""
        w, h = self._shown[i]
        vw, vh = self.viewport().width(), self.viewport().height()
        z = min((vw - 2 * MARGIN) / w, (vh - 2 * GAP) / h, self._max_fit)
        return min(max(z, MIN_ZOOM), MAX_ZOOM)

    def _flipped_page(self):
        """The page ← / → is showing whole, if the view hasn't been moved since."""
        if self._flip.state() == QVariantAnimation.Running:
            return self._flip_path[0]
        rest = self._flip_rest
        if rest is not None and rest[1:] == (self.horizontalScrollBar().value(),
                                             self.verticalScrollBar().value(), self._zoom):
            return rest[0]
        return None

    def _centre_page(self):
        return self._locate(QPointF(self.viewport().width() / 2, self.viewport().height() / 2))[0]

    def flip(self, step: int):
        """← / →: glide to the previous / next page, shown whole and centred."""
        if not self._rects:
            return
        base = self._flipped_page()
        self.show_page((self._centre_page() if base is None else base) + step)

    def show_page(self, i: int, animate: bool = True):
        """Zoom page i to fit the view and centre it (zoom and position glide together)."""
        if not self._rects:
            return
        i = min(max(i, 0), len(self._rects) - 1)
        self._stop_motion()
        hsb, vsb = self.horizontalScrollBar(), self.verticalScrollBar()
        vw, vh = self.viewport().width(), self.viewport().height()
        z0, r0 = self._zoom, self._rects[i]
        s0 = QPointF(r0.left() - hsb.value(), r0.top() - vsb.value())   # page's place on screen now
        z1 = self._page_fit_zoom(i)
        if abs(z1 - z0) < 1e-6:
            z1 = z0
        # where it ends: work out the layout at the final zoom
        self._fit = None
        self._set_zoom_raw(z1)
        r1 = self._rects[i]
        h1 = min(max(round(r1.center().x() - vw / 2), 0), hsb.maximum())
        v1 = min(max(round(r1.center().y() - vh / 2), 0), vsb.maximum())
        s1 = QPointF(r1.left() - h1, r1.top() - v1)
        fit = "page" if all(abs(self._page_fit_zoom(j) - z1) < 1e-6 for j in {0, i, len(self._sizes) - 1}) \
            and len(set(self._shown)) == 1 else None
        self._flip_path = (i, z0, z1, s0, s1, fit)
        if animate and (z1 != z0 or (s1 - s0).manhattanLength() > 1):
            self._flip_step(0.0)
            self._flip.start()
        else:
            self._flip_step(1.0)
            self._flip_done()

    def _set_zoom_raw(self, z):
        if z != self._zoom:
            self._zoom = z
            self._want_delay = ZOOM_SETTLE_MS     # don't render every in-between zoom level
            self._relayout()

    def _flip_step(self, t):
        i, z0, z1, s0, s1, _ = self._flip_path
        self._set_zoom_raw(z1 if t >= 1 else z0 * (z1 / z0) ** t)
        r = self._rects[i]
        s = s0 + (s1 - s0) * t
        self.horizontalScrollBar().setValue(round(r.left() - s.x()))
        self.verticalScrollBar().setValue(round(r.top() - s.y()))

    def _flip_done(self):
        i, _, z1, _, _, fit = self._flip_path
        self._fit = fit
        self._want_delay = 0
        self._schedule_wants()
        self._flip_rest = (i, self.horizontalScrollBar().value(), self.verticalScrollBar().value(), self._zoom)

    def _grab(self, pos: QPointF):
        """The spot under a view point, as (page, x, y) in page points."""
        i, x, y, _ = self._locate(pos)
        return i, x, y

    def _place(self, grab, pos: QPointF):
        """Scroll so that a grabbed spot is at a view point."""
        i, x, y = grab
        r, z = self._rects[i], self.page_scale(i)
        self.horizontalScrollBar().setValue(round(r.left() + x * z - pos.x()))
        self.verticalScrollBar().setValue(round(r.top() + y * z - pos.y()))

    # ------------------------------------------------------------------ rendering

    def _scale(self, i):
        return round(self.page_scale(i) * self.devicePixelRatioF(), 4)

    def _cache_key(self, i):
        return self._scale(i), self.night

    def _base_scale(self, i):
        """Scale for the whole-page image: the view's scale, capped so one page stays a sane size."""
        w, h = self._sizes[i]
        return round(min(self._scale(i), math.sqrt(BASE_PIXELS / (w * h))), 4)

    def _needs_detail(self, i):
        return self._scale(i) > self._base_scale(i) + 1e-6

    def _fresh(self, i):
        c = self._cache.get(i)
        return c is not None and c[0] == (self._base_scale(i), self.night)

    def _visible_clip(self, i, margin=0.0):
        """The part of page i that's on screen (plus a margin), in page points."""
        r = self._rects[i]
        vw, vh = self.viewport().width(), self.viewport().height()
        ox, oy = self.horizontalScrollBar().value(), self.verticalScrollBar().value()
        view = QRectF(ox - vw * margin, oy - vh * margin, vw * (1 + 2 * margin), vh * (1 + 2 * margin))
        vis = view.intersected(r)
        z = self.page_scale(i)
        return QRectF((vis.left() - r.left()) / z, (vis.top() - r.top()) / z, vis.width() / z, vis.height() / z)

    def _detail_ok(self, i):
        d = self._detail.get(i)
        if d is None or d[0] != self._cache_key(i):
            return False
        # (its clip was asked for rounded to 0.01 pt, so at the page's edge it can be that much short)
        return d[1].contains(self._visible_clip(i).adjusted(0.01, 0.01, -0.01, -0.01))

    def _visible_pages(self):
        if not self._rects:
            return []
        top = self.verticalScrollBar().value()
        bottom = top + self.viewport().height()
        first = self._page_at_y(top)
        pages = []
        for i in range(first, len(self._rects)):
            if self._rects[i].top() > bottom:
                break
            pages.append(i)
        return pages

    def paintEvent(self, event):
        p = QPainter(self.viewport())
        pages = self._visible_pages()
        black = QRegion(event.rect())                # around the pages (they paint all of their own rectangles)
        ox, oy = self.horizontalScrollBar().value(), self.verticalScrollBar().value()
        for i in pages:
            black -= QRegion(self._rects[i].translated(-ox, -oy).toAlignedRect().adjusted(2, 2, -2, -2))
        for rect in black:
            p.fillRect(rect, Qt.black)
        if not self._rects:
            return
        self._draw_pages(p, pages)
        self._paint_handles(p)
        self._schedule_wants()

    def picture_of(self, rect: QRect, scale: float) -> QImage:
        """What's shown in rect of the view (pages on black), drawn at scale into a new image: for the blur behind
        the reader's glassy bars. Doesn't repaint the view itself."""
        img = QImage(max(1, round(rect.width() * scale)), max(1, round(rect.height() * scale)), QImage.Format_RGB32)
        img.fill(Qt.black)
        if self._rects:
            p = QPainter(img)
            p.scale(scale, scale)
            p.translate(-rect.left(), -rect.top())
            oy = self.verticalScrollBar().value()
            top, bottom = oy + rect.top(), oy + rect.bottom()
            pages = [i for i in self._visible_pages() if self._rects[i].bottom() >= top and self._rects[i].top() <= bottom]
            self._draw_pages(p, pages)
            p.end()
        return img

    def _draw_pages(self, p: QPainter, pages):
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        ox, oy = self.horizontalScrollBar().value(), self.verticalScrollBar().value()
        paper = QColor(36, 38, 46) if self.night else QColor(250, 250, 248)
        for i in pages:
            r = self._rects[i].translated(-ox, -oy)
            cached = self._cache.get(i)
            if cached is not None:
                self._cache.move_to_end(i)
                if not self._detail_ok(i):       # else the sharp detail below covers all of it that's in view
                    self._draw_picture(p, i, r, cached[1], cached[0][0], (0, 0), r)
            else:
                p.fillRect(r, paper)
                outline.text(p, r, Qt.AlignCenter, "Loading…")
            detail = self._detail.get(i)
            if detail is not None and detail[0][1] == self.night:
                z, clip = self.page_scale(i), detail[1]
                target = QRectF(r.left() + clip.left() * z, r.top() + clip.top() * z, clip.width() * z, clip.height() * z)
                self._draw_picture(p, i, r, detail[2], detail[0][0], detail[3], target)
            self._paint_overlays(p, i, r)

    def _draw_picture(self, p: QPainter, i, r: QRectF, pm: QPixmap, scale, at, target: QRectF):
        """A rendering of (part of) page i, whose page is at r. Made for just this zoom: its pixels go one to one
        on the screen's (fast, and the sharpest text; at = its corner on the page). Otherwise stretched to target."""
        dpr, m = self.devicePixelRatioF(), p.deviceTransform()
        if scale != self._scale(i) or abs(m.m11() - dpr) > 1e-6 or abs(pm.width() - target.width() * dpr) > 2:
            p.drawPixmap(target, pm, QRectF(pm.rect()))
            return
        draw_exact(p, pm, dpr, round(r.left() * dpr) + at[0], round(r.top() * dpr) + at[1])

    def _paint_handles(self, p: QPainter):
        """A slim bar with a round grip at each end of the selected text; drag one to change the selection."""
        color = QColor(34, 34, 36)          # a dark knob in a white ring shows on white paper and on night pages
        for end in (0, 1):
            h = self._handle(end)
            if h is None:
                continue
            top, bottom, knob = h["top"], h["bottom"], h["knob"]
            p.setPen(QPen(color, 2, Qt.SolidLine, Qt.FlatCap))
            p.drawLine(top, bottom)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 45))
            p.drawEllipse(knob + QPointF(0, 1), HANDLE_R + 1.5, HANDLE_R + 1.5)     # soft shadow
            p.setPen(QPen(QColor(255, 255, 255, 235), 1.6))
            p.setBrush(color)
            p.drawEllipse(knob, HANDLE_R, HANDLE_R)

    def _paint_overlays(self, p: QPainter, i: int, r: QRectF):
        z = self.page_scale(i)

        def to_view(x0, y0, x1, y1):
            return QRectF(r.left() + x0 * z, r.top() + y0 * z, (x1 - x0) * z, (y1 - y0) * z)

        for k, hit in enumerate(self._hits.get(i, ())):
            color = SEARCH_CURRENT if self._cur_hit == (i, k) else SEARCH_HIT
            p.fillRect(to_view(*hit), color)
        rng = self._selection_range(i)
        if rng is not None:
            area = QPainterPath()             # one shape, so overlapping lines aren't tinted twice
            area.setFillRule(Qt.WindingFill)
            for rect in self._text[i].rects(*rng):
                area.addRect(to_view(*rect).adjusted(-1, 0, 1, 0).intersected(r))
            p.save()
            # in the second colour, multiplied into the page so black text stays exactly black
            # (night pages are dark, so there it's screened in instead)
            p.setCompositionMode(QPainter.CompositionMode_Screen if self.night else QPainter.CompositionMode_Multiply)
            p.fillPath(area, theme.text_selection(self.night))
            p.restore()

    # ------------------------------------------------------------------ talking to the worker

    def _schedule_wants(self):
        if self.path is not None:
            self._want_timer.start(self._want_delay)

    def _send_wants(self):
        """Tell the worker which pages to render (and extract text for), replacing earlier requests."""
        self._want_delay = 0
        if self.path is None:
            return
        visible = self._visible_pages()
        items = [(i, self._base_scale(i), None) for i in visible if not self._fresh(i)]
        for i in visible:       # deep zoom: a sharp image of just the visible region
            if self._needs_detail(i) and not self._detail_ok(i):
                c = self._visible_clip(i, DETAIL_MARGIN)
                if c.width() > 0 and c.height() > 0:
                    items.append((i, self._scale(i), (round(c.left(), 2), round(c.top(), 2),
                                                     round(c.right(), 2), round(c.bottom(), 2))))
        if visible:             # prefetch the neighbours too, after what's on screen
            for i in (visible[-1] + 1, visible[-1] + 2, visible[0] - 1):
                if 0 <= i < len(self._rects) and not self._fresh(i):
                    items.append((i, self._base_scale(i), None))
        for i in [j for j in self._detail if j not in visible]:
            del self._detail[i]           # details are only kept for what's on screen
        want = (tuple(items), tuple(visible))
        if want != self._last_want:
            self._last_want = want
            self.client.send({"op": "want", "path": self.path, "items": [list(it) for it in items], "visible": list(visible)})
        texts = tuple(i for i in visible if i not in self._text)
        if texts != self._last_text:
            self._last_text = texts
            self.client.send({"op": "text", "path": self.path, "pages": list(texts)})

    def render_visible_now(self, timeout: float = 0.5):
        """Wait (briefly) for the pages in view, so the first frame shown is already sharp."""
        if self.path is None:
            return
        self._send_wants()
        self.client.wait(lambda: all(self._fresh(i) for i in self._visible_pages()), timeout)    # whole pages are enough

    def _ensure_text(self, pages, timeout=3.0):
        missing = [i for i in pages if i not in self._text]
        if missing and self.path is not None:
            self._last_text = None
            self.client.send({"op": "text", "path": self.path, "pages": missing})
            self.client.wait(lambda: all(i in self._text for i in missing), timeout)

    def _on_worker_restart(self):
        if self.path is not None:
            self.client.send({"op": "open", "path": self.path, "password": self.password})
            self._last_want = self._last_text = None
            self._schedule_wants()

    def _on_message(self, msg):
        op = msg["op"]
        if op in ("found", "notfound", "searching"):
            if msg["sid"] == self._sid:
                self._on_search_reply(msg)
            return
        if msg.get("path") != self.path or self.path is None:
            return
        if op == "rendered":
            self._store_render(msg)
        elif op == "text":
            self._text[msg["page"]] = PageText(msg["chars"])
            self._links[msg["page"]] = msg["links"]
            self.viewport().update()

    def _store_render(self, msg):
        i, key = msg["page"], (msg["scale"], self.night)
        if i >= len(self._rects):
            return
        clip = msg.get("clip")
        if clip is None:
            cached = self._cache.get(i)
            if cached is not None and cached[0] == (self._base_scale(i), self.night) and key != cached[0]:
                return       # we already have this page at the current zoom
        elif key != self._cache_key(i):
            return           # a detail for a zoom level we've already left
        img = msg["image"]
        if self.night:
            img.invertPixels()
            painter = QPainter(img)
            painter.setCompositionMode(QPainter.CompositionMode_Lighten)
            painter.fillRect(img.rect(), QColor(30, 32, 40))
            painter.setCompositionMode(QPainter.CompositionMode_Darken)
            painter.fillRect(img.rect(), QColor(222, 224, 230))
            painter.end()
        pm = QPixmap.fromImage(img)
        if clip is not None:
            x0, y0, x1, y1 = clip
            self._detail[i] = (key, QRectF(x0, y0, x1 - x0, y1 - y0), pm, (msg["x"], msg["y"]))
            self.viewport().update()
            return
        old = self._cache.pop(i, None)
        if old is not None:
            self._cache_pixels -= old[1].width() * old[1].height()
        self._cache[i] = (key, pm)
        self._cache_pixels += pm.width() * pm.height()
        keep = set(self._visible_pages())
        for j in list(self._cache):
            if self._cache_pixels <= CACHE_PIXELS:
                break
            if j in keep:
                continue
            _, old_pm = self._cache.pop(j)
            self._cache_pixels -= old_pm.width() * old_pm.height()
        if self._rects and i < len(self._rects):
            r = self._rects[i].translated(-self.horizontalScrollBar().value(), -self.verticalScrollBar().value())
            self.viewport().update(r.toAlignedRect().adjusted(-8, -8, 8, 8))
        self.contentChanged.emit()

    # ------------------------------------------------------------------ text & hit testing

    def page_text(self, i: int):
        """Text of page i if it has arrived from the worker (None until then)."""
        return self._text.get(i)

    def page_links(self, i: int):
        return self._links.get(i, ())

    def _locate(self, pos: QPointF):
        """Map a viewport point to (page, x_pt, y_pt, inside_page)."""
        x = pos.x() + self.horizontalScrollBar().value()
        y = pos.y() + self.verticalScrollBar().value()
        i = self._page_at_y(y)
        # in the gap below a page, snap to whichever page is closer
        if y > self._rects[i].bottom() and i + 1 < len(self._rects):
            if y - self._rects[i].bottom() > self._rects[i + 1].top() - y:
                i += 1
        r, z = self._rects[i], self.page_scale(i)
        return i, (x - r.left()) / z, (y - r.top()) / z, r.contains(x, y)

    def _hit(self, pos: QPointF):
        """What lies under the pointer: ('link', ...), ('text', page, idx) or None."""
        if not self._rects:
            return None
        i, x, y, inside = self._locate(pos)
        if not inside:
            return None
        for link in self.page_links(i):
            x0, y0, x1, y1 = link["rect"]
            if x0 <= x <= x1 and y0 <= y <= y1:
                return "link", link
        text = self.page_text(i)
        idx = text.char_at(x, y) if text is not None else None
        if idx is not None:
            return "text", i, idx
        return None

    def _nearest_char(self, pos: QPointF):
        i, x, y, _ = self._locate(pos)
        text = self.page_text(i)
        idx = text.nearest(x, y) if text is not None else None
        return None if idx is None else (i, idx)

    # ------------------------------------------------------------------ selection

    def _ordered_selection(self):
        if self._sel is None:
            return None
        a, b = self._sel
        return (a, b) if a <= b else (b, a)

    def _selection_range(self, page: int):
        sel = self._ordered_selection()
        if sel is None or not (sel[0][0] <= page <= sel[1][0]) or page not in self._text:
            return None
        n = len(self._text[page].chars)
        if n == 0:
            return None
        lo = sel[0][1] if page == sel[0][0] else 0
        hi = sel[1][1] if page == sel[1][0] else n - 1
        return lo, hi

    def _handle(self, end: int):
        """Where the grip for the start (0) or end (1) of the selection is, in view coordinates
        (None if that end isn't on screen). "aim" is the middle of the end character."""
        sel = self._ordered_selection()
        if sel is None:
            return None
        page, idx = sel[end]
        text = self._text.get(page)
        if text is None or not 0 <= idx < len(text.chars) or page >= len(self._rects):
            return None
        x0, y0, x1, y1, _, _ = text.chars[idx]
        r = self._rects[page].translated(-self.horizontalScrollBar().value(), -self.verticalScrollBar().value())
        z = self.page_scale(page)
        x = r.left() + (x1 * z + 1 if end else x0 * z - 1)
        top, bottom = QPointF(x, r.top() + y0 * z), QPointF(x, r.top() + y1 * z)
        if bottom.y() < -40 or top.y() > self.viewport().height() + 40:
            return None
        knob = top - QPointF(0, HANDLE_R) if end == 0 else bottom + QPointF(0, HANDLE_R)
        aim = QPointF(r.left() + (x0 + x1) / 2 * z, r.top() + (y0 + y1) / 2 * z)
        return {"top": top, "bottom": bottom, "knob": knob, "aim": aim}

    def _handle_at(self, pos: QPointF):
        """Which selection grip (0 start, 1 end) is under the pointer, if any."""
        for end in (1, 0):
            h = self._handle(end)
            if h is None:
                continue
            d = pos - h["knob"]
            if d.x() ** 2 + d.y() ** 2 <= (HANDLE_R + 7) ** 2:
                return end
            if abs(pos.x() - h["top"].x()) <= 5 and h["top"].y() - 2 <= pos.y() <= h["bottom"].y() + 2:
                return end
        return None

    def _in_selection(self, pos: QPointF) -> bool:
        hit = self._hit(pos)
        if not hit or hit[0] != "text":
            return False
        rng = self._selection_range(hit[1])
        return rng is not None and rng[0] <= hit[2] <= rng[1]

    def selection_box(self):
        """Where the selection is on screen: (top of its first line, bottom of its last line, x of its end),
        or None when neither end is in view."""
        a, b = self._handle(0), self._handle(1)
        if a is None and b is None:
            return None
        top = (a or b)["top"].y()
        end = b or a
        return top, end["bottom"].y(), end["bottom"].x()

    def has_search(self) -> bool:
        return bool(self._query)

    def has_selection(self) -> bool:
        return self._sel is not None

    def selected_text(self) -> str:
        sel = self._ordered_selection()
        if sel is None:
            return ""
        parts = []
        self._ensure_text(range(sel[0][0], sel[1][0] + 1))      # pages scrolled past while selecting
        for page in range(sel[0][0], sel[1][0] + 1):
            rng = self._selection_range(page)
            if rng is not None:
                parts.append(self._text[page].text(*rng))
        return "\n\n".join(parts)

    def clear_selection(self):
        if self._sel is not None:
            self._sel = None
            self.viewport().update()

    def select_page(self):
        if not self._rects:
            return
        i = self.current_page()
        self._ensure_text([i])
        n = len(self._text[i].chars) if i in self._text else 0
        if n:
            self._sel = ((i, 0), (i, n - 1))
            self.viewport().update()

    def copy_selection(self, mode=QClipboard.Clipboard):
        clipboard = QGuiApplication.clipboard()
        if mode == QClipboard.Selection and not clipboard.supportsSelection():
            return
        text = self.selected_text()
        if text:
            clipboard.setText(text, mode)

    # ------------------------------------------------------------------ search

    def clear_search(self):
        if self._query and self.path is not None:
            self.client.send({"op": "cancel_search"})
        self._sid += 1
        self._query = ""
        self._hits = {}
        self._cur_hit = None
        self.viewport().update()

    def find(self, query: str, forward: bool = True):
        """Go to the next/previous match. The answer comes back as searchFinished(found)."""
        if not self._rects or not query:
            self.clear_search()
            self.searchFinished.emit(False)
            return
        if query != self._query:
            self.clear_search()
            self._query = query
        if self._cur_hit is not None:
            page, k = self._cur_hit
            hits = self._hits.get(page, [])
            k = k + 1 if forward else k - 1
            if 0 <= k < len(hits):              # next match on the same page: no need to ask
                self._cur_hit = (page, k)
                self._reveal_hit()
                self.searchFinished.emit(True)
                return
            start = page + (1 if forward else -1)
        else:
            start = self.current_page()
        self._sid += 1
        self._search_forward = forward
        self.client.send({"op": "search", "path": self.path, "sid": self._sid, "query": query,
                          "page": start % len(self._rects), "forward": forward})

    def _on_search_reply(self, msg):
        op = msg["op"]
        if op == "searching":
            self.searchProgress.emit(msg["checked"], msg["total"])
        elif op == "found":
            page, rects = msg["page"], [tuple(r) for r in msg["rects"]]
            self._hits[page] = rects
            self._cur_hit = (page, 0 if self._search_forward else len(rects) - 1)
            self._reveal_hit()
            self.searchFinished.emit(True)
        else:
            self._cur_hit = None
            self.viewport().update()
            self.searchFinished.emit(False)

    def _reveal_hit(self):
        page, k = self._cur_hit
        x0, y0, x1, y1 = self._hits[page][k]
        r, z = self._rects[page], self.page_scale(page)
        top = r.top() + y0 * z
        vsb = self.verticalScrollBar()
        vh = self.viewport().height()
        if not (vsb.value() + 60 < top < vsb.value() + vh - 80):
            self.scroll_to(top - vh / 3)
        hsb = self.horizontalScrollBar()
        left = r.left() + x0 * z
        if not (hsb.value() < left < hsb.value() + self.viewport().width() - 40):
            hsb.setValue(round(left - self.viewport().width() / 3))
        self.viewport().update()

    # ------------------------------------------------------------------ mouse

    def mousePressEvent(self, event):
        # the right button does everything the left one does (select text, pan, follow links)
        if event.button() not in (Qt.LeftButton, Qt.RightButton) or not self._rects or self._drag is not None:
            return super().mousePressEvent(event)
        self._stop_motion()
        pos = event.position()
        if event.button() == Qt.RightButton and self._in_selection(pos):
            self.selectionMenuRequested.emit(pos)
            return
        end = self._handle_at(pos)
        if end is not None:                    # grabbed a selection grip: move that end, keep the other
            sel = self._ordered_selection()
            self._sel = (sel[1 - end], sel[end])
            self._drag = {"mode": "select", "handle": True, "offset": self._handle(end)["aim"] - pos,
                          "button": event.button()}
            self._click_count = 0
            return
        # multi-click detection (double = word, triple = line)
        t = event.timestamp()
        last_t, last_pos = self._last_click
        if t - last_t < QGuiApplication.styleHints().mouseDoubleClickInterval() and \
                (pos - last_pos).manhattanLength() < 6:
            self._click_count += 1
        else:
            self._click_count = 1
        self._last_click = (t, pos)

        self._drag = self._press(event, pos, t)
        if self._drag is not None:
            self._drag["button"] = event.button()

    def _press(self, event, pos, t):
        hit = self._hit(pos)
        if hit and hit[0] == "link":
            return {"mode": "link", "link": hit[1], "start": pos, "grab": self._grab(pos)}
        if hit and hit[0] == "text":
            _, page, idx = hit
            drag = {"mode": "select"}
            if self._click_count >= 2:
                text = self._text[page]
                lo, hi = text.word_bounds(idx) if self._click_count == 2 else text.line_bounds(idx)
                self._sel = ((page, lo), (page, hi))
                drag = {"mode": "done"}           # nothing more to do until the button comes up
                self.copy_selection(QClipboard.Selection)
            elif event.modifiers() & Qt.ShiftModifier and self._sel is not None:
                self._sel = (self._sel[0], (page, idx))
            else:
                self._sel = ((page, idx), (page, idx))
            self.viewport().setCursor(Qt.IBeamCursor)
            self.viewport().update()
            return drag
        # empty area: pan
        self.clear_selection()
        self.viewport().setCursor(Qt.ClosedHandCursor)
        return {"mode": "pan", "start": pos, "grab": self._grab(pos), "trail": [(t, pos)]}

    def mouseDoubleClickEvent(self, event):
        self.mousePressEvent(event)      # click counting happens in mousePressEvent

    def mouseMoveEvent(self, event):
        pos = event.position()
        drag = self._drag
        if drag is None:
            if self._rects:
                hit = self._hit(pos)
                shape = Qt.OpenHandCursor
                if self._handle_at(pos) is not None:
                    shape = Qt.SizeHorCursor
                elif hit and hit[0] == "link":
                    shape = Qt.PointingHandCursor
                elif hit and hit[0] == "text":
                    shape = Qt.IBeamCursor
                self.viewport().setCursor(shape)
            return
        if drag["mode"] == "link":
            if (pos - drag["start"]).manhattanLength() > 5:
                drag["mode"] = "pan"
                drag["trail"] = [(event.timestamp(), pos)]
                self.viewport().setCursor(Qt.ClosedHandCursor)
            else:
                return
        if drag["mode"] == "pan":
            # the grabbed spot follows the pointer
            self._place(drag["grab"], pos)
            drag["trail"] = (drag["trail"] + [(event.timestamp(), pos)])[-6:]
        elif drag["mode"] == "select":
            target = pos + drag.get("offset", QPointF())     # a grip aims at the character it sits on
            self._extend_selection(target)
            h = self.viewport().height()
            drag["edge"] = pos.y() - 30 if pos.y() < 30 else (pos.y() - (h - 30) if pos.y() > h - 30 else 0)
            drag["pos"] = target
            if drag["edge"] and not self._autoscroll.isActive():
                self._autoscroll.start()

    def _extend_selection(self, pos: QPointF):
        if self._sel is None:
            return
        target = self._nearest_char(pos)
        if target is not None and target != self._sel[1]:
            self._sel = (self._sel[0], target)
            self.viewport().update()

    def _do_autoscroll(self, frames):
        drag = self._drag
        if not drag or drag.get("mode") != "select" or not drag.get("edge"):
            self._autoscroll.stop()
            return
        self._glide(0, drag["edge"] * 0.6 * frames)
        self._extend_selection(drag["pos"])

    def mouseReleaseEvent(self, event):
        if self._drag is None or event.button() != self._drag["button"]:
            return super().mouseReleaseEvent(event)
        drag, self._drag = self._drag, None
        self._autoscroll.stop()
        if drag["mode"] == "link":
            self._follow_link(drag["link"])
        elif drag["mode"] == "select":
            a, b = self._sel
            if a == b and self._click_count == 1 and not drag.get("handle"):
                self._sel = None          # a plain click on text just clears
                self.viewport().update()
            else:
                self.copy_selection(QClipboard.Selection)
        elif drag["mode"] == "pan":
            trail = drag["trail"]
            if len(trail) >= 2 and event.timestamp() - trail[-1][0] < 60:
                dt = max(trail[-1][0] - trail[0][0], 10)
                v = (trail[-1][1] - trail[0][1]) / dt * anim.FRAME    # px per frame
                speed = math.hypot(v.x(), v.y())
                if speed > 90:
                    v *= 90 / speed
                if speed > 3:
                    self._velocity = v
                    self._kinetic.start()
        self.mouseMoveEvent(event)        # refresh cursor shape

    def _glide(self, dx, dy):
        """Scroll by part of a pixel if need be: what's left over is kept for the next step."""
        d = self._carry + QPointF(dx, dy)
        x, y = round(d.x()), round(d.y())
        self._carry = QPointF(d.x() - x, d.y() - y)
        self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + x)
        self.verticalScrollBar().setValue(self.verticalScrollBar().value() + y)

    def _do_kinetic(self, frames):
        self._velocity *= 0.93 ** frames
        if self._velocity.manhattanLength() < 0.5:
            self._kinetic.stop()
            return
        self._glide(-self._velocity.x() * frames, -self._velocity.y() * frames)

    def _follow_link(self, link):
        if link.get("kind") == LINK_URI and link.get("uri"):
            QDesktopServices.openUrl(QUrl(link["uri"]))
        elif link.get("page") is not None and link["page"] >= 0:
            self.go_to_page(link["page"], animate=False, y_pt=link.get("to_y"))

    def wheelEvent(self, event):
        if not self._rects:
            return
        self._kinetic.stop()
        if event.modifiers() & Qt.ControlModifier:
            steps = event.angleDelta().y() / 120
            self.zoom_by(1.12 ** steps, event.position())
            return
        self._flip.stop()
        hsb = self.horizontalScrollBar()
        # Touchpad: follow the fingers exactly. Touchpad scrolling always comes in gesture phases;
        # a mouse wheel's notches don't — on Wayland Qt still attaches a 15 px "pixel delta" to
        # them (and calls the mouse a touchpad), which scrolled 15 px per notch: far too slow.
        if not event.pixelDelta().isNull() and event.phase() != Qt.NoScrollPhase:
            d = event.pixelDelta()
            if event.modifiers() & Qt.ShiftModifier:
                d = QPointF(d.y(), d.x()).toPoint()
            hsb.setValue(hsb.value() - d.x())
            self._scroll_anim.stop()
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d.y())
            return
        d = event.angleDelta()
        if event.modifiers() & Qt.ShiftModifier:
            hsb.setValue(hsb.value() - round(d.y() / 120 * WHEEL_STEP))
            return
        if d.x():
            hsb.setValue(hsb.value() - round(d.x() / 120 * WHEEL_STEP))
        if d.y():
            self.scroll_by(-d.y() / 120 * WHEEL_STEP)

    def nudge(self, dx: float, dy: float):
        """Scroll by (dx, dy) px at once (a game controller's stick, a little every frame)."""
        if not self._rects:
            return
        self._kinetic.stop()
        self._flip.stop()
        self._scroll_anim.stop()
        self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + round(dx))
        self.verticalScrollBar().setValue(self.verticalScrollBar().value() + round(dy))

    # ------------------------------------------------------------------ keyboard

    def keyPressEvent(self, event):
        if not self._rects:
            return super().keyPressEvent(event)
        key, mods = event.key(), event.modifiers()
        vh = self.viewport().height()
        if key == Qt.Key_Down or key == Qt.Key_J:
            self.scroll_by(70)
        elif key == Qt.Key_Up or key == Qt.Key_K:
            self.scroll_by(-70)
        elif key == Qt.Key_PageDown or (key == Qt.Key_Space and not mods & Qt.ShiftModifier):
            self.scroll_by(vh * 0.9)
        elif key == Qt.Key_PageUp or key == Qt.Key_Space:
            self.scroll_by(-vh * 0.9)
        elif key == Qt.Key_Home:
            self.scroll_to(0)
        elif key == Qt.Key_End:
            self.scroll_to(self.verticalScrollBar().maximum())
        elif key in (Qt.Key_Right, Qt.Key_Left):
            self.flip(1 if key == Qt.Key_Right else -1)
        elif key == Qt.Key_Escape and self._sel is not None:
            self.clear_selection()
        else:
            return super().keyPressEvent(event)

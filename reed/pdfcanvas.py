"""Continuous-scroll PDF view with text selection and drag-to-pan."""
import bisect
import math
from collections import OrderedDict

import pymupdf
from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QImage, QPainter, QPixmap, QClipboard
from PySide6.QtWidgets import QAbstractScrollArea, QFrame

GAP = 18            # vertical space between pages (px)
MARGIN = 32         # horizontal space around pages (px)
MIN_ZOOM, MAX_ZOOM = 0.2, 6.0
MAX_PAGE_PIXELS = 24_000_000     # cap on a single rendered page
CACHE_PIXELS = 60_000_000        # total rendered pixels kept in memory
WHEEL_STEP = 110                 # px per mouse-wheel notch

SELECTION = QColor(138, 180, 255, 95)
SEARCH_HIT = QColor(255, 210, 80, 110)
SEARCH_CURRENT = QColor(255, 150, 40, 150)


class PageText:
    """Characters of one page in reading order, in display (rotated) PDF coordinates."""

    def __init__(self, page: pymupdf.Page):
        self.chars = []     # (x0, y0, x1, y1, char, line_no)
        mat = page.rotation_matrix if page.rotation else None
        raw = page.get_text(
            "rawdict",
            flags=pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_PRESERVE_LIGATURES | pymupdf.TEXT_MEDIABOX_CLIP,
        )
        line_no = 0
        for block in raw["blocks"]:
            if block.get("type") != 0:
                continue
            for line in block["lines"]:
                for span in line["spans"]:
                    for ch in span["chars"]:
                        r = pymupdf.Rect(ch["bbox"])
                        if mat is not None:
                            r = r * mat
                        self.chars.append((r.x0, r.y0, r.x1, r.y1, ch["c"], line_no))
                line_no += 1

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
        return lo, hi

    def line_bounds(self, i: int):
        line = self.chars[i][5]
        lo = hi = i
        while lo > 0 and self.chars[lo - 1][5] == line:
            lo -= 1
        while hi < len(self.chars) - 1 and self.chars[hi + 1][5] == line:
            hi += 1
        return lo, hi

    def text(self, lo: int, hi: int) -> str:
        out, prev_line = [], None
        for x0, y0, x1, y1, c, line in self.chars[lo:hi + 1]:
            if prev_line is not None and line != prev_line:
                out.append("\n")
            out.append(c)
            prev_line = line
        return "".join(out)

    def rects(self, lo: int, hi: int):
        """Merged highlight rectangles, one per line segment."""
        rects, cur, cur_line = [], None, None
        for x0, y0, x1, y1, _, line in self.chars[lo:hi + 1]:
            if cur is not None and line == cur_line:
                cur = [min(cur[0], x0), min(cur[1], y0), max(cur[2], x1), max(cur[3], y1)]
            else:
                if cur is not None:
                    rects.append(cur)
                cur, cur_line = [x0, y0, x1, y1], line
        if cur is not None:
            rects.append(cur)
        return rects


class PdfCanvas(QAbstractScrollArea):
    pageChanged = Signal(int)        # 0-based page nearest the top of the view
    zoomChanged = Signal(float)
    layoutChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.StrongFocus)
        self.viewport().setMouseTracking(True)
        self.viewport().setAutoFillBackground(False)     # let the window backdrop (or black mode) show through
        self.viewport().setCursor(Qt.OpenHandCursor)

        self.doc = None
        self.night = False
        self._sizes = []         # page sizes in points
        self._rects = []         # page rects in canvas pixels
        self._tops = []
        self._zoom = 1.0
        self._fit = "width"      # "width", "page" or None (free zoom)
        self._cache = OrderedDict()   # page -> (key, QPixmap)
        self._cache_pixels = 0
        self._pending = []
        self._text = {}
        self._links = {}
        self._current_page = -1

        self._sel = None         # ((page, idx), (page, idx)) anchor/cursor
        self._drag = None        # dict describing the active mouse gesture
        self._click_count = 0
        self._last_click = (0, QPointF())

        self._query = ""
        self._hits = {}          # page -> list of rects
        self._cur_hit = None     # (page, index)

        self._render_timer = QTimer(self, singleShot=True, interval=0)
        self._render_timer.timeout.connect(self._render_next)
        self._scroll_anim = QPropertyAnimation(self.verticalScrollBar(), b"value", self)
        self._scroll_anim.setDuration(170)
        self._scroll_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._autoscroll = QTimer(self, interval=16)
        self._autoscroll.timeout.connect(self._do_autoscroll)
        self._kinetic = QTimer(self, interval=16)
        self._kinetic.timeout.connect(self._do_kinetic)
        self._velocity = QPointF()
        self.verticalScrollBar().valueChanged.connect(self._on_scroll)
        self.horizontalScrollBar().valueChanged.connect(self.viewport().update)

    # ------------------------------------------------------------------ document

    def open(self, doc: pymupdf.Document):
        self.close()
        self.doc = doc
        self._sizes = [(r.width, r.height) for r in (doc[i].rect for i in range(doc.page_count))]
        self._fit = "width"
        self._relayout()
        self.verticalScrollBar().setValue(0)
        self._on_scroll()

    def close(self):
        self._render_timer.stop()
        self._kinetic.stop()
        self._scroll_anim.stop()
        if self.doc is not None:
            self.doc.close()
        self.doc = None
        self._sizes, self._rects, self._tops = [], [], []
        self._cache.clear()
        self._cache_pixels = 0
        self._pending = []
        self._text.clear()
        self._links.clear()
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

    def set_night(self, on: bool):
        self.night = on
        self.viewport().update()

    # ------------------------------------------------------------------ layout

    def _relayout(self):
        vw, vh = self.viewport().width(), self.viewport().height()
        if not self._sizes:
            self.verticalScrollBar().setRange(0, 0)
            self.horizontalScrollBar().setRange(0, 0)
            return
        max_w = max(w for w, h in self._sizes)
        max_h = max(h for w, h in self._sizes)
        if self._fit == "width":
            self._zoom = (vw - 2 * MARGIN) / max_w
        elif self._fit == "page":
            self._zoom = min((vw - 2 * MARGIN) / max_w, (vh - 2 * GAP) / max_h)
        self._zoom = min(max(self._zoom, MIN_ZOOM), MAX_ZOOM)
        z = self._zoom
        content_w = max(vw, max_w * z + 2 * MARGIN)
        self._rects, self._tops = [], []
        y = GAP
        for w, h in self._sizes:
            pw, ph = w * z, h * z
            self._rects.append(QRectF((content_w - pw) / 2, y, pw, ph))
            self._tops.append(y)
            y += ph + GAP
        content_h = y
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

    def _page_at_y(self, y: float) -> int:
        return min(max(bisect.bisect_right(self._tops, y) - 1, 0), len(self._tops) - 1)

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
        self.verticalScrollBar().setValue(round(r.top() + frac * r.height()))

    def resizeEvent(self, event):
        page, frac = self.position()
        super().resizeEvent(event)
        self._relayout()
        self.set_position(page, frac)

    # ------------------------------------------------------------------ zoom

    def set_fit(self, mode):
        self._kinetic.stop()
        page, frac = self.position()
        self._fit = mode
        self._relayout()
        self.set_position(page, frac)

    def set_zoom(self, zoom: float, anchor: QPointF = None):
        if not self._rects:
            return
        self._kinetic.stop()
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
        y = r.top() - GAP / 2 if y_pt is None else r.top() + y_pt * self._zoom - 40
        self.scroll_to(y, animate)

    def next_page(self):
        y = self.verticalScrollBar().value() + GAP
        self.go_to_page(self._page_at_y(y) + 1, animate=True)

    def prev_page(self):
        vsb = self.verticalScrollBar()
        i = self._page_at_y(vsb.value() + GAP)
        if vsb.value() > self._rects[i].top() - GAP / 2 + 2:
            self.go_to_page(i, animate=True)     # back to the top of this page first
        else:
            self.go_to_page(i - 1, animate=True)

    # ------------------------------------------------------------------ rendering

    def _cache_key(self):
        return round(self._zoom, 4), self.devicePixelRatioF(), self.night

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
        if not self._rects:
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        ox, oy = self.horizontalScrollBar().value(), self.verticalScrollBar().value()
        key = self._cache_key()
        visible = self._visible_pages()
        wanted = []
        paper = QColor(36, 38, 46) if self.night else QColor(250, 250, 248)
        for i in visible:
            r = self._rects[i].translated(-ox, -oy)
            for k, a in ((6, 18), (3, 30), (1, 50)):     # soft shadow
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, a))
                p.drawRoundedRect(r.adjusted(-k, -k + 2, k, k + 2), k + 2, k + 2)
            cached = self._cache.get(i)
            if cached is not None:
                self._cache.move_to_end(i)
                p.drawPixmap(r, cached[1], QRectF(cached[1].rect()))
            else:
                p.fillRect(r, paper)
            if cached is None or cached[0] != key:
                wanted.append(i)
            self._paint_overlays(p, i, r)
        # prefetch neighbours once the visible pages are sharp
        if not wanted and visible:
            for i in (visible[-1] + 1, visible[0] - 1):
                if 0 <= i < len(self._rects):
                    c = self._cache.get(i)
                    if c is None or c[0] != key:
                        wanted.append(i)
                        break
        self._pending = wanted
        if wanted and not self._render_timer.isActive():
            self._render_timer.start()

    def _paint_overlays(self, p: QPainter, i: int, r: QRectF):
        z = self._zoom

        def to_view(x0, y0, x1, y1):
            return QRectF(r.left() + x0 * z, r.top() + y0 * z, (x1 - x0) * z, (y1 - y0) * z)

        for k, hit in enumerate(self._hits.get(i, ())):
            color = SEARCH_CURRENT if self._cur_hit == (i, k) else SEARCH_HIT
            p.fillRect(to_view(*hit), color)
        rng = self._selection_range(i)
        if rng is not None:
            for rect in self._text[i].rects(*rng):
                p.fillRect(to_view(*rect).adjusted(-1, 0, 1, 0), SELECTION)

    def _render_next(self):
        if not self._pending or self.doc is None:
            return
        self._render_page(self._pending.pop(0))

    def render_visible_now(self):
        """Render the pages in view synchronously, so the first frame shown is already sharp."""
        if self.doc is None:
            return
        key = self._cache_key()
        for i in self._visible_pages():
            cached = self._cache.get(i)
            if cached is None or cached[0] != key:
                self._render_page(i)

    def _render_page(self, i: int):
        key = self._cache_key()
        zoom, dpr, night = key
        w, h = self._sizes[i]
        scale = zoom * dpr
        if w * h * scale * scale > MAX_PAGE_PIXELS:
            scale = math.sqrt(MAX_PAGE_PIXELS / (w * h))
        pix = self.doc[i].get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        if night:
            img.invertPixels()
            painter = QPainter(img)
            painter.setCompositionMode(QPainter.CompositionMode_Lighten)
            painter.fillRect(img.rect(), QColor(30, 32, 40))
            painter.setCompositionMode(QPainter.CompositionMode_Darken)
            painter.fillRect(img.rect(), QColor(222, 224, 230))
            painter.end()
        pm = QPixmap.fromImage(img)
        old = self._cache.pop(i, None)
        if old is not None:
            self._cache_pixels -= old[1].width() * old[1].height()
        self._cache[i] = (key, pm)
        self._cache_pixels += pm.width() * pm.height()
        visible = set(self._visible_pages())
        for j in list(self._cache):
            if self._cache_pixels <= CACHE_PIXELS:
                break
            if j in visible:
                continue
            _, old_pm = self._cache.pop(j)
            self._cache_pixels -= old_pm.width() * old_pm.height()
        self.viewport().update()

    # ------------------------------------------------------------------ text & hit testing

    def page_text(self, i: int) -> PageText:
        t = self._text.get(i)
        if t is None:
            t = self._text[i] = PageText(self.doc[i])
        return t

    def page_links(self, i: int):
        links = self._links.get(i)
        if links is None:
            page = self.doc[i]
            mat = page.rotation_matrix if page.rotation else None
            links = []
            for link in page.get_links():
                r = link["from"] * mat if mat is not None else link["from"]
                links.append((r, link))
            self._links[i] = links
        return links

    def _locate(self, pos: QPointF):
        """Map a viewport point to (page, x_pt, y_pt, inside_page)."""
        x = pos.x() + self.horizontalScrollBar().value()
        y = pos.y() + self.verticalScrollBar().value()
        i = self._page_at_y(y)
        # in the gap below a page, snap to whichever page is closer
        if y > self._rects[i].bottom() and i + 1 < len(self._rects):
            if y - self._rects[i].bottom() > self._rects[i + 1].top() - y:
                i += 1
        r = self._rects[i]
        return i, (x - r.left()) / self._zoom, (y - r.top()) / self._zoom, r.contains(x, y)

    def _hit(self, pos: QPointF):
        """What lies under the pointer: ('link', ...), ('text', page, idx) or None."""
        if not self._rects:
            return None
        i, x, y, inside = self._locate(pos)
        if not inside:
            return None
        for r, link in self.page_links(i):
            if r.contains(x, y):
                return "link", link
        idx = self.page_text(i).char_at(x, y)
        if idx is not None:
            return "text", i, idx
        return None

    def _nearest_char(self, pos: QPointF):
        i, x, y, _ = self._locate(pos)
        idx = self.page_text(i).nearest(x, y)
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

    def has_selection(self) -> bool:
        return self._sel is not None

    def selected_text(self) -> str:
        sel = self._ordered_selection()
        if sel is None:
            return ""
        parts = []
        for page in range(sel[0][0], sel[1][0] + 1):
            self.page_text(page)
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
        n = len(self.page_text(i).chars)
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
        self._query = ""
        self._hits = {}
        self._cur_hit = None
        self.viewport().update()

    def find(self, query: str, forward: bool = True) -> bool:
        """Jump to the next/previous occurrence of query. Returns False if none exists."""
        if not self._rects or not query:
            self.clear_search()
            return False
        if query != self._query:
            self._query, self._hits, self._cur_hit = query, {}, None
        n = len(self._rects)
        if self._cur_hit is not None:
            page, k = self._cur_hit
            k = k + 1 if forward else k - 1
        else:
            page = self.current_page()
            k = 0 if forward else None
        for step in range(n + 1):
            hits = self._page_hits(page)
            if k is None:
                k = len(hits) - 1
            if 0 <= k < len(hits):
                self._cur_hit = (page, k)
                self._reveal_hit()
                return True
            page = (page + (1 if forward else -1)) % n
            k = 0 if forward else None
        self._cur_hit = None
        self.viewport().update()
        return False

    def _page_hits(self, i: int):
        hits = self._hits.get(i)
        if hits is None:
            page = self.doc[i]
            mat = page.rotation_matrix if page.rotation else None
            hits = []
            for r in page.search_for(self._query):
                if mat is not None:
                    r = r * mat
                hits.append((r.x0, r.y0, r.x1, r.y1))
            self._hits[i] = hits
        return hits

    def _reveal_hit(self):
        page, k = self._cur_hit
        x0, y0, x1, y1 = self._hits[page][k]
        r = self._rects[page]
        top = r.top() + y0 * self._zoom
        vsb = self.verticalScrollBar()
        vh = self.viewport().height()
        if not (vsb.value() + 60 < top < vsb.value() + vh - 80):
            self.scroll_to(top - vh / 3)
        hsb = self.horizontalScrollBar()
        left = r.left() + x0 * self._zoom
        if not (hsb.value() < left < hsb.value() + self.viewport().width() - 40):
            hsb.setValue(round(left - self.viewport().width() / 3))
        self.viewport().update()

    # ------------------------------------------------------------------ mouse

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton or not self._rects:
            return super().mousePressEvent(event)
        self._kinetic.stop()
        self._scroll_anim.stop()
        pos = event.position()
        # multi-click detection (double = word, triple = line)
        t = event.timestamp()
        last_t, last_pos = self._last_click
        if t - last_t < QGuiApplication.styleHints().mouseDoubleClickInterval() and \
                (pos - last_pos).manhattanLength() < 6:
            self._click_count += 1
        else:
            self._click_count = 1
        self._last_click = (t, pos)

        hit = self._hit(pos)
        if hit and hit[0] == "link":
            self._drag = {"mode": "link", "link": hit[1], "start": pos,
                          "h": self.horizontalScrollBar().value(), "v": self.verticalScrollBar().value()}
            return
        if hit and hit[0] == "text":
            _, page, idx = hit
            if self._click_count >= 2:
                text = self.page_text(page)
                lo, hi = text.word_bounds(idx) if self._click_count == 2 else text.line_bounds(idx)
                self._sel = ((page, lo), (page, hi))
                self._drag = None
                self.copy_selection(QClipboard.Selection)
            elif event.modifiers() & Qt.ShiftModifier and self._sel is not None:
                self._sel = (self._sel[0], (page, idx))
                self._drag = {"mode": "select"}
            else:
                self._sel = ((page, idx), (page, idx))
                self._drag = {"mode": "select"}
            self.viewport().setCursor(Qt.IBeamCursor)
            self.viewport().update()
            return
        # empty area: pan
        self.clear_selection()
        self._drag = {"mode": "pan", "start": pos, "h": self.horizontalScrollBar().value(),
                      "v": self.verticalScrollBar().value(), "trail": [(t, pos)]}
        self.viewport().setCursor(Qt.ClosedHandCursor)

    def mouseDoubleClickEvent(self, event):
        self.mousePressEvent(event)      # click counting happens in mousePressEvent

    def mouseMoveEvent(self, event):
        pos = event.position()
        drag = self._drag
        if drag is None:
            if self._rects:
                hit = self._hit(pos)
                shape = Qt.OpenHandCursor
                if hit and hit[0] == "link":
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
            d = pos - drag["start"]
            self.horizontalScrollBar().setValue(round(drag["h"] - d.x()))
            self.verticalScrollBar().setValue(round(drag["v"] - d.y()))
            drag["trail"] = (drag["trail"] + [(event.timestamp(), pos)])[-6:]
        elif drag["mode"] == "select":
            self._extend_selection(pos)
            h = self.viewport().height()
            drag["edge"] = pos.y() - 30 if pos.y() < 30 else (pos.y() - (h - 30) if pos.y() > h - 30 else 0)
            drag["pos"] = pos
            if drag["edge"] and not self._autoscroll.isActive():
                self._autoscroll.start()

    def _extend_selection(self, pos: QPointF):
        if self._sel is None:
            return
        target = self._nearest_char(pos)
        if target is not None and target != self._sel[1]:
            self._sel = (self._sel[0], target)
            self.viewport().update()

    def _do_autoscroll(self):
        drag = self._drag
        if not drag or drag.get("mode") != "select" or not drag.get("edge"):
            self._autoscroll.stop()
            return
        vsb = self.verticalScrollBar()
        vsb.setValue(vsb.value() + round(drag["edge"] * 0.6))
        self._extend_selection(drag["pos"])

    def mouseReleaseEvent(self, event):
        drag, self._drag = self._drag, None
        self._autoscroll.stop()
        if drag is None:
            return super().mouseReleaseEvent(event)
        if drag["mode"] == "link":
            self._follow_link(drag["link"])
        elif drag["mode"] == "select":
            a, b = self._sel
            if a == b and self._click_count == 1:
                self._sel = None          # a plain click on text just clears
                self.viewport().update()
            else:
                self.copy_selection(QClipboard.Selection)
        elif drag["mode"] == "pan":
            trail = drag["trail"]
            if len(trail) >= 2 and event.timestamp() - trail[-1][0] < 60:
                dt = max(trail[-1][0] - trail[0][0], 10)
                v = (trail[-1][1] - trail[0][1]) / dt * 16    # px per frame
                speed = math.hypot(v.x(), v.y())
                if speed > 90:
                    v *= 90 / speed
                if speed > 3:
                    self._velocity = v
                    self._kinetic.start()
        self.mouseMoveEvent(event)        # refresh cursor shape

    def _do_kinetic(self):
        self._velocity *= 0.93
        if self._velocity.manhattanLength() < 0.5:
            self._kinetic.stop()
            return
        hsb, vsb = self.horizontalScrollBar(), self.verticalScrollBar()
        hsb.setValue(round(hsb.value() - self._velocity.x()))
        vsb.setValue(round(vsb.value() - self._velocity.y()))

    def _follow_link(self, link):
        kind = link.get("kind")
        if kind == pymupdf.LINK_URI and link.get("uri"):
            QDesktopServices.openUrl(QUrl(link["uri"]))
        elif link.get("page", -1) >= 0:
            to = link.get("to")
            self.go_to_page(link["page"], animate=False, y_pt=to.y if to is not None else None)

    def wheelEvent(self, event):
        if not self._rects:
            return
        self._kinetic.stop()
        if event.modifiers() & Qt.ControlModifier:
            steps = event.angleDelta().y() / 120
            self.zoom_by(1.12 ** steps, event.position())
            return
        hsb = self.horizontalScrollBar()
        if not event.pixelDelta().isNull():          # touchpad: follow fingers exactly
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

    # ------------------------------------------------------------------ keyboard

    def keyPressEvent(self, event):
        if not self._rects:
            return super().keyPressEvent(event)
        key, mods = event.key(), event.modifiers()
        vh = self.viewport().height()
        hsb = self.horizontalScrollBar()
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
            if hsb.maximum() > 0 and not mods & Qt.ControlModifier:
                hsb.setValue(hsb.value() + (70 if key == Qt.Key_Right else -70))
            elif key == Qt.Key_Right:
                self.next_page()
            else:
                self.prev_page()
        elif key == Qt.Key_Escape and self._sel is not None:
            self.clear_selection()
        else:
            return super().keyPressEvent(event)

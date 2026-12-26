"""Background process that does all the PDF work (MuPDF), so the window never waits on it.

PyMuPDF can't be used from several threads, so the heavy lifting runs in its own
process. The window sends small request dicts over a pipe and gets results back:

  open    {path, password}            → opened {path, ok, needs_pass, error, sizes, toc, title, reflowable}
  want    {path, items: [[page, scale, clip]], visible: [page]}
                                      → rendered {path, page, scale, clip, x, y, picture}  (one per item)
                                        clip is None for a whole page, or (x0, y0, x1, y1) in page points;
                                        x, y: where the picture starts on the page, in its own pixels
  text    {path, pages}               → text {path, page, chars, links}                      (one per page)
  search  {path, sid, query, page, forward}
                                      → searching {sid, page} … then found {sid, page, rects} / notfound {sid}
  thumb   {path, width}               → thumb {path, ok, picture}
  close   {path}

"picture": the reply is followed by the picture's raw bytes (w × h, RGB, stride bytes a row); the window's side
(renderclient) turns them into msg["image"].

"want" and "text" *replace* the previous request, so when you zoom or scroll on,
pages that are no longer needed are simply never rendered. Renders go first,
then text, then search (in small steps), then thumbnails.

This module must not import Qt: it's started with multiprocessing's "spawn".
"""
import ctypes
import gc
import io
import time
from collections import OrderedDict

import pymupdf
from pymupdf import mupdf

MAX_PAGE_PIXELS = 24_000_000
SEARCH_STEP = 8          # pages searched before checking for more urgent work
MAX_OPEN_DOCS = 3
# Some PDFs make MuPDF hold a huge amount of memory for as long as they're open — e.g. in Harrison's
# 22nd edition about 1 page in 30 has a ~190 KB picture whose data inflates to ~1 GB when decoded.
# When this process is past the limit and has nothing to do, it closes its documents (they reopen by
# themselves on the next request, in ~0.1 s) and hands the memory back to the system — as soon as the
# page that caused it is off screen; while it's still visible the memory is kept, so zooming it stays
# fast. Growth with no known cause is recycled at most once per RECYCLE_EVERY seconds.
MEMORY_LIMIT_MB = 600
HEAVY_PAGE_MB = 300
RECYCLE_EVERY = 20.0
REFLOW_RECT = pymupdf.Rect(0, 0, 520, 720)      # page size (points) that e-books are laid out into
REFLOW_FONT = 12                                # ... and their base font size


def open_fast(path: str, password: str = None) -> pymupdf.Document:
    """Open any supported file as a paged document, minus the parts that only slow rendering down.

    E-books (EPUB, MOBI, FB2) have no pages of their own, so they're laid out into fixed
    pages first; the layout never changes, so a saved reading position always points at
    the same place. WebP isn't known to MuPDF, so it's converted to PNG in memory.

    Tagged PDFs carry an accessibility "structure tree"; MuPDF consults it for every
    marked-content run while drawing, which can take seconds per page in big books.
    We never use it, so detach it from this in-memory copy (the file isn't changed).
    """
    if path.lower().endswith(".webp"):
        from PIL import Image
        buf = io.BytesIO()
        Image.open(path).convert("RGBA").save(buf, "PNG")
        return pymupdf.open(stream=buf.getvalue(), filetype="png")
    doc = pymupdf.open(path)
    if doc.is_reflowable:
        doc.layout(REFLOW_RECT, fontsize=REFLOW_FONT)
    if doc.needs_pass and password:
        doc.authenticate(password)
    if doc.is_pdf and not doc.needs_pass:
        try:
            cat = doc.pdf_catalog()
            if doc.xref_get_key(cat, "StructTreeRoot")[0] != "null":
                doc.xref_set_key(cat, "StructTreeRoot", "null")
        except Exception:
            pass
    return doc


def rss_mb() -> int:
    try:
        with open("/proc/self/statm") as f:
            return int(f.read().split()[1]) * 4096 // 2**20
    except (OSError, ValueError, IndexError):
        return 0


def release_memory():
    pymupdf.TOOLS.store_shrink(100)
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)       # glibc keeps freed memory otherwise
    except (OSError, AttributeError):
        pass


def page_chars(page: pymupdf.Page):
    """Characters in reading order as (x0, y0, x1, y1, char, line_no), in displayed page coordinates."""
    chars = []
    mat = page.rotation_matrix if page.rotation else None
    raw = page.get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_PRESERVE_LIGATURES
                        | pymupdf.TEXT_MEDIABOX_CLIP)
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
                    chars.append((r.x0, r.y0, r.x1, r.y1, ch["c"], line_no))
            line_no += 1
    return chars


def contents(doc: pymupdf.Document, sizes):
    """The outline as [level, title, page (1-based, -1 if it has none), y of the heading in points or None].
    Walked by hand: get_toc(simple=False) also gives the heading's place, but takes seconds in big books."""
    out = []

    def walk(item, level):
        while item and item.this.m_internal:          # (how get_toc itself spots the end / no outline at all)
            page = item.page if item.page is not None and 0 <= item.page < len(sizes) else -1
            y = item.y if page >= 0 and not item.is_external else None
            if y is None or not (0 < y < sizes[page][1]):     # (NaN fails this too)
                y = None
            out.append([level, item.title or "", page + 1 if page >= 0 else -1, y])
            if item.down:
                walk(item.down, level + 1)
            item = item.next

    walk(doc.outline, 1)
    return out


def page_sizes(doc: pymupdf.Document):
    """Every page's (width, height) in points, as displayed (rotated). In a PDF they're read straight from the page
    entries: loading each page just to measure it (its links, annotations…) took seconds in big books."""
    if not doc.is_pdf:
        return [(page.rect.width, page.rect.height) for page in doc]
    pdf, sizes = pymupdf._as_pdf_document(doc), []
    for i in range(doc.page_count):
        try:
            box, ctm = mupdf.FzRect(), mupdf.FzMatrix()
            mupdf.pdf_page_obj_transform(mupdf.pdf_lookup_page_obj(pdf, i), box, ctm)
            r = mupdf.fz_transform_rect(box, ctm)
            sizes.append((r.x1 - r.x0, r.y1 - r.y0))
        except Exception:                       # (a damaged page entry)
            r = doc[i].rect
            sizes.append((r.width, r.height))
    return sizes


def page_links(page: pymupdf.Page):
    mat = page.rotation_matrix if page.rotation else None
    links = []
    for link in page.get_links():
        r = link["from"] * mat if mat is not None else link["from"]
        to = link.get("to")
        links.append({"rect": (r.x0, r.y0, r.x1, r.y1), "kind": link.get("kind"), "page": link.get("page", -1),
                      "uri": link.get("uri"), "to_y": to.y if to is not None else None})
    return links


class Worker:
    def __init__(self, conn):
        self.conn = conn
        self.docs = OrderedDict()
        self.passwords = {}      # every document opened, so it can be reopened after a memory recycle
        self.last_recycle = 0.0
        self.heavy = set()       # (path, page) whose rendering made this process balloon
        self.visible = set()     # (path, page) the reader currently shows
        self.renders = []        # [(path, page, scale, clip)]
        self.texts = []          # [(path, page)]
        self.search = None
        self.thumbs = []

    def doc(self, path):
        doc = self.docs.get(path)
        if doc is None and path in self.passwords:          # closed to free memory: reopen quietly
            try:
                doc = self.docs[path] = open_fast(path, self.passwords[path])
            except Exception:
                return None
        if doc is not None:
            self.docs.move_to_end(path)
        return doc

    def recycle_if_big(self):
        if rss_mb() < MEMORY_LIMIT_MB or self.heavy & self.visible:
            return
        if not self.heavy and time.monotonic() - self.last_recycle < RECYCLE_EVERY:
            return
        self.heavy.clear()
        self.last_recycle = time.monotonic()
        while self.docs:
            self.docs.popitem()[1].close()
        release_memory()

    # ------------------------------------------------------------------ requests

    def handle(self, msg):
        op = msg["op"]
        if op == "open":
            self.open(msg)
        elif op == "want":
            self.renders = [(msg["path"], p, scale, clip) for p, scale, clip in msg["items"]]
            self.visible = {(msg["path"], p) for p in msg.get("visible", [it[0] for it in msg["items"]])}
        elif op == "text":
            self.texts = [(msg["path"], p) for p in msg["pages"]]
        elif op == "search":
            self.search = dict(msg, checked=0)
        elif op == "cancel_search":
            self.search = None
        elif op == "thumb":
            self.thumbs.append(msg)
        elif op == "close":
            path = msg["path"]
            self.renders = [r for r in self.renders if r[0] != path]
            self.visible = {v for v in self.visible if v[0] != path}
            self.texts = [t for t in self.texts if t[0] != path]
            if self.search and self.search["path"] == path:
                self.search = None
        elif op == "quit":
            raise SystemExit

    def open(self, msg):
        path = msg["path"]
        reply = {"op": "opened", "path": path, "ok": False, "needs_pass": False, "error": ""}
        try:
            doc = self.doc(path)
            if doc is None or msg.get("password"):
                doc = open_fast(path, msg.get("password"))
            if doc.needs_pass:
                reply["needs_pass"] = True
                self.conn.send(reply)
                return
            self.docs[path] = doc
            self.passwords[path] = msg.get("password")
            self.docs.move_to_end(path)
            while len(self.docs) > MAX_OPEN_DOCS:
                old, d = self.docs.popitem(last=False)
                d.close()
                self.passwords.pop(old, None)
            if doc.is_reflowable:        # every page has the layout's size
                sizes = [(REFLOW_RECT.width, REFLOW_RECT.height)] * doc.page_count
            else:
                sizes = page_sizes(doc)
            reply.update(ok=True, sizes=sizes, toc=contents(doc, sizes), reflowable=doc.is_reflowable,
                         title=(doc.metadata or {}).get("title") or "")
        except Exception as exc:
            reply["error"] = str(exc)
        self.conn.send(reply)

    # ------------------------------------------------------------------ work

    def render_one(self):
        path, pno, scale, clip = self.renders.pop(0)
        doc = self.doc(path)
        if doc is None or not 0 <= pno < doc.page_count:
            return
        page = doc[pno]
        area = pymupdf.Rect(clip) if clip else page.rect
        s = scale
        if area.width * area.height * s * s > MAX_PAGE_PIXELS:
            s = (MAX_PAGE_PIXELS / (area.width * area.height)) ** 0.5
        before = rss_mb()
        try:
            pix = page.get_pixmap(matrix=pymupdf.Matrix(s, s), clip=area if clip else None, alpha=False)
        except Exception:
            return
        if rss_mb() - before > HEAVY_PAGE_MB:
            self.heavy.add((path, pno))
        self.send_picture({"op": "rendered", "path": path, "page": pno, "scale": scale, "clip": clip,
                           "x": pix.x, "y": pix.y}, pix)

    def send_picture(self, msg, pix):
        """msg, then pix's bytes on their own (the window's reader thread takes them in without holding it up)."""
        self.conn.send(dict(msg, w=pix.width, h=pix.height, stride=pix.stride, picture=True))
        self.conn.send_bytes(pix.samples_mv)

    def text_one(self):
        path, pno = self.texts.pop(0)
        doc = self.doc(path)
        if doc is None or not 0 <= pno < doc.page_count:
            return
        page = doc[pno]
        try:
            chars, links = page_chars(page), page_links(page)
        except Exception:
            chars, links = [], []
        self.conn.send({"op": "text", "path": path, "page": pno, "chars": chars, "links": links})

    def search_step(self):
        s = self.search
        doc = self.doc(s["path"])
        if doc is None:
            self.search = None
            return
        n = doc.page_count
        for _ in range(SEARCH_STEP):
            if s["checked"] >= n:
                self.conn.send({"op": "notfound", "sid": s["sid"]})
                self.search = None
                return
            pno = s["page"] % n
            page = doc[pno]
            mat = page.rotation_matrix if page.rotation else None
            try:
                hits = page.search_for(s["query"])
            except Exception:
                hits = []
            if hits:
                rects = []
                for r in hits:
                    if mat is not None:
                        r = r * mat
                    rects.append((r.x0, r.y0, r.x1, r.y1))
                self.conn.send({"op": "found", "sid": s["sid"], "page": pno, "rects": rects})
                self.search = None
                return
            s["checked"] += 1
            s["page"] = pno + (1 if s["forward"] else -1)
        self.conn.send({"op": "searching", "sid": s["sid"], "page": s["page"] % n, "checked": s["checked"],
                        "total": n})

    def thumb_one(self):
        msg = self.thumbs.pop(0)
        reply, pix = {"op": "thumb", "path": msg["path"], "ok": False}, None
        try:
            with open_fast(msg["path"]) as doc:
                if not doc.needs_pass and doc.page_count:
                    page = doc[0]
                    s = msg.get("width", 180) / page.rect.width
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(s, s), alpha=False)
                    reply["ok"] = True
        except Exception:
            pass
        if reply["ok"]:
            self.send_picture(reply, pix)
        else:
            self.conn.send(reply)

    def run(self):
        while True:
            idle = not (self.renders or self.texts or self.search or self.thumbs)
            if idle:
                self.recycle_if_big()
                if not self.conn.poll(2.0 if rss_mb() >= MEMORY_LIMIT_MB else None):
                    continue                           # still big: try again when the wait is over
                self.handle(self.conn.recv())          # sleep until there's something to do
            while self.conn.poll():
                self.handle(self.conn.recv())
            if self.renders:
                self.render_one()
            elif self.texts:
                self.text_one()
            elif self.search:
                self.search_step()
            elif self.thumbs:
                self.thumb_one()


def main(conn):
    try:
        Worker(conn).run()
    except (EOFError, BrokenPipeError, KeyboardInterrupt, SystemExit):
        pass

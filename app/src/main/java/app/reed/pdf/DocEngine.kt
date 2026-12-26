package app.reed.pdf

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.RectF
import android.os.Handler
import android.os.Looper
import app.reed.data.Formats
import com.artifex.mupdf.fitz.ColorSpace
import com.artifex.mupdf.fitz.Document
import com.artifex.mupdf.fitz.Matrix
import com.artifex.mupdf.fitz.PDFObject
import com.artifex.mupdf.fitz.Page
import com.artifex.mupdf.fitz.Rect
import com.artifex.mupdf.fitz.android.AndroidDrawDevice
import java.io.ByteArrayOutputStream
import kotlin.math.sqrt

/** What the reader needs to know about an opened document. */
class DocInfo(
    val path: String,
    val sizes: List<FloatArray>,          // page sizes in points: [width, height]
    val title: String,
    val toc: List<TocEntry>,
    val reflowable: Boolean,
)

/** A contents entry: its page (-1 if none) and where its heading is on that page (points from the top, if known). */
class TocEntry(val level: Int, val title: String, val page: Int, val y: Float? = null)

class LinkInfo(val rect: RectF, val page: Int, val y: Float?, val uri: String?)

/** Characters of one page in reading order, in page points: x0,y0,x1,y1 per char + the char + its line. */
class PageText(val boxes: FloatArray, val chars: String, val lines: IntArray) {
    val size get() = chars.length
}

/**
 * All MuPDF work happens on one background thread (MuPDF documents aren't thread-safe), so the UI
 * never waits on it — the same design as the render worker in desktop reed.
 *
 * Render and text requests *replace* earlier ones: when you zoom or fling on, pages that are no
 * longer needed are simply never rendered. Order of work: open, renders, text, search, thumbnails.
 *
 * Some PDFs make MuPDF hold a huge amount of memory for as long as they're open — in Harrison's
 * 22nd edition about 1 page in 30 has a ~190 KB picture whose data inflates to ~1 GB when decoded.
 * The engine notes pages whose rendering makes native memory jump by [HEAVY_PAGE_MB]; once none of
 * them is on screen and there's nothing to do, it closes its documents (they reopen by themselves on
 * the next request, in ~0.1 s). While such a page is visible the memory is kept, so zooming stays fast.
 * (Native memory also holds the reader's page bitmaps, so only the jump is a reliable signal.)
 */
class DocEngine(
    private val post: (Runnable) -> Unit = Handler(Looper.getMainLooper())::post,
    private val renderer: (Page, Float, RectF?, Rect) -> Bitmap = testRenderer ?: ::androidRender,
    private val memoryMb: () -> Long = { android.os.Debug.getNativeHeapAllocatedSize() / (1 shl 20) },
) {
    class RenderItem(val page: Int, val scale: Float, val clip: RectF?)

    interface Listener {
        fun onRendered(path: String, page: Int, scale: Float, clip: RectF?, bitmap: Bitmap) {}
        fun onText(path: String, page: Int, text: PageText, links: List<LinkInfo>) {}
        fun onSearch(sid: Int, page: Int, hits: List<RectF>?, checked: Int, total: Int, done: Boolean) {}
    }

    var listener: Listener? = null

    private val lock = Object()
    private val docs = LinkedHashMap<String, Document>(4, 0.75f, true)
    private var opens = ArrayDeque<Pair<Pair<String, String?>, (Result<DocInfo>) -> Unit>>()
    private var renders = ArrayDeque<Pair<String, RenderItem>>()
    private var texts = ArrayDeque<Pair<String, Int>>()
    private var search: SearchTask? = null
    private val thumbs = ArrayDeque<Triple<String, Int, (Bitmap?) -> Unit>>()
    @Volatile private var running = true
    private val passwords = HashMap<String, String?>()     // every document opened, so it can be reopened after a recycle
    private val toClose = HashSet<String>()
    private val heavy = HashSet<Pair<String, Int>>()       // pages whose rendering made memory balloon
    private var visible = HashSet<Pair<String, Int>>()     // pages the reader shows right now
    /** How many times documents were closed to free memory (for tests). */
    @Volatile var recycles = 0; private set

    private class SearchTask(val path: String, val sid: Int, val query: String, var page: Int, val forward: Boolean, var checked: Int = 0)

    private val thread = Thread({ loop() }, "reed-mupdf").apply { isDaemon = true; start() }

    // ------------------------------------------------------------------ requests (any thread)

    fun open(path: String, password: String? = null, done: (Result<DocInfo>) -> Unit) =
        submit { opens.addLast((path to password) to done) }

    /** [visible] = the pages on screen (items only lists the ones that still need rendering). */
    fun want(path: String, items: List<RenderItem>, visible: List<Int> = items.map { it.page }) = submit {
        renders = ArrayDeque(renders.filter { it.first != path } + items.map { path to it })
        this.visible = HashSet(this.visible.filter { it.first != path } + visible.map { path to it })
    }

    fun wantText(path: String, pages: List<Int>) =
        submit { texts = ArrayDeque(texts.filter { it.first != path } + pages.map { path to it }) }

    fun search(path: String, sid: Int, query: String, start: Int, forward: Boolean) =
        submit { search = SearchTask(path, sid, query, start, forward) }

    fun cancelSearch() = submit { search = null }

    fun thumbnail(path: String, widthPx: Int, done: (Bitmap?) -> Unit) = submit { thumbs.addLast(Triple(path, widthPx, done)) }

    /** Stop work for a document and free it (reopening takes ~0.1 s even for huge books). */
    fun close(path: String) = submit {
        renders = ArrayDeque(renders.filter { it.first != path })
        texts = ArrayDeque(texts.filter { it.first != path })
        if (search?.path == path) search = null
        visible = HashSet(visible.filter { it.first != path })
        heavy.removeAll { it.first == path }
        passwords.remove(path)
        toClose += path                // destroyed by the engine thread, never while it's drawing from it
    }

    fun shutdown() = submit { running = false }

    private fun submit(change: () -> Unit) = synchronized(lock) { change(); lock.notifyAll() }

    // ------------------------------------------------------------------ the worker thread

    private fun loop() {
        while (running) {
            var task: (() -> Unit)? = null
            synchronized(lock) {
                closePending()
                while (running && opens.isEmpty() && renders.isEmpty() && texts.isEmpty() && search == null && thumbs.isEmpty()) {
                    closePending()
                    recycleIfBig()
                    lock.wait()
                }
                task = when {
                    opens.isNotEmpty() -> opens.removeFirst().let { (req, done) -> { doOpen(req.first, req.second, done) } }
                    renders.isNotEmpty() -> renders.removeFirst().let { (p, item) -> { doRender(p, item) } }
                    texts.isNotEmpty() -> texts.removeFirst().let { (p, page) -> { doText(p, page) } }
                    search != null -> search!!.let { s -> { doSearchStep(s) } }
                    thumbs.isNotEmpty() -> thumbs.removeFirst().let { (p, w, done) -> { doThumb(p, w, done) } }
                    else -> null
                }
            }
            try {
                task?.invoke()
            } catch (t: Throwable) {
                // one bad page must never take the worker down
                android.util.Log.w("reed", "engine task failed", t)
            }
        }
        synchronized(lock) { docs.values.forEach { it.destroy() }; docs.clear() }
    }

    private fun doc(path: String): Document? {
        synchronized(lock) { docs[path]?.let { return it } }
        if (!synchronized(lock) { path in passwords }) return null
        // closed to free memory: reopen quietly
        val doc = runCatching { openFast(path).also { d -> passwords[path]?.let { d.authenticatePassword(it) } } }.getOrNull() ?: return null
        synchronized(lock) { docs[path] = doc }
        return doc
    }

    /** Called on the engine thread with the lock held. */
    private fun closePending() {
        for (p in toClose) if (p !in passwords) docs.remove(p)?.destroy()     // (unless reopened meanwhile)
        toClose.clear()
    }

    /** Called with the lock held, when there's nothing to do. */
    private fun recycleIfBig() {
        if (docs.isEmpty() || heavy.isEmpty() || heavy.any { it in visible }) return
        heavy.clear()
        docs.values.forEach { it.destroy() }
        docs.clear()
        recycles++
    }

    private fun doOpen(path: String, password: String?, done: (Result<DocInfo>) -> Unit) {
        val result = runCatching {
            val doc = doc(path) ?: openFast(path)
            if (doc.needsPassword()) {
                if (password == null || !doc.authenticatePassword(password)) throw PasswordRequired()
            }
            synchronized(lock) {
                docs[path] = doc
                passwords[path] = password
                while (docs.size > MAX_OPEN_DOCS) {
                    val eldest = docs.keys.first()
                    docs.remove(eldest)?.destroy()
                    passwords.remove(eldest)
                }
            }
            val n = doc.countPages()
            val sizes = if (doc.isReflowable) List(n) { floatArrayOf(REFLOW_W, REFLOW_H) }
            else pageSizes(doc)
            val toc = mutableListOf<TocEntry>()
            fun walk(items: Array<com.artifex.mupdf.fitz.Outline>?, level: Int) {
                for (o in items.orEmpty()) {
                    val dest = runCatching { o.uri?.let { doc.resolveLinkDestination(it) } }.getOrNull()
                    val page = dest?.let { runCatching { doc.pageNumberFromLocation(it) }.getOrNull() }?.takeIf { it in sizes.indices } ?: -1
                    // the heading's place on its page: several sub-chapters can start on one page
                    val y = dest?.takeIf { page >= 0 && it.hasY() }?.y?.takeIf { it > 0f && it < sizes[page][1] }
                    toc += TocEntry(level, o.title ?: "", page, y)
                    walk(o.down, level + 1)
                }
            }
            runCatching { walk(doc.loadOutline(), 1) }
            // a chapter without a page of its own goes where the next entry does (its first sub-chapter, usually)
            for (i in toc.indices.reversed()) if (toc[i].page < 0) toc.getOrNull(i + 1)?.let { toc[i] = TocEntry(toc[i].level, toc[i].title, it.page, it.y) }
            val title = runCatching { doc.getMetaData(Document.META_INFO_TITLE) }.getOrNull().orEmpty()
            DocInfo(path, sizes, title, toc, doc.isReflowable)
        }
        post(Runnable { done(result) })
    }

    private fun doRender(path: String, item: RenderItem) {
        val doc = doc(path) ?: return
        if (item.page !in 0 until doc.countPages()) return
        val page = doc.loadPage(item.page)
        try {
            val before = memoryMb()
            val bitmap = renderer(page, item.scale, item.clip, page.bounds)
            if (memoryMb() - before > HEAVY_PAGE_MB) synchronized(lock) { heavy += path to item.page }
            post(Runnable { listener?.onRendered(path, item.page, item.scale, item.clip, bitmap) })
        } finally {
            page.destroy()
        }
    }

    private fun doText(path: String, pageNo: Int) {
        val doc = doc(path) ?: return
        if (pageNo !in 0 until doc.countPages()) return
        val page = doc.loadPage(pageNo)
        try {
            val b = page.bounds
            val st = page.toStructuredText("preserve-whitespace,preserve-ligatures")
            val boxes = ArrayList<Float>()
            val chars = StringBuilder()
            val lines = ArrayList<Int>()
            var lineNo = 0
            for (block in st.blocks.orEmpty()) for (line in block.lines.orEmpty()) {
                for (ch in line.chars.orEmpty()) {
                    val r = ch.quad.toRect()
                    boxes += r.x0 - b.x0; boxes += r.y0 - b.y0; boxes += r.x1 - b.x0; boxes += r.y1 - b.y0
                    chars.appendCodePoint(ch.c)
                    // a code point outside the BMP takes two chars: keep one box/line entry per char
                    repeat(Character.charCount(ch.c)) { lines += lineNo }
                    if (Character.charCount(ch.c) == 2) { boxes += r.x0 - b.x0; boxes += r.y0 - b.y0; boxes += r.x1 - b.x0; boxes += r.y1 - b.y0 }
                }
                lineNo++
            }
            st.destroy()
            val links = page.links.orEmpty().map { link ->
                val r = link.bounds
                val uri = link.uri
                val external = uri != null && link.isExternal
                val target = if (!external && uri != null) runCatching { doc.resolveLinkDestination(uri) }.getOrNull() else null
                val targetPage = target?.let { runCatching { doc.pageNumberFromLocation(it) }.getOrNull() } ?: -1
                LinkInfo(RectF(r.x0 - b.x0, r.y0 - b.y0, r.x1 - b.x0, r.y1 - b.y0), targetPage,
                    target?.takeIf { it.hasY() }?.y, if (external) uri else null)
            }
            val text = PageText(boxes.toFloatArray(), chars.toString(), lines.toIntArray())
            post(Runnable { listener?.onText(path, pageNo, text, links) })
        } finally {
            page.destroy()
        }
    }

    private fun doSearchStep(s: SearchTask) {
        val doc = doc(s.path) ?: run { synchronized(lock) { if (search === s) search = null }; return }
        val n = doc.countPages()
        repeat(SEARCH_STEP) {
            if (synchronized(lock) { search !== s }) return           // replaced or cancelled
            if (s.checked >= n) {
                synchronized(lock) { if (search === s) search = null }
                post(Runnable { listener?.onSearch(s.sid, -1, null, s.checked, n, true) })
                return
            }
            val pageNo = Math.floorMod(s.page, n)
            val page = doc.loadPage(pageNo)
            val hits = try {
                val b = page.bounds
                page.search(s.query).orEmpty().mapNotNull { quads ->
                    // not Rect(Quad): in MuPDF 1.28.5 it turns every ordinary quad into an infinite rectangle
                    val xs = quads.flatMap { listOf(it.ul_x, it.ur_x, it.ll_x, it.lr_x) }
                    val ys = quads.flatMap { listOf(it.ul_y, it.ur_y, it.ll_y, it.lr_y) }
                    if (xs.isEmpty()) null else RectF(xs.min() - b.x0, ys.min() - b.y0, xs.max() - b.x0, ys.max() - b.y0)
                }
            } finally { page.destroy() }
            if (hits.isNotEmpty()) {
                synchronized(lock) { if (search === s) search = null }
                post(Runnable { listener?.onSearch(s.sid, pageNo, hits, s.checked, n, true) })
                return
            }
            s.checked++
            s.page = pageNo + if (s.forward) 1 else -1
        }
        post(Runnable { listener?.onSearch(s.sid, -1, null, s.checked, n, false) })
    }

    private fun doThumb(path: String, widthPx: Int, done: (Bitmap?) -> Unit) {
        val bitmap = runCatching {
            val doc = openFast(path)
            try {
                if (doc.needsPassword() || doc.countPages() == 0) null
                else {
                    val page = doc.loadPage(0)
                    try { renderer(page, widthPx / (page.bounds.x1 - page.bounds.x0), null, page.bounds) } finally { page.destroy() }
                }
            } finally { doc.destroy() }
        }.getOrNull()
        post(Runnable { done(bitmap) })
    }

    class PasswordRequired : Exception("password required")

    companion object {
        const val REFLOW_W = 520f          // e-books are laid out into fixed pages of this size (points)…
        const val REFLOW_H = 720f
        const val REFLOW_EM = 12f          // …with this base font size, so saved positions stay valid
        const val MAX_PAGE_PIXELS = 24_000_000
        const val MAX_OPEN_DOCS = 3
        const val SEARCH_STEP = 8
        const val HEAVY_PAGE_MB = 300

        /** Tests on a PC set this: Android's drawing device isn't available there. */
        @Volatile var testRenderer: ((Page, Float, RectF?, Rect) -> Bitmap)? = null

        /**
         * Open any supported file as a paged document, minus what only slows rendering down:
         * e-books get laid out into fixed pages, WebP (unknown to MuPDF) is converted to PNG, and
         * tagged PDFs lose their accessibility structure tree (only in memory — the file isn't touched),
         * which otherwise makes MuPDF crawl on big textbooks.
         */
        fun openFast(path: String): Document {
            val doc = if (Formats.extension(path) == "webp") {
                val bmp = BitmapFactory.decodeFile(path) ?: error("can't decode image")
                val out = ByteArrayOutputStream()
                bmp.compress(Bitmap.CompressFormat.PNG, 100, out)
                Document.openDocument(out.toByteArray(), "image/png")
            } else Document.openDocument(path)
            if (doc.isReflowable) doc.layout(REFLOW_W, REFLOW_H, REFLOW_EM)
            if (doc.isPDF && !doc.needsPassword()) runCatching {
                val root = doc.asPDF().trailer.get("Root")
                if (!root.get("StructTreeRoot").isNull) root.delete("StructTreeRoot")
            }
            return doc
        }

        /**
         * Every page's width and height in points, as displayed. In a PDF they're read straight from the page entries:
         * loading each page just to measure it (its links, annotations…) took seconds in big books.
         */
        fun pageSizes(doc: Document): List<FloatArray> {
            val pdf = if (doc.isPDF) doc.asPDF() else null
            return List(doc.countPages()) { i ->
                pdf?.let { runCatching { it.findPage(i).let { p -> entrySize(p).also { p.destroy() } } }.getOrNull() } ?: loadedSize(doc, i)
            }
        }

        fun loadedSize(doc: Document, i: Int): FloatArray {
            val p = doc.loadPage(i)
            return try { p.bounds.let { floatArrayOf(it.x1 - it.x0, it.y1 - it.y0) } } finally { p.destroy() }
        }

        /** A page's size from its entry in the PDF, as MuPDF works it out; null if the entry is out of the ordinary. */
        private fun entrySize(page: PDFObject): FloatArray? {
            fun box(name: String): RectF? {
                val a = page.getInheritable(name)
                if (!a.isArray || a.size() < 4) return null
                val v = FloatArray(4) { a.get(it).run { if (isNumber) asFloat() else return null } }
                return RectF(minOf(v[0], v[2]), minOf(v[1], v[3]), maxOf(v[0], v[2]), maxOf(v[1], v[3]))
            }
            val r = box("MediaBox") ?: return null
            if (!page.getInheritable("CropBox").isNull) { if (!r.intersect(box("CropBox") ?: return null)) return null }
            if (r.width() < 1 || r.height() < 1 || !page.get("UserUnit").isNull) return null
            val turn = page.getInheritable("Rotate").let { if (it.isNull) 0 else if (it.isNumber) it.asInteger() else return null }
            if (turn % 90 != 0) return null
            return if (turn % 180 == 0) floatArrayOf(r.width(), r.height()) else floatArrayOf(r.height(), r.width())
        }

        /** Scale to use for a rendering, capped so one bitmap stays a sane size. */
        fun cappedScale(w: Float, h: Float, scale: Float): Float =
            if (w * h * scale * scale > MAX_PAGE_PIXELS) sqrt(MAX_PAGE_PIXELS / (w * h)) else scale

        /** Render (part of) a page straight into an Android bitmap. clip is in page points. */
        fun androidRender(page: Page, scale: Float, clip: RectF?, bounds: Rect): Bitmap {
            val area = clip ?: RectF(0f, 0f, bounds.x1 - bounds.x0, bounds.y1 - bounds.y0)
            val s = cappedScale(area.width(), area.height(), scale)
            val w = maxOf(1, (area.width() * s).toInt())
            val h = maxOf(1, (area.height() * s).toInt())
            val bitmap = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
            bitmap.eraseColor(Color.WHITE)
            // page space → device pixels; the bitmap's top-left sits at the clip's top-left
            val ctm = Matrix.Translate(-bounds.x0, -bounds.y0).concat(Matrix.Scale(s))
            val dev = AndroidDrawDevice(bitmap, (area.left * s).toInt(), (area.top * s).toInt(), false)
            try {
                page.run(dev, ctm, null)
                dev.close()
            } finally {
                dev.destroy()
            }
            // onto the graphics chip here, on the engine's thread: left to the first frame that shows it, a page this
            // big makes that frame late (a hitch while scrolling)
            return bitmap.copy(Bitmap.Config.HARDWARE, false)?.also { bitmap.recycle() } ?: bitmap
        }

        /** Renderer used by tests on a PC (no Android drawing device there): renders via a MuPDF pixmap. */
        fun pixmapRender(page: Page, scale: Float, clip: RectF?, bounds: Rect): Bitmap {
            val area = clip ?: RectF(0f, 0f, bounds.x1 - bounds.x0, bounds.y1 - bounds.y0)
            val s = cappedScale(area.width(), area.height(), scale)
            val ctm = Matrix.Translate(-bounds.x0 - area.left, -bounds.y0 - area.top).concat(Matrix.Scale(s))
            val w = maxOf(1, (area.width() * s).toInt())
            val h = maxOf(1, (area.height() * s).toInt())
            val pix = com.artifex.mupdf.fitz.Pixmap(ColorSpace.DeviceBGR, 0, 0, w, h, true)
            pix.clear(0xff)
            val dev = com.artifex.mupdf.fitz.DrawDevice(pix)
            try { page.run(dev, ctm, null); dev.close() } finally { dev.destroy() }
            val bitmap = Bitmap.createBitmap(pix.pixels, w, h, Bitmap.Config.ARGB_8888)
            pix.destroy()
            return bitmap
        }
    }
}

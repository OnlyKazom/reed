package app.reed

import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.RectF
import app.reed.pdf.DocEngine
import app.reed.pdf.DocInfo
import app.reed.pdf.LinkInfo
import app.reed.pdf.PageText
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.io.FileOutputStream
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * Runs the real document engine against real files, using a desktop build of MuPDF's Java bindings
 * (same API as the Android library; only the Android drawing device differs, so pages are rendered
 * through a MuPDF pixmap here).
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class DocEngineTest {
    private val engine = DocEngine(post = { it.run() }, renderer = DocEngine::pixmapRender)

    private fun open(name: String): DocInfo {
        val latch = CountDownLatch(1)
        var result: Result<DocInfo>? = null
        engine.open(TestSupport.sample(name).path) { result = it; latch.countDown() }
        assertTrue("open timed out", latch.await(30, TimeUnit.SECONDS))
        return result!!.getOrThrow()
    }

    private fun render(info: DocInfo, page: Int, scale: Float, clip: RectF? = null): Bitmap {
        val latch = CountDownLatch(1)
        var out: Bitmap? = null
        engine.listener = object : DocEngine.Listener {
            override fun onRendered(path: String, page: Int, scale: Float, clip: RectF?, bitmap: Bitmap) { out = bitmap; latch.countDown() }
        }
        engine.want(info.path, listOf(DocEngine.RenderItem(page, scale, clip)))
        assertTrue(latch.await(30, TimeUnit.SECONDS))
        return out!!
    }

    private fun text(info: DocInfo, page: Int): Pair<PageText, List<LinkInfo>> {
        val latch = CountDownLatch(1)
        var out: Pair<PageText, List<LinkInfo>>? = null
        engine.listener = object : DocEngine.Listener {
            override fun onText(path: String, page: Int, text: PageText, links: List<LinkInfo>) { out = text to links; latch.countDown() }
        }
        engine.wantText(info.path, listOf(page))
        assertTrue(latch.await(30, TimeUnit.SECONDS))
        return out!!
    }

    private fun inkCoverage(b: Bitmap): Float {
        var dark = 0
        for (y in 0 until b.height step 3) for (x in 0 until b.width step 3) if (Color.red(b.getPixel(x, y)) < 160) dark++
        return dark / ((b.width / 3f) * (b.height / 3f))
    }

    private fun save(b: Bitmap, name: String) = FileOutputStream(File(TestSupport.shots, name)).use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }

    @Test fun pdf() {
        val info = open("sample.pdf")
        assertEquals(12, info.sizes.size)
        assertEquals("A4 page", 595f, info.sizes[0][0], 1f)
        assertEquals(12, info.toc.size)
        assertEquals("Chapter 5", info.toc[4].title); assertEquals(4, info.toc[4].page)
        val bmp = render(info, 0, 1.5f)
        assertEquals((595 * 1.5f).toInt(), bmp.width)
        assertTrue("page has text drawn", inkCoverage(bmp) > 0.005f)
        save(bmp, "engine-pdf-page1.png")
        val (t, _) = text(info, 0)
        assertTrue(t.chars.startsWith("Chapter 1"))
        assertEquals(t.size * 4, t.boxes.size)
    }

    /** Sizes read from the page entries are the ones the loaded pages have, however a page is cropped or turned. */
    @Test fun pageSizesWithoutLoadingThePages() {
        val pdf = com.artifex.mupdf.fitz.PDFDocument()
        fun page(turn: Int, change: (com.artifex.mupdf.fitz.PDFObject) -> Unit = {}) {
            val p = pdf.addPage(com.artifex.mupdf.fitz.Rect(10f, 20f, 610f, 820f), turn, pdf.newDictionary(), "")
            change(p)
            pdf.insertPage(-1, p)
        }
        page(0); page(90); page(180); page(-90); page(450)
        page(0) { it.put("CropBox", com.artifex.mupdf.fitz.Rect(50f, 60f, 350f, 460f)) }
        page(90) { it.put("CropBox", com.artifex.mupdf.fitz.Rect(-100f, 60f, 350f, 9000f)) }      // (sticks out of the page)
        page(0) { it.put("UserUnit", 2f) }
        val f = File(TestSupport.createTempDir(), "sizes.pdf").path
        pdf.save(f, "")
        val doc = DocEngine.openFast(f)
        val quick = DocEngine.pageSizes(doc)
        assertEquals(listOf(600f, 800f), quick[0].toList())
        assertEquals(listOf(800f, 600f), quick[1].toList())
        assertEquals(listOf(300f, 400f), quick[5].toList())
        for (i in quick.indices) assertEquals("page $i", DocEngine.loadedSize(doc, i).toList(), quick[i].toList())
    }

    @Test fun contentsKnowWhereEachHeadingIs() {
        val info = open("contents.pdf")
        assertEquals(listOf("Part one", "Early section", "Mid-page section", "Part two (no page of its own)",
            "First chapter of part two"), info.toc.map { it.title })
        val mid = info.toc[2]
        assertEquals(2, mid.page)
        assertEquals("a sub-chapter halfway down its page knows where", 500f, mid.y!!, 1f)
        val partTwo = info.toc[3]
        assertEquals("a chapter without a page goes to its first sub-chapter", 4, partTwo.page)
        assertEquals(info.toc[4].y, partTwo.y)
    }

    @Test fun clipRenderingIsTheRightPartOfThePage() {
        val info = open("sample.pdf")
        val full = render(info, 0, 2f)
        val part = render(info, 0, 2f, RectF(60f, 60f, 260f, 160f))
        assertEquals(400, part.width); assertEquals(200, part.height)
        // the clip must match the same region of the full rendering
        var same = 0; var total = 0
        for (y in 0 until part.height step 7) for (x in 0 until part.width step 7) {
            total++
            if (Color.red(part.getPixel(x, y)) / 64 == Color.red(full.getPixel(120 + x, 120 + y)) / 64) same++
        }
        assertTrue("clip matches the full page there ($same/$total)", same > total * 0.95)
    }

    @Test fun epubIsLaidOutAndLinksResolve() {
        val info = open("book.epub")
        assertTrue(info.reflowable)
        assertTrue(info.sizes.size > 5)
        assertEquals(DocEngine.REFLOW_W, info.sizes[0][0])
        assertEquals(listOf("Chapter 1", "Chapter 2", "Chapter 3"), info.toc.map { it.title })
        val (t, links) = text(info, 0)
        assertTrue(t.chars.startsWith("Chapter 1"))
        val jump = links.single()
        assertEquals("the 'Jump to chapter 3' link goes to chapter 3's page", info.toc[2].page, jump.page)
        save(render(info, 0, 1.5f), "engine-epub-page1.png")
    }

    @Test fun otherFormatsOpenAndRender() {
        for ((name, pages) in listOf("comic.cbz" to 4, "doc.xps" to 2, "vector.svg" to 1, "img.webp" to 1, "book.mobi" to 4)) {
            val info = open(name)
            assertEquals(name, pages, info.sizes.size)
            val b = render(info, 0, 1f)
            assertTrue("$name renders", b.width > 50 && b.height > 50)
        }
    }

    @Test fun searchFindsTheNextMatch() {
        val info = open("sample.pdf")
        val latch = CountDownLatch(1)
        var found = -1
        var hits: List<RectF>? = null
        engine.listener = object : DocEngine.Listener {
            override fun onSearch(sid: Int, page: Int, hits_: List<RectF>?, checked: Int, total: Int, done: Boolean) {
                if (done) { found = page; hits = hits_; latch.countDown() }
            }
        }
        engine.search(info.path, 1, "Chapter 7", 2, true)
        assertTrue(latch.await(30, TimeUnit.SECONDS))
        assertEquals(6, found)
        val r = hits!!.single()
        // a word-sized box on the page — MuPDF's own Rect(Quad) gave an infinite one, painting the whole page
        assertTrue("hit box $r", r.top >= 0 && r.top < 100 && r.width() in 20f..300f && r.height() in 5f..60f)
    }

    /** A page that makes memory balloon (Harrison's has real ones) is kept while on screen, then freed. */
    @Test fun freesMemoryOnceAHeavyPageIsOffScreen() {
        var mem = 100L
        val eng = DocEngine(post = { it.run() }, memoryMb = { mem },
            renderer = { page, scale, clip, bounds -> DocEngine.pixmapRender(page, scale, clip, bounds).also { if (pageNo == 3) mem = 1300 } })
        val latch = CountDownLatch(1)
        var info: DocInfo? = null
        eng.open(TestSupport.sample("sample.pdf").path) { info = it.getOrThrow(); latch.countDown() }
        assertTrue(latch.await(30, TimeUnit.SECONDS))
        fun show(p: Int) {
            val done = CountDownLatch(1)
            eng.listener = object : DocEngine.Listener {
                override fun onRendered(path: String, page: Int, scale: Float, clip: RectF?, bitmap: Bitmap) { if (page == p) done.countDown() }
            }
            pageNo = p
            eng.want(info!!.path, listOf(DocEngine.RenderItem(p, 1f, null)), listOf(p))
            assertTrue("page $p rendered", done.await(30, TimeUnit.SECONDS))
            Thread.sleep(300)                     // let the engine go idle
        }
        show(3)
        assertEquals("kept while the heavy page is on screen", 0, eng.recycles)
        show(5)
        assertEquals("freed once it's off screen", 1, eng.recycles)
        mem = 100
        show(7)                                    // the document reopens by itself
        eng.shutdown()
    }

    @Volatile private var pageNo = -1
}

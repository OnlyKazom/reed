package app.reed

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.RectF
import android.os.Looper
import android.os.SystemClock
import android.view.MotionEvent
import android.view.View
import androidx.test.core.app.ApplicationProvider
import app.reed.ink.Handwriting
import app.reed.ink.NoteFonts
import app.reed.ink.TextNote
import app.reed.ink.Recognizer
import app.reed.ink.Stroke
import app.reed.ink.Tool
import app.reed.pdf.DocEngine
import app.reed.pdf.DocInfo
import app.reed.reader.PageView
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.io.FileOutputStream
import java.util.concurrent.TimeUnit

/**
 * EXPERIMENTAL handwriting → text (goes with Handwriting.kt). ML Kit only runs on a device, so a stand-in
 * recogniser answers here; these check when writing turns into text, which language is asked for, and where the text goes.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1280dp-h800dp-land-xhdpi")
class HandwritingTest {
    private val handler = android.os.Handler(Looper.getMainLooper())
    private val engine = DocEngine(post = { handler.post(it) }, renderer = DocEngine::pixmapRender)
    private lateinit var view: PageView
    private val asked = mutableListOf<Pair<String, Int>>()      // (language, how many strokes)
    private var answer = "hello"
    private val recognizer = object : Recognizer {
        override fun recognize(strokes: List<Stroke>, zoom: Float, lang: String, done: (String?) -> Unit) { asked += lang to strokes.size; done(answer) }
    }

    @Before fun setUp() {
        view = PageView(ApplicationProvider.getApplicationContext(), engine)
        view.measure(View.MeasureSpec.makeMeasureSpec(2560, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(1600, View.MeasureSpec.EXACTLY))
        view.layout(0, 0, 2560, 1600)
        var info: DocInfo? = null
        engine.open(TestSupport.sample("sample.pdf").path) { info = it.getOrThrow() }
        val end = System.currentTimeMillis() + 20000
        while (info == null && System.currentTimeMillis() < end) { idle(20); Thread.sleep(10) }
        view.open(info!!)
    }

    private fun idle(ms: Long) = shadowOf(Looper.getMainLooper()).idleFor(ms, TimeUnit.MILLISECONDS)

    /** One pen stroke through the given points. */
    private fun write(vararg pts: Pair<Float, Float>) {
        val down = SystemClock.uptimeMillis()
        pts.forEachIndexed { k, (x, y) ->
            val action = when (k) { 0 -> MotionEvent.ACTION_DOWN; pts.size - 1 -> MotionEvent.ACTION_UP; else -> MotionEvent.ACTION_MOVE }
            val props = arrayOf(MotionEvent.PointerProperties().apply { id = 0; toolType = MotionEvent.TOOL_TYPE_STYLUS })
            val coords = arrayOf(MotionEvent.PointerCoords().apply { this.x = x; this.y = y; pressure = 0.5f; size = 0.01f })
            view.dispatchTouchEvent(MotionEvent.obtain(down, SystemClock.uptimeMillis(), action, 1, props, coords, 0, 0, 1f, 1f, 0, 0, 0x4002, 0))
        }
    }

    /** A short wavy stroke from (x0, y) to (x1, y), like a joined-up piece of a word. */
    private fun piece(x0: Float, x1: Float, y: Float) = write(*Array(16) { k -> x0 + (x1 - x0) * k / 15 to y + if (k % 2 == 0) -25f else 25f })

    private val strokes get() = view.ink.pages[0]?.strokes.orEmpty()
    private val texts get() = view.ink.pages[0]?.texts.orEmpty()
    private fun box(of: List<Stroke>) = RectF(of[0].bounds).apply { of.forEach { union(it.bounds) } }

    @Test fun englishTurnsIntoTextOnceThePenPauses() {
        Handwriting(view, recognizer)
        piece(600f, 680f, 900f); piece(700f, 780f, 900f); piece(800f, 880f, 900f)        // left to right
        val written = box(strokes)
        idle(500)
        assertEquals("nothing yet: the pen has only just lifted", 3, strokes.size)
        idle(600)
        assertEquals(listOf("en" to 3), asked)
        assertEquals(0, strokes.size)
        assertEquals(listOf("hello"), texts.map { it.text })
        val t = texts[0].box
        assertEquals("starts where the writing started", written.left, t.left, 0.5f)
        assertTrue("sits on the line it was written on: $t vs $written", t.centerY() in written.top..written.bottom)
        assertTrue("no wider than the writing", t.width() <= written.width() + 0.5f)
        view.undo()
        assertEquals("undo brings the handwriting back", 3, strokes.size)
        assertEquals(0, texts.size)
    }

    @Test fun writingRightToLeftIsReadAsArabic() {
        answer = "مرحبا"
        Handwriting(view, recognizer)
        piece(900f, 760f, 900f); piece(730f, 640f, 900f)                                   // pieces come leftwards
        write(820f to 950f, 822f to 952f)                                                   // a dot under it, added afterwards
        val written = box(strokes)
        idle(1100)
        assertEquals(listOf("ar" to 3), asked)
        assertEquals(listOf("مرحبا"), texts.map { it.text })
        assertEquals("ends where the writing began (its right edge)", written.right, texts[0].box.right, 0.5f)
        val b = Bitmap.createBitmap(2560, 1600, Bitmap.Config.ARGB_8888)
        val end = System.currentTimeMillis() + 20000
        while (!view.hasVisiblePages() && System.currentTimeMillis() < end) { view.draw(Canvas(b)); idle(20); Thread.sleep(10) }
        idle(400)                                                                           // past the fade
        view.draw(Canvas(b))
        FileOutputStream(File(TestSupport.shots, "handwriting-arabic.png")).use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Test fun aStrokeBeforeThePauseBelongsToTheSameWriting() {
        Handwriting(view, recognizer)
        piece(600f, 680f, 900f)
        idle(600)
        piece(700f, 780f, 900f)
        idle(600)
        assertEquals(emptyList<Pair<String, Int>>(), asked)
        idle(400)
        assertEquals(listOf("en" to 2), asked)
    }

    @Test fun aNewLineIsReadOnItsOwn() {
        Handwriting(view, recognizer)
        piece(600f, 680f, 900f)
        piece(600f, 680f, 1200f)                    // straight on to the next line
        assertEquals("the first line goes as soon as the next one starts", listOf("en" to 1), asked)
        idle(1100)
        assertEquals(listOf("en" to 1, "en" to 1), asked)
        assertEquals(2, texts.size)
    }

    @Test fun theEraserWipesTypedText() {
        Handwriting(view, recognizer)
        piece(600f, 900f, 900f)
        idle(1100)
        assertEquals(1, texts.size)
        view.tool = Tool.ERASER
        write(*Array(30) { k -> 560f + 12f * k to 900f })
        assertEquals(0, texts.size)
    }

    /** Which language to ask for, from the order the pieces were written in. */
    @Test fun directionOfWriting() {
        fun s(vararg xy: Float) = Stroke(Tool.PEN, 0, 1f, FloatArray(xy.size / 2 * 3) { k -> if (k % 3 == 2) 0.5f else xy[k / 3 * 2 + k % 3] })
        val tBody = s(10f, 0f, 10f, 30f); val h = s(20f, 0f, 20f, 30f, 28f, 15f, 30f, 30f); val e = s(48f, 20f, 40f, 20f, 44f, 12f, 48f, 20f, 40f, 28f, 50f, 30f)
        val tCross = s(4f, 10f, 16f, 10f)
        assertEquals("\"the\", its t crossed at the end, is English", false, Handwriting.rightToLeft(listOf(tBody, h, e, tCross)))
        assertEquals("pieces going leftwards are Arabic", true, Handwriting.rightToLeft(listOf(s(90f, 10f, 60f, 20f), s(50f, 10f, 30f, 20f), s(20f, 5f, 0f, 20f))))
        assertEquals("one joined piece drawn leftwards is Arabic", true, Handwriting.rightToLeft(listOf(s(90f, 10f, 70f, 25f, 40f, 15f, 5f, 25f), s(50f, 35f, 51f, 35f))))
        assertEquals("one joined piece drawn rightwards is English", false, Handwriting.rightToLeft(listOf(s(5f, 25f, 40f, 15f, 70f, 25f, 90f, 10f))))
    }

    /** Typed text comes in the chosen font, measured in it (so its box fits it); every font draws English and Arabic. */
    @Test fun typedTextComesInTheChosenFont() {
        Handwriting(view, recognizer) { "amiri" }
        piece(600f, 900f, 900f)
        idle(1100)
        val t = texts.single()
        assertEquals("amiri", t.font)
        val amiri = NoteFonts.typeface(view.context.assets, "amiri")
        assertEquals(TextNote.paint(t.size, amiri).measureText("hello"), t.box.width(), 0.01f)
        assertTrue("Amiri isn't the system font", TextNote.paint(100f, amiri).measureText("hello") != TextNote.paint(100f).measureText("hello"))
        // every font, one under the other, for the eye
        view.undo(); view.ink.page(0).strokes.clear()
        NoteFonts.all.forEachIndexed { k, f ->
            view.ink.page(0).texts += TextNote.make("${f.name}: Hello  مرحبا", 0xff1a1d29.toInt(), 22f, 40f, 40f + 34f * k, false, f.id, NoteFonts.typeface(view.context.assets, f.id))
        }
        val b = Bitmap.createBitmap(2560, 1600, Bitmap.Config.ARGB_8888)
        val end = System.currentTimeMillis() + 20000
        while (!view.hasVisiblePages() && System.currentTimeMillis() < end) { view.draw(Canvas(b)); idle(20); Thread.sleep(10) }
        view.draw(Canvas(b))
        FileOutputStream(File(TestSupport.shots, "typed-text-fonts.png")).use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Test fun switchedOffNothingChanges() {
        Handwriting(view, recognizer).detach()
        piece(600f, 680f, 900f)
        idle(1500)
        assertEquals(emptyList<Pair<String, Int>>(), asked)
        assertEquals(1, strokes.size)
    }
}

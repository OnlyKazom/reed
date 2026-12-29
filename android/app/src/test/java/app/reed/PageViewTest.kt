package app.reed

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.RectF
import android.os.Looper
import android.os.SystemClock
import android.view.MotionEvent
import android.view.View
import androidx.test.core.app.ApplicationProvider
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
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.sin

/** The reading surface with real pages, driven by simulated finger and pen input on a tablet-sized view. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1280dp-h800dp-land-xhdpi")
class PageViewTest {
    private val handler = android.os.Handler(Looper.getMainLooper())
    private val engine = DocEngine(post = { handler.post(it) }, renderer = DocEngine::pixmapRender)
    private lateinit var view: PageView
    private val inkEvents = mutableListOf<Pair<Boolean, Boolean>>()
    private val picks = mutableListOf<android.graphics.RectF?>()      // what the bar above picked-up ink is told
    private var taps = 0

    @Before fun setUp() {
        view = PageView(ApplicationProvider.getApplicationContext(), engine)
        view.callbacks = object : PageView.Callbacks {
            override fun onInkChanged(canUndo: Boolean, canRedo: Boolean) { inkEvents += canUndo to canRedo }
            override fun onInkPicked(box: android.graphics.RectF?) { picks += box }
            override fun onTap() { taps++ }
        }
        view.measure(View.MeasureSpec.makeMeasureSpec(2560, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(1600, View.MeasureSpec.EXACTLY))
        view.layout(0, 0, 2560, 1600)
        var info: DocInfo? = null
        engine.open(TestSupport.sample("sample.pdf").path) { info = it.getOrThrow() }
        waitFor { info != null }
        view.open(info!!)
        settle()
    }

    private fun idle() = shadowOf(Looper.getMainLooper()).idleFor(20, TimeUnit.MILLISECONDS)

    private fun waitFor(timeoutMs: Long = 20000, cond: () -> Boolean) {
        val end = System.currentTimeMillis() + timeoutMs
        while (!cond() && System.currentTimeMillis() < end) { idle(); Thread.sleep(10) }
        assertTrue("timed out", cond())
    }

    /** Draw once (which asks the engine for pages) and wait until the pages in view are sharp. */
    private fun settle() {
        val b = Bitmap.createBitmap(2560, 1600, Bitmap.Config.ARGB_8888)
        waitFor { view.draw(Canvas(b)); idle(); view.hasVisiblePages() }
    }

    private fun shot(name: String): Bitmap {
        val b = Bitmap.createBitmap(2560, 1600, Bitmap.Config.ARGB_8888)
        view.draw(Canvas(b))
        FileOutputStream(File(TestSupport.shots, name)).use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }
        return b
    }

    private var downTime = 0L

    /** A pen (or finger) event with full stylus details: tool type, pressure, button. */
    private fun event(action: Int, x: Float, y: Float, pressure: Float, tool: Int, buttons: Int = 0, t: Long = SystemClock.uptimeMillis()): MotionEvent {
        val props = arrayOf(MotionEvent.PointerProperties().apply { id = 0; toolType = tool })
        val coords = arrayOf(MotionEvent.PointerCoords().apply { this.x = x; this.y = y; this.pressure = pressure; size = 0.01f })
        return MotionEvent.obtain(downTime, t, action, 1, props, coords, 0, buttons, 1f, 1f, 0, 0, 0x4002 /* stylus|touchscreen */, 0)
    }

    /** A wavy pen stroke whose pressure swells from light to heavy and back. */
    private fun penStroke(x0: Float, y0: Float, length: Float, tool: Int = MotionEvent.TOOL_TYPE_STYLUS, buttons: Int = 0) {
        downTime = SystemClock.uptimeMillis()
        view.dispatchTouchEvent(event(MotionEvent.ACTION_DOWN, x0, y0, 0.1f, tool, buttons))
        val n = 120
        for (i in 1..n) {
            val t = i / n.toFloat()
            val p = 0.1f + 0.9f * sin(Math.PI * t).toFloat()
            view.dispatchTouchEvent(event(MotionEvent.ACTION_MOVE, x0 + length * t, y0 + 40 * sin(t * 12).toFloat(), p, tool, buttons))
        }
        view.dispatchTouchEvent(event(MotionEvent.ACTION_UP, x0 + length, y0, 0.1f, tool, buttons))
        idle()
    }

    /** A pen gesture through the given points, one event each (far-apart points = a quick movement). */
    private fun penPath(vararg pts: Pair<Float, Float>) {
        downTime = SystemClock.uptimeMillis()
        pts.forEachIndexed { k, (x, y) ->
            val action = when (k) { 0 -> MotionEvent.ACTION_DOWN; pts.size - 1 -> MotionEvent.ACTION_UP; else -> MotionEvent.ACTION_MOVE }
            view.dispatchTouchEvent(event(action, x, y, 0.5f, MotionEvent.TOOL_TYPE_STYLUS))
        }
        idle()
    }

    private fun finger(action: Int, x: Float, y: Float) = view.dispatchTouchEvent(event(action, x, y, 1f, MotionEvent.TOOL_TYPE_FINGER))

    /** A finger held down (a long press), then moved through the other points and lifted. */
    private fun longPress(vararg pts: Pair<Float, Float>) {
        shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)    // a finger right after the pen is a palm
        downTime = SystemClock.uptimeMillis()
        finger(MotionEvent.ACTION_DOWN, pts[0].first, pts[0].second)
        shadowOf(Looper.getMainLooper()).idleFor(800, TimeUnit.MILLISECONDS)
        for ((x, y) in pts.drop(1)) for (k in 1..8) {     // in small steps, as a finger moves
            val (px, py) = pts[pts.indexOf(x to y) - 1]
            finger(MotionEvent.ACTION_MOVE, px + (x - px) * k / 8, py + (y - py) * k / 8)
        }
        finger(MotionEvent.ACTION_UP, pts.last().first, pts.last().second)
    }

    /** Several fingers at once: pts[i] is where finger i is; `index` is the one going down or up with this event. */
    private fun fingers(action: Int, vararg pts: Pair<Float, Float>, index: Int = 0) {
        val props = Array(pts.size) { i -> MotionEvent.PointerProperties().apply { id = i; toolType = MotionEvent.TOOL_TYPE_FINGER } }
        val coords = Array(pts.size) { i -> MotionEvent.PointerCoords().apply { x = pts[i].first; y = pts[i].second; pressure = 1f; size = 0.05f } }
        val a = if (action == MotionEvent.ACTION_POINTER_DOWN || action == MotionEvent.ACTION_POINTER_UP) action or (index shl MotionEvent.ACTION_POINTER_INDEX_SHIFT) else action
        view.dispatchTouchEvent(MotionEvent.obtain(downTime, SystemClock.uptimeMillis(), a, pts.size, props, coords, 0, 0, 1f, 1f, 0, 0, android.view.InputDevice.SOURCE_TOUCHSCREEN, 0))
    }

    /** Two fingers going down at a0 and b0 and moving (in steps) to a1 and b1. */
    private fun twoFingers(a0: Pair<Float, Float>, b0: Pair<Float, Float>, a1: Pair<Float, Float>, b1: Pair<Float, Float>) {
        shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)
        downTime = SystemClock.uptimeMillis()
        fingers(MotionEvent.ACTION_DOWN, a0)
        fingers(MotionEvent.ACTION_POINTER_DOWN, a0, b0, index = 1)
        fun lerp(p: Pair<Float, Float>, q: Pair<Float, Float>, t: Float) = p.first + (q.first - p.first) * t to p.second + (q.second - p.second) * t
        for (k in 1..12) fingers(MotionEvent.ACTION_MOVE, lerp(a0, a1, k / 12f), lerp(b0, b1, k / 12f))
        fingers(MotionEvent.ACTION_POINTER_UP, a1, b1, index = 1)
        fingers(MotionEvent.ACTION_UP, a1)
    }

    /** A finger drag (no holding first). */
    private fun drag(from: Pair<Float, Float>, to: Pair<Float, Float>) {
        shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)
        downTime = SystemClock.uptimeMillis()
        finger(MotionEvent.ACTION_DOWN, from.first, from.second)
        for (k in 1..10) finger(MotionEvent.ACTION_MOVE, from.first + (to.first - from.first) * k / 10, from.second + (to.second - from.second) * k / 10)
        finger(MotionEvent.ACTION_UP, to.first, to.second)
    }

    /** Zoomed in thousands of pages down, positions are tens of millions of pixels: the page still follows the finger exactly. */
    @Test fun aVeryLongBookFollowsTheFinger() {
        view.open(DocInfo("/no/such/book.pdf", List(4300) { floatArrayOf(600f, 800f) }, "", emptyList(), false))
        view.setPosition(4200, 0.5f)
        view.zoomTo(100f)                                  // (as far in as it goes)
        shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)   // not a palm (the clock starts near 0)
        downTime = SystemClock.uptimeMillis()
        finger(MotionEvent.ACTION_DOWN, 1200f, 1200f)
        finger(MotionEvent.ACTION_MOVE, 1200f, 1100f)       // past the point where it counts as a drag
        val from = view.pageOnScreen(4200).top
        for (k in 1..100) finger(MotionEvent.ACTION_MOVE, 1200f, 1100f - k * 1.5f)
        assertEquals("the page moved as far as the finger", -150f, view.pageOnScreen(4200).top - from, 1f)
        finger(MotionEvent.ACTION_UP, 1200f, 950f)
    }

    @Test fun penDrawsPressureSensitiveInkOnThePage() {
        assertEquals(Tool.PEN, view.tool)
        penStroke(600f, 500f, 1200f)
        val strokes = view.ink.pages[0]!!.strokes
        assertEquals(1, strokes.size)
        val s = strokes[0]
        val pressures = (2 until s.points.size step 3).map { s.points[it] }
        assertTrue("pressure recorded along the stroke: ${pressures.min()}..${pressures.max()}", pressures.max() > 0.8f && pressures.min() < 0.3f)
        assertTrue("points stored in page coordinates (points, not pixels)", s.points.filterIndexed { i, _ -> i % 3 == 0 }.all { it in 0f..612f })
        assertEquals(true to false, inkEvents.last())
        shot("pageview-pen.png")
    }

    @Test fun highlighterEraserAndUndo() {
        view.tool = Tool.HIGHLIGHTER
        penStroke(500f, 700f, 900f)
        view.tool = Tool.PEN
        penStroke(500f, 1000f, 900f)
        assertEquals(listOf(Tool.HIGHLIGHTER, Tool.PEN), view.ink.pages[0]!!.strokes.map { it.tool })
        shot("pageview-highlighter.png")
        // the pen's side button erases, whatever tool is selected
        downTime = SystemClock.uptimeMillis()
        view.dispatchTouchEvent(event(MotionEvent.ACTION_DOWN, 950f, 1000f, 0.5f, MotionEvent.TOOL_TYPE_STYLUS, MotionEvent.BUTTON_STYLUS_PRIMARY))
        for (k in 0..20) view.dispatchTouchEvent(event(MotionEvent.ACTION_MOVE, 950f, 940f + k * 6, 0.5f, MotionEvent.TOOL_TYPE_STYLUS, MotionEvent.BUTTON_STYLUS_PRIMARY))
        view.dispatchTouchEvent(event(MotionEvent.ACTION_UP, 950f, 1060f, 0.5f, MotionEvent.TOOL_TYPE_STYLUS, MotionEvent.BUTTON_STYLUS_PRIMARY))
        assertEquals("side button erased the pen stroke only", listOf(Tool.HIGHLIGHTER), view.ink.pages[0]!!.strokes.map { it.tool })
        view.undo()
        assertEquals(2, view.ink.pages[0]!!.strokes.size)
    }

    /** Seen on the tablet: a quick scrub with the eraser left lines behind (it only wiped where the pen was sampled). */
    @Test fun eraserWipesLinesEvenWhenScrubbedQuickly() {
        penPath(*Array(40) { 500f + 25f * it to 1000f })
        view.tool = Tool.ERASER
        penPath(950f to 970f, 950f to 1030f, 950f to 970f, 950f to 1030f)      // samples 30 px either side of the line
        assertEquals(emptyList<Stroke>(), view.ink.pages[0]!!.strokes)
    }

    /** An eraser stroke may start in the grey beside the page (it used to scroll the page instead). */
    @Test fun eraserCanStartBesideThePage() {
        view.setFit("page")                        // whole pages: grey either side
        settle()
        penPath(*Array(20) { 1000f to 600f + 20f * it })
        val left = 1000f - view.ink.pages[0]!!.strokes[0].points[0] * view.zoom      // the page's left edge on screen
        assertTrue("a margin beside the page: $left", left > 200)
        view.undo()
        penPath(*Array(20) { left + 30f to 600f + 20f * it })                    // a line close to the page's edge
        view.tool = Tool.ERASER
        penPath(*Array(26) { left - 150f + 10f * it to 800f })                   // from the margin onto the page
        assertEquals(emptyList<Stroke>(), view.ink.pages[0]!!.strokes)
    }

    /** Seen on the tablet: lines drawn leftwards or upwards, and dots, couldn't be erased at all (their box was wrong). */
    @Test fun eraserWipesLinesDrawnInAnyDirection() {
        penPath(*Array(30) { 1400f - 25f * it to 700f })                          // right to left
        penPath(*Array(20) { 1600f to 1200f - 20f * it })                         // upwards
        penPath(1800f to 1000f, 1800f to 1000f)                                   // a dot
        assertEquals(3, view.ink.pages[0]!!.strokes.size)
        view.tool = Tool.ERASER
        penPath(*Array(20) { 1000f to 650f + 5f * it })                           // slowly across each
        penPath(*Array(20) { 1550f + 5f * it to 1000f })
        penPath(1800f to 1000f, 1800f to 1001f)
        assertEquals(emptyList<Stroke>(), view.ink.pages[0]!!.strokes)
    }

    /** Seen on the tablet: the eraser's circle stayed where the pen touched down instead of moving with it. */
    @Test fun eraserCircleFollowsThePen() {
        view.setFit("page")                        // grey beside the page: nothing else drawn there
        settle()
        view.tool = Tool.ERASER
        val x = 300f
        downTime = SystemClock.uptimeMillis()
        view.dispatchGenericMotionEvent(event(MotionEvent.ACTION_HOVER_ENTER, x, 400f, 0f, MotionEvent.TOOL_TYPE_STYLUS))
        view.dispatchGenericMotionEvent(event(MotionEvent.ACTION_HOVER_MOVE, x, 400f, 0f, MotionEvent.TOOL_TYPE_STYLUS))
        view.dispatchTouchEvent(event(MotionEvent.ACTION_DOWN, x, 400f, 0.5f, MotionEvent.TOOL_TYPE_STYLUS))
        for (k in 1..30) view.dispatchTouchEvent(event(MotionEvent.ACTION_MOVE, x, 400f + 20f * k, 0.5f, MotionEvent.TOOL_TYPE_STYLUS))
        val b = shot("pageview-eraser-down.png")
        val ring = (PageView.ERASER_RADIUS_DP * 2).toInt()                        // xhdpi: 2 px per dp
        assertTrue("the circle is round the pen", b.getPixel(x.toInt() + ring, 1000) != PageView.BACKDROP)
        assertEquals("…not where it touched down", PageView.BACKDROP, b.getPixel(x.toInt() + ring, 400))
        view.dispatchTouchEvent(event(MotionEvent.ACTION_UP, x, 1000f, 0.5f, MotionEvent.TOOL_TYPE_STYLUS))
    }

    /** Long-press away from text, draw a loop round some pen ink: it's picked up; a finger drags it somewhere else. */
    @Test fun lassoPicksUpInkAndAFingerMovesIt() {
        penPath(*Array(20) { 600f + 20f * it to 700f })
        penPath(*Array(20) { 600f + 20f * it to 1200f })
        val (a, b) = view.ink.pages[0]!!.strokes.let { it[0].points.copyOf() to it[1] }
        longPress(150f to 600f, 1100f to 600f, 1100f to 800f, 150f to 800f, 150f to 610f)     // starts in the margin, round the first line only
        val box = view.pickedOnScreen()!!
        assertTrue("the bar is told where it is: $picks", picks.last() != null)
        shot("pageview-ink-picked.png")
        assertTrue("the box is round the first line: $box", box.top < 700f && box.bottom > 700f && box.bottom < 1200f)
        drag(box.centerX() to box.centerY(), box.centerX() + 200f to box.centerY() + 150f)
        val moved = view.ink.pages[0]!!.strokes[0].points
        assertEquals(a[0] + 200f / view.zoom, moved[0], 0.01f)
        assertEquals(a[1] + 150f / view.zoom, moved[1], 0.01f)
        assertTrue("the other line stays", view.ink.pages[0]!!.strokes[1] === b)
        assertEquals("still picked up, to move again", true, picks.last() != null)
        view.undo()
        assertEquals("undo puts it back", a.toList(), view.ink.pages[0]!!.strokes[0].points.toList())
        assertEquals("…and lets go of it", null, picks.last())
    }

    /** A long press right on pen ink picks it up even over text (no text gets selected), and the same finger can drag it at once. */
    @Test fun longPressOnInkPicksItUpEvenOverText() {
        waitFor { view.draw(Canvas(Bitmap.createBitmap(2560, 1600, Bitmap.Config.ARGB_8888))); idle(); view.hasText(0) }
        longPress(800f to 722f)
        assertTrue("without ink, a long press there selects a word", view.selectedText().isNotEmpty())
        view.clearSelection()
        penPath(*Array(20) { 600f + 20f * it to 722f })                             // a line struck through that text
        val before = view.ink.pages[0]!!.strokes[0].points.copyOf()
        longPress(800f to 722f, 800f to 1022f)
        assertEquals("", view.selectedText())
        assertEquals(before[1] + 300f / view.zoom, view.ink.pages[0]!!.strokes[0].points[1], 0.01f)
    }

    @Test fun pickedInkIsDeletedInOneStepAndATapElsewhereLetsGo() {
        penPath(*Array(20) { 600f + 20f * it to 700f })
        penPath(*Array(20) { 600f + 20f * it to 760f })
        longPress(150f to 600f, 1100f to 600f, 1100f to 850f, 150f to 850f, 150f to 610f)
        view.deletePicked()
        assertEquals(0, view.ink.pages[0]!!.strokes.size)
        assertEquals(null, picks.last())
        view.undo()
        assertEquals("one undo brings both back", 2, view.ink.pages[0]!!.strokes.size)

        longPress(150f to 600f, 1100f to 600f, 1100f to 850f, 150f to 850f, 150f to 610f)
        assertTrue(view.pickedOnScreen() != null)
        shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)
        downTime = SystemClock.uptimeMillis()
        finger(MotionEvent.ACTION_DOWN, 1800f, 1300f); finger(MotionEvent.ACTION_UP, 1800f, 1300f)
        shadowOf(Looper.getMainLooper()).idleFor(400, TimeUnit.MILLISECONDS)
        assertEquals(null, view.pickedOnScreen())
        assertEquals("that tap only let go: the controls didn't toggle", 0, taps)
    }

    /** Two fingers, anywhere, pinch picked ink bigger (round the point between them), lines and all; the page doesn't zoom. */
    @Test fun twoFingersPinchPickedInk() {
        penPath(*Array(20) { 600f + 20f * it to 700f })
        val before = view.ink.pages[0]!!.strokes[0]
        val zoom = view.zoom
        longPress(150f to 600f, 1100f to 600f, 1100f to 800f, 150f to 800f, 150f to 610f)
        twoFingers(700f to 900f, 880f to 900f, 610f to 900f, 970f to 900f)           // twice as far apart, below the pick
        val after = view.ink.pages[0]!!.strokes[0]
        fun span(s: Stroke) = s.points.filterIndexed { i, _ -> i % 3 == 0 }.let { it.max() - it.min() }
        assertEquals(span(before) * 2, span(after), 0.05f)
        assertEquals(before.width * 2, after.width, 1e-3f)
        assertEquals("round the point between the fingers", before.points[1] + (700f - 900f) / zoom, after.points[1], 0.05f)
        assertEquals("the page didn't zoom", zoom, view.zoom)
        assertEquals("…and nothing was undone", 1, view.ink.pages[0]!!.strokes.size)
        assertTrue("still picked up", view.pickedOnScreen() != null)
        view.undo()
        assertTrue("one undo", view.ink.pages[0]!!.strokes[0] === before)
    }

    /** Twisting two fingers turns picked ink; close to a quarter turn it settles exactly on its side. */
    @Test fun twoFingersTwistPickedInk() {
        penPath(*Array(20) { 600f + 20f * it to 700f })
        val before = view.ink.pages[0]!!.strokes[0]
        longPress(150f to 600f, 1100f to 600f, 1100f to 800f, 150f to 800f, 150f to 610f)
        shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)
        downTime = SystemClock.uptimeMillis()
        fun at(deg: Double, r: Float) = (790f + r * cos(Math.toRadians(deg)).toFloat()) to (900f + r * sin(Math.toRadians(deg)).toFloat())
        fingers(MotionEvent.ACTION_DOWN, at(180.0, 90f))
        fingers(MotionEvent.ACTION_POINTER_DOWN, at(180.0, 90f), at(0.0, 90f), index = 1)
        for (d in 1..88) {
            fingers(MotionEvent.ACTION_MOVE, at(180.0 + d, 90f), at(d.toDouble(), 90f))
            if (d == 35) shot("pageview-ink-twisting.png")
        }
        fingers(MotionEvent.ACTION_POINTER_UP, at(268.0, 90f), at(88.0, 90f), index = 1)
        fingers(MotionEvent.ACTION_UP, at(268.0, 90f))
        val pts = view.ink.pages[0]!!.strokes[0].points
        val xs = pts.filterIndexed { i, _ -> i % 3 == 0 }; val ys = pts.filterIndexed { i, _ -> i % 3 == 1 }
        val oldXs = before.points.filterIndexed { i, _ -> i % 3 == 0 }
        assertEquals("on its side now (it settled at the quarter turn)", 0f, xs.max() - xs.min(), 0.01f)
        assertEquals(oldXs.max() - oldXs.min(), ys.max() - ys.min(), 0.05f)
    }

    /** A finger moving picked ink, then a second joining: the move stays and the pinch adds to it. */
    @Test fun aSecondFingerJoinsAMove() {
        penPath(*Array(20) { 600f + 20f * it to 700f })
        val p0 = view.ink.pages[0]!!.strokes[0].points.copyOf()
        longPress(150f to 600f, 1100f to 600f, 1100f to 800f, 150f to 800f, 150f to 610f)
        shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)
        downTime = SystemClock.uptimeMillis()
        fingers(MotionEvent.ACTION_DOWN, 790f to 700f)                                // on the line
        for (k in 1..6) fingers(MotionEvent.ACTION_MOVE, 790f to 700f + 10f * k)        // 60 px down
        fingers(MotionEvent.ACTION_POINTER_DOWN, 790f to 760f, 970f to 760f, index = 1)
        for (k in 1..9) fingers(MotionEvent.ACTION_MOVE, 790f - 10f * k to 760f, 970f + 10f * k to 760f)   // twice as far apart
        fingers(MotionEvent.ACTION_POINTER_UP, 700f to 760f, 1060f to 760f, index = 1)
        fingers(MotionEvent.ACTION_UP, 700f to 760f)
        // the first point was at (600, 700) on screen: moved to (600, 760), then doubled away from (880, 760) → (320, 760)
        val p1 = view.ink.pages[0]!!.strokes[0].points
        assertEquals(p0[0] + (320f - 600f) / view.zoom, p1[0], 0.05f)
        assertEquals(p0[1] + 60f / view.zoom, p1[1], 0.05f)
    }

    /** The lasso picks up a line it only partly covers (the whole line). */
    @Test fun aLassoTouchingPartOfALinePicksItUp() {
        penPath(*Array(40) { 600f + 20f * it to 700f })                              // a long line…
        longPress(150f to 600f, 750f to 600f, 750f to 800f, 150f to 800f, 150f to 610f)   // …and a loop round its left end only
        view.deletePicked()
        assertEquals(0, view.ink.pages[0]!!.strokes.size)
    }

    /** A short dash, picked up, moves with a finger anywhere on it. */
    @Test fun aSmallPickStillMoves() {
        penPath(*Array(6) { 700f + 12f * it to 700f })                               // a short dash
        val before = view.ink.pages[0]!!.strokes[0].points.copyOf()
        longPress(150f to 600f, 1100f to 600f, 1100f to 800f, 150f to 800f, 150f to 610f)
        val box = view.pickedOnScreen()!!
        drag(box.centerX() + box.width() / 4 to box.centerY(), box.centerX() + box.width() / 4 + 100f to box.centerY() + 100f)
        val after = view.ink.pages[0]!!.strokes[0].points
        assertEquals(before[0] + 100f / view.zoom, after[0], 0.01f)
        assertEquals("moved, not resized", before[before.size - 3] - before[0], after[after.size - 3] - after[0], 0.01f)
    }

    @Test fun aLassoRoundNothingPicksNothing() {
        penPath(*Array(20) { 600f + 20f * it to 1200f })
        longPress(150f to 400f, 1100f to 400f, 1100f to 600f, 150f to 600f, 150f to 410f)
        assertEquals(null, view.pickedOnScreen())
        assertEquals(1, view.ink.pages[0]!!.strokes.size)
    }

    @Test fun fingersScrollButAPalmRightAfterThePenIsIgnored() {
        val before = view.position()
        // a finger landing right after the pen and staying about there, or sliding along the line = palm: no scrolling
        penStroke(600f, 500f, 300f)
        downTime = SystemClock.uptimeMillis()
        finger(MotionEvent.ACTION_DOWN, 1200f, 1200f); finger(MotionEvent.ACTION_MOVE, 1205f, 1190f); finger(MotionEvent.ACTION_MOVE, 1400f, 1160f)
        finger(MotionEvent.ACTION_UP, 1400f, 1160f)
        assertEquals("palm didn't scroll", before, view.position())
        // a little later, the same finger gesture scrolls
        shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)
        downTime = SystemClock.uptimeMillis()
        finger(MotionEvent.ACTION_DOWN, 1200f, 1200f)
        for (k in 1..10) finger(MotionEvent.ACTION_MOVE, 1200f, 1200f - k * 70)
        finger(MotionEvent.ACTION_UP, 1200f, 500f)
        idle()
        assertTrue("finger scrolled: ${view.position()}", view.position().second > before.second + 0.05f || view.position().first > before.first)
        assertEquals("fingers never draw", 1, view.ink.pages[0]!!.strokes.size)
    }

    // ---- the "Draw with a finger" setting

    /** One finger from the first point to the last, `ms` in all. */
    private fun fingerPath(vararg pts: Pair<Float, Float>, ms: Long = 340) {
        shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)
        downTime = SystemClock.uptimeMillis()
        pts.forEachIndexed { k, (x, y) ->
            val action = when (k) { 0 -> MotionEvent.ACTION_DOWN; pts.size - 1 -> MotionEvent.ACTION_UP; else -> MotionEvent.ACTION_MOVE }
            view.onTouchEvent(event(action, x, y, 0.3f, MotionEvent.TOOL_TYPE_FINGER, t = downTime + ms * k / (pts.size - 1)))
        }
        idle()
    }
    private val line = Array(21) { 600f + 20f * it to 700f + 10f * it }

    @Test fun aFingerDrawsWhenThatsSwitchedOn() {
        val before = view.position()
        view.fingerDraws = true
        fingerPath(*line)
        val strokes = view.ink.pages[0]!!.strokes
        assertEquals(listOf(Tool.PEN), strokes.map { it.tool })
        assertEquals("an even line, not the finger's pressure", PageView.FINGER_PRESSURE, strokes[0].points[2], 0.001f)
        assertEquals("the page stayed put", before, view.position())
        view.tool = Tool.NONE                                  // the hand: a finger scrolls again
        fingerPath(*Array(11) { 1200f to 1200f - 70f * it })
        assertEquals(1, view.ink.pages[0]!!.strokes.size)
        assertTrue("scrolled", view.position() != before)
    }

    @Test fun aQuickTapOfADrawingFingerShowsTheControls() {
        view.fingerDraws = true
        fingerPath(1800f to 1300f, 1801f to 1301f, ms = 90)
        assertTrue("no dot", view.ink.pages[0]?.strokes.isNullOrEmpty())
        assertEquals("the controls toggled", 1, taps)
    }

    @Test fun twoFingersScrollAndNeitherDrawNorErase() {
        penStroke(1150f, 1200f, 200f)
        view.fingerDraws = true
        for (t in listOf(Tool.PEN, Tool.ERASER)) {
            view.tool = t
            shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)
            val before = view.position()
            downTime = SystemClock.uptimeMillis()
            val at = if (t == Tool.PEN) 1200f else 480f          // (the eraser: on the stroke, wherever the page went)
            val dir = if (t == Tool.PEN) -60 else 60
            fingers(MotionEvent.ACTION_DOWN, 1200f to at)
            fingers(MotionEvent.ACTION_POINTER_DOWN, 1200f to at, 1500f to at, index = 1)
            for (k in 1..12) fingers(MotionEvent.ACTION_MOVE, 1200f to at + k * dir, 1500f to at + k * dir)
            fingers(MotionEvent.ACTION_POINTER_UP, 1200f to at + 12 * dir, 1500f to at + 12 * dir, index = 1)
            fingers(MotionEvent.ACTION_CANCEL, 1200f to at + 12 * dir)
            idle()
            assertEquals("$t: the stroke is as it was", 1, view.ink.pages[0]!!.strokes.size)
            assertTrue("$t scrolled: ${view.position()}", view.position() != before)
        }
    }

    @Test fun aFingerErasesWhenItRubsButNotWhenItTaps() {
        penStroke(600f, 700f, 400f)
        view.fingerDraws = true; view.tool = Tool.ERASER
        val inkBefore = view.ink.pages[0]!!.strokes.toList()
        fingerPath(600f to 700f, 601f to 700f, ms = 90)
        assertEquals("a tap", inkBefore, view.ink.pages[0]!!.strokes.toList())
        fingerPath(*Array(21) { 560f + 25f * it to 660f }, ms = 340)
        fingerPath(*Array(21) { 560f + 25f * it to 700f }, ms = 340)
        fingerPath(*Array(21) { 560f + 25f * it to 740f }, ms = 340)
        assertTrue("rubbed out", view.ink.pages[0]?.strokes.orEmpty().toList() != inkBefore)
    }

    @Test fun aPalmRightAfterThePenDoesntDraw() {
        view.fingerDraws = true
        penStroke(600f, 500f, 300f)
        downTime = SystemClock.uptimeMillis()
        finger(MotionEvent.ACTION_DOWN, 1200f, 1200f)
        for (k in 1..10) finger(MotionEvent.ACTION_MOVE, 1200f + k * 20, 1200f)
        finger(MotionEvent.ACTION_UP, 1400f, 1200f)
        assertEquals("only the pen's stroke", 1, view.ink.pages[0]!!.strokes.size)
    }

    /** Lifting the pen and swiping at once scrolls, exactly as far as the same swipe does later. */
    @Test fun aSwipeRightAfterThePenScrolls() {
        fun swipe(): Double {
            val before = view.position()
            downTime = SystemClock.uptimeMillis()
            finger(MotionEvent.ACTION_DOWN, 1200f, 1200f)
            for (k in 1..10) finger(MotionEvent.ACTION_MOVE, 1200f, 1200f - k * 30)
            finger(MotionEvent.ACTION_CANCEL, 1200f, 900f)             // (no fling)
            val after = view.position()
            assertEquals("still on the first page", before.first, after.first)
            return (after.second - before.second).toDouble()
        }
        penStroke(600f, 500f, 300f)
        val atOnce = swipe()
        assertTrue("scrolled right after the pen: $atOnce", atOnce > 0.02)
        shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)
        assertEquals(swipe(), atOnce, 0.002)
        assertEquals("fingers never draw", 1, view.ink.pages[0]!!.strokes.size)
    }

    @Test fun handToolLetsThePenScroll() {
        view.tool = Tool.NONE
        val before = view.position()
        downTime = SystemClock.uptimeMillis()
        view.dispatchTouchEvent(event(MotionEvent.ACTION_DOWN, 1200f, 1200f, 0.5f, MotionEvent.TOOL_TYPE_STYLUS))
        for (k in 1..10) view.dispatchTouchEvent(event(MotionEvent.ACTION_MOVE, 1200f, 1200f - k * 70, 0.5f, MotionEvent.TOOL_TYPE_STYLUS))
        view.dispatchTouchEvent(event(MotionEvent.ACTION_UP, 1200f, 500f, 0.5f, MotionEvent.TOOL_TYPE_STYLUS))
        assertTrue(view.ink.pages[0]?.strokes.isNullOrEmpty())
        assertTrue(view.position() != before)
    }

    @Test fun zoomKeepsInkAttachedToThePage() {
        penStroke(600f, 500f, 1200f)
        view.zoomTo(view.zoom * 2.5f, 900f, 520f)
        settle()
        shot("pageview-zoomed-ink.png")
        view.setFit("width")
        settle()
        assertEquals(1, view.ink.pages[0]!!.strokes.size)
    }

    @Test fun nightModeInvertsThePage() {
        view.night = true
        val b = shot("pageview-night.png")
        val c = b.getPixel(400, 1500)          // page paper area
        assertTrue("paper is dark at night", Color.red(c) < 80)
    }

    private fun finger(points: List<Pair<Float, Float>>, stepMs: Long = 16) {
        downTime = SystemClock.uptimeMillis()
        var t = downTime
        points.forEachIndexed { k, (x, y) ->
            val action = when (k) { 0 -> MotionEvent.ACTION_DOWN; points.size - 1 -> MotionEvent.ACTION_UP; else -> MotionEvent.ACTION_MOVE }
            view.onTouchEvent(event(action, x, y, 1f, MotionEvent.TOOL_TYPE_FINGER, t = t)); t += stepMs
        }
    }

    private fun drag(x: Float, y0: Float, y1: Float) = finger(listOf(x to y0) + (1..20).map { x to y0 + (y1 - y0) * it / 20f } + listOf(x to y1))

    /** Hidden while reading; appears while the pages move; can be grabbed then; fades away again. */
    @Test fun scrollbarAppearsOnlyWhileMovingAndCanBeDragged() {
        assertTrue("hidden at first", !view.scrollbarShown)
        shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)   // not a palm
        // a finger drag along the right edge while it's hidden is plain scrolling, not a jump
        drag(2545f, 1200f, 800f)
        shadowOf(Looper.getMainLooper()).idleFor(200, TimeUnit.MILLISECONDS)
        assertEquals("plain scroll stays on the first page", 0, view.position().first)
        assertTrue("shown while the pages move", view.scrollbarShown)
        // grab it and pull it to the bottom: the end of the document
        drag(2545f, 200f, 1590f)
        assertEquals(view.pageCount - 1, view.currentPage())
        // grab it mid-way and look at the page bubble
        downTime = SystemClock.uptimeMillis()
        view.onTouchEvent(event(MotionEvent.ACTION_DOWN, 2545f, 800f, 1f, MotionEvent.TOOL_TYPE_FINGER))
        shadowOf(Looper.getMainLooper()).idleFor(300, TimeUnit.MILLISECONDS)
        settle(); shot("pageview-scrollbar-held.png")
        view.onTouchEvent(event(MotionEvent.ACTION_UP, 2545f, 800f, 1f, MotionEvent.TOOL_TYPE_FINGER))
        // it fades out after a moment of stillness, and then the edge is just page again
        shadowOf(Looper.getMainLooper()).idleFor(2000, TimeUnit.MILLISECONDS)
        assertTrue("gone when still", !view.scrollbarShown)
        val before = view.position()
        view.onTouchEvent(event(MotionEvent.ACTION_DOWN, 2545f, 100f, 1f, MotionEvent.TOOL_TYPE_FINGER))
        view.onTouchEvent(event(MotionEvent.ACTION_UP, 2545f, 100f, 1f, MotionEvent.TOOL_TYPE_FINGER))
        assertEquals("a tap on the hidden bar doesn't jump", before.first, view.position().first)
    }

    /** Long-press selects a word; the round grips at its ends can then be dragged to change it. */
    @Test fun selectionGripsMoveTheEnds() {
        waitFor { view.draw(Canvas(Bitmap.createBitmap(10, 10, Bitmap.Config.ARGB_8888))); idle(); view.hasText(0) }
        shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)
        val text = view.pageText(0)!!
        val word = "quick"
        val at = text.indexOf(word)
        val p = view.charPoint(0, at + 1)!!
        downTime = SystemClock.uptimeMillis()
        view.onTouchEvent(event(MotionEvent.ACTION_DOWN, p.x, p.y, 1f, MotionEvent.TOOL_TYPE_FINGER))
        shadowOf(Looper.getMainLooper()).idleFor(800, TimeUnit.MILLISECONDS)          // long-press
        view.onTouchEvent(event(MotionEvent.ACTION_UP, p.x, p.y, 1f, MotionEvent.TOOL_TYPE_FINGER))
        assertEquals(word, view.selectedText())
        val end = view.gripKnob(1)!!
        val start = view.gripKnob(0)!!
        assertTrue("start grip sits above, end grip below", start.y < p.y && end.y > p.y)

        // drag the end grip two lines down
        val nextLine = text.indexOf("quick", at + 1)
        val lineStep = view.charPoint(0, nextLine)!!.y - view.charPoint(0, at)!!.y
        finger(listOf(end.x to end.y) + (1..10).map { end.x to end.y + 2 * lineStep * it / 10f })
        val two = view.selectedText()
        assertTrue("now spans three lines: $two", two.startsWith("quick") && two.count { it == '\n' } == 2)
        // drag the start grip back to the start of its line
        val s = view.gripKnob(0)!!
        val lineStart = view.charPoint(0, text.lastIndexOf('\n', at) + 1)!!
        finger(listOf(s.x to s.y) + (1..10).map { s.x + (lineStart.x - 20 - s.x) * it / 10f to s.y })
        val three = view.selectedText()
        assertTrue("starts at the line's start now: $three", three.startsWith(text.substring(text.lastIndexOf('\n', at) + 1, at)))
        settle(); shot("pageview-selection-grips.png")
        view.night = true
        settle(); shot("pageview-selection-grips-night.png")
    }

    /** The grips show as soon as the finger lifts (they used to wait for the next scroll), and the copy bar's
     *  anchor moves with the selected text while the pages scroll; scrolled out of view, the selection ends. */
    @Test fun selectionRedrawsOnLiftAndItsBoxFollowsTheText() {
        var shown: android.graphics.RectF? = null
        val moved = mutableListOf<android.graphics.RectF>()
        view.callbacks = object : PageView.Callbacks {
            override fun onSelection(text: String?, anchor: android.graphics.RectF?) { shown = anchor }
            override fun onSelectionMoved(anchor: android.graphics.RectF) { moved += anchor }
        }
        waitFor { view.draw(Canvas(Bitmap.createBitmap(10, 10, Bitmap.Config.ARGB_8888))); idle(); view.hasText(0) }
        shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)
        val p = view.charPoint(0, view.pageText(0)!!.indexOf("quick") + 1)!!
        downTime = SystemClock.uptimeMillis()
        view.onTouchEvent(event(MotionEvent.ACTION_DOWN, p.x, p.y, 1f, MotionEvent.TOOL_TYPE_FINGER))
        shadowOf(Looper.getMainLooper()).idleFor(800, TimeUnit.MILLISECONDS)          // long-press
        view.draw(Canvas(Bitmap.createBitmap(2560, 1600, Bitmap.Config.ARGB_8888)))   // drawn while the finger is down: no grips yet
        view.onTouchEvent(event(MotionEvent.ACTION_UP, p.x, p.y, 1f, MotionEvent.TOOL_TYPE_FINGER))
        assertTrue("redrawn when the finger lifts, so the grips appear", view.isDirty)
        val box = shown!!
        val x = if (p.x < 1280) 2000f else 400f                                        // away from the grips
        drag(x, 1200f, 900f)                                                            // the pages move up 300 px
        assertEquals(box.top - 300, moved.last().top, 2f)
        repeat(4) { drag(x, 1500f, 100f) }
        assertEquals("scrolled out of view: no selection, no bar", null, shown)
        assertEquals("", view.selectedText())
        assertTrue("the bar never pointed off screen", moved.all { it.bottom >= 0 })
    }

    /** A keyboard's ← / → glide to the next / previous page, zoomed to fit whole and centred. */
    @Test fun arrowKeysShowWholePages() {
        fun key(code: Int) {
            view.onKeyDown(code, android.view.KeyEvent(android.view.KeyEvent.ACTION_DOWN, code))
        }
        fun whole(page: Int): String {
            val r = view.pageOnScreen(page)
            val inside = r.left >= -1 && r.top >= -1 && r.right <= 2561 && r.bottom <= 1601
            val centred = kotlin.math.abs(r.centerX() - 1280) < 2 && kotlin.math.abs(r.centerY() - 800) < 2
            return "page=$page whole=$inside centred=$centred rect=$r"
        }
        val right = android.view.KeyEvent.KEYCODE_DPAD_RIGHT
        val left = android.view.KeyEvent.KEYCODE_DPAD_LEFT
        key(right)
        shadowOf(Looper.getMainLooper()).idleFor(500, TimeUnit.MILLISECONDS)
        assertEquals("page=1 whole=true centred=true", whole(1).substringBefore(" rect"))
        key(right); shadowOf(Looper.getMainLooper()).idleFor(500, TimeUnit.MILLISECONDS)
        key(right); shadowOf(Looper.getMainLooper()).idleFor(500, TimeUnit.MILLISECONDS)
        key(left); shadowOf(Looper.getMainLooper()).idleFor(500, TimeUnit.MILLISECONDS)
        assertEquals("page=2 whole=true centred=true", whole(2).substringBefore(" rect"))
        assertEquals("page", view.fit)
        // pressed quickly, each press goes one further from where the glide is heading
        key(right); shadowOf(Looper.getMainLooper()).idleFor(60, TimeUnit.MILLISECONDS)
        key(right); shadowOf(Looper.getMainLooper()).idleFor(500, TimeUnit.MILLISECONDS)
        assertEquals("page=4 whole=true centred=true", whole(4).substringBefore(" rect"))
        settle(); shot("pageview-arrow-flip.png")
        // the first page can sit centred too
        repeat(6) { key(left); shadowOf(Looper.getMainLooper()).idleFor(60, TimeUnit.MILLISECONDS) }
        shadowOf(Looper.getMainLooper()).idleFor(500, TimeUnit.MILLISECONDS)
        assertEquals("page=0 whole=true centred=true", whole(0).substringBefore(" rect"))
    }

    /** After ← / → showed a page whole, scrolling on with a finger glides back to filling the width. */
    @Test fun scrollingAfterAnArrowGlidesBackToTheFullWidth() {
        val code = android.view.KeyEvent.KEYCODE_DPAD_RIGHT
        view.onKeyDown(code, android.view.KeyEvent(android.view.KeyEvent.ACTION_DOWN, code))
        shadowOf(Looper.getMainLooper()).idleFor(500, TimeUnit.MILLISECONDS)
        assertEquals("page", view.fit)
        assertTrue("shown whole: narrower than the view", view.pageOnScreen(1).width() < 2000)
        drag(1280f, 1200f, 1000f)
        shadowOf(Looper.getMainLooper()).idleFor(600, TimeUnit.MILLISECONDS)
        assertEquals("width", view.fit)
        val r = view.pageOnScreen(1)
        assertEquals("fills the width again", 2560f - 2 * 28f, r.width(), 1f)
    }

    /** A few pages wider than the rest don't shrink the whole book; text on them is still found where it's drawn. */
    @Test fun aFewWiderPagesDontShrinkTheWholeBook() {
        var info: DocInfo? = null
        engine.open(TestSupport.sample("wide.pdf").path) { info = it.getOrThrow() }
        waitFor { info != null }
        view.open(info!!)
        settle()
        val widths = (0 until view.pageCount).map { view.pageOnScreen(it).width() }
        assertTrue("every page as wide: $widths", widths.all { kotlin.math.abs(it - (2560f - 2 * 28f)) < 1f })
        view.goToPage(4)
        settle()
        waitFor { view.hasText(4) }
        val words = view.pageText(4)!!
        val at = view.charPoint(4, words.indexOf("words") + 2)!!
        assertTrue("on screen: $at", at.y in 0f..1600f)
        longPress(at.x to at.y)
        assertEquals("the word, without the brackets and full stop", "words", view.selectedText())
        settle(); shot("pageview-wide-page.png")
    }

    @Test fun scrollbarStaysWhileControlsAreOpen() {
        view.pinScrollbar = true
        shadowOf(Looper.getMainLooper()).idleFor(3000, TimeUnit.MILLISECONDS)
        assertTrue(view.scrollbarShown)
        settle(); shot("pageview-scrollbar-pinned.png")
        view.pinScrollbar = false
        shadowOf(Looper.getMainLooper()).idleFor(2000, TimeUnit.MILLISECONDS)
        assertTrue(!view.scrollbarShown)
    }
}

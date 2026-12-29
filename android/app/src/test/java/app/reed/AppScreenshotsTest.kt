package app.reed

import android.content.Intent
import android.os.Looper
import android.os.SystemClock
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.click
import androidx.compose.ui.test.isPopup
import androidx.compose.ui.test.longClick
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.test.core.app.ApplicationProvider
import app.reed.data.AppData
import app.reed.pdf.DocEngine
import app.reed.reader.PageView
import app.reed.reader.Translate
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.util.concurrent.TimeUnit
import kotlin.math.sin

/**
 * The real app on a tablet-sized screen (Honor Pad 10: 2560×1600), screenshotted at each step.
 * Run with: ./gradlew recordRoborazziDebug --tests app.reed.AppScreenshotsTest
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class AppScreenshotsTest {
    init {
        DocEngine.testRenderer = DocEngine::pixmapRender
        AppData.resetForTests()
        seedLibrary()
    }

    @get:Rule val compose = createAndroidComposeRule<MainActivity>()

    private fun shot(name: String) = compose.onRoot().captureRoboImage(File(TestSupport.shots, "$name.png").path)

    private fun seedLibrary() {
        val data = AppData.get(ApplicationProvider.getApplicationContext())
        if (data.store.folders.isNotEmpty()) return
        val dir = TestSupport.createTempDir()
        val sample = TestSupport.sample("sample.pdf", dir)
        val lectures = (1..11).map { n -> File(dir, "Lecture $n.pdf").also { sample.copyTo(it) }.path }
        val med = data.store.addFolder("Internal medicine", "#ff8fa3", "🫀")
        data.store.placeFiles(med.id, lectures)
        data.store.renameGroup(med.id, 0, 0, "anatomy")
        val g = data.store.addGroup(med.id, 0, "physiology")
        data.store.placeFiles(med.id, data.store.files(data.store.folder(med.id)!!).drop(4), 0, g, 0)
        data.store.files(data.store.folder(med.id)!!).take(3).forEach { data.setDone(it, true) }     // anatomy: 3 of 4 done
        val c = data.store.addColumn(med.id, "Exam revision")
        data.store.placeFiles(med.id, listOf(TestSupport.sample("book.epub", dir).path), c)
        data.store.addFolder("Physiology", "#7ad7c4", "🧠")
        data.store.addFolder("Pharmacology", "#f6d365", "💊")
        data.store.addFolder("Novels", "#d29bff", "📖")
        val comic = TestSupport.sample("comic.cbz", dir).path
        val book = TestSupport.sample("book.mobi", dir).path
        data.addRecent(book); data.addRecent(comic); data.addRecent(data.store.files(data.store.folder(med.id)!!)[0])
        data.savePosition(data.store.files(data.store.folder(med.id)!!)[0], AppData.Position(4, 0f, 1f, "width"), 12)
        Sky.place(data, med.id to MED)
    }

    companion object { val MED = androidx.compose.ui.geometry.Offset(-110f, -200f) }     // Internal medicine's star

    private fun waitFor(ms: Long = 20000, cond: () -> Boolean) {
        compose.waitUntil(ms) { compose.mainClock.advanceTimeBy(16); cond() }
    }

    private fun pageView(): PageView {
        fun find(v: View): PageView? = if (v is PageView) v else (v as? ViewGroup)?.let { g -> (0 until g.childCount).firstNotNullOfOrNull { find(g.getChildAt(it)) } }
        return find(compose.activity.window.decorView)!!
    }

    /** Whether the system's navigation bar (with its handle) is on screen. */
    private fun navBar(): Boolean {
        shadowOf(Looper.getMainLooper()).idle()
        return ViewCompat.getRootWindowInsets(compose.activity.window.decorView)!!.isVisible(WindowInsetsCompat.Type.navigationBars())
    }

    private fun pen(view: PageView, x0: Float, y0: Float, len: Float, wave: Float) {
        val down = SystemClock.uptimeMillis()
        fun ev(action: Int, x: Float, y: Float, p: Float): MotionEvent {
            val props = arrayOf(MotionEvent.PointerProperties().apply { id = 0; toolType = MotionEvent.TOOL_TYPE_STYLUS })
            val coords = arrayOf(MotionEvent.PointerCoords().apply { this.x = x; this.y = y; pressure = p; size = 0.01f })
            return MotionEvent.obtain(down, SystemClock.uptimeMillis(), action, 1, props, coords, 0, 0, 1f, 1f, 0, 0, 0x4002, 0)
        }
        view.dispatchTouchEvent(ev(MotionEvent.ACTION_DOWN, x0, y0, 0.15f))
        for (i in 1..100) {
            val t = i / 100f
            view.dispatchTouchEvent(ev(MotionEvent.ACTION_MOVE, x0 + len * t, y0 + wave * sin(t * 9), 0.15f + 0.85f * sin(Math.PI * t).toFloat()))
        }
        view.dispatchTouchEvent(ev(MotionEvent.ACTION_UP, x0 + len, y0 + wave * sin(9f), 0.15f))
    }

    @Config(qualifiers = "w1280dp-h800dp-land-xhdpi")
    @Test fun tablet() {
        compose.waitForIdle()
        shot("01-library-home")
        compose.onRoot().performTouchInput { click(Sky.screen(compose, MED)) }      // the star: its boxes come out
        compose.waitForIdle()
        compose.mainClock.advanceTimeBy(1000)
        shot("02-star-boxes")
        compose.onNodeWithText("Lecture 1").performClick()
        try {
            waitFor { runCatching { pageView().hasVisiblePages() && pageView().pageCount > 0 }.getOrDefault(false) }
        } catch (t: Throwable) {
            val v = runCatching { pageView() }.getOrNull()
            println("DEBUG reader: view=${v != null} path=${v?.path} pages=${v?.pageCount} size=${v?.width}x${v?.height} attached=${v?.isAttachedToWindow}")
            throw t
        }
        compose.mainClock.advanceTimeBy(400)
        shot("03-reader-clean")
        val view = pageView()
        pen(view, 700f, 520f, 900f, 36f)
        view.tool = app.reed.ink.Tool.HIGHLIGHTER
        pen(view, 640f, 760f, 980f, 6f)
        view.tool = app.reed.ink.Tool.PEN
        compose.onAllNodesWithContentDescription("Contents").assertCountEquals(0)     // no controls while reading
        assertFalse("no navigation bar while reading", navBar())
        tap(view, 1280f, 1200f)
        compose.mainClock.advanceTimeBy(600)
        shot("04-reader-controls-and-ink")
        assertTrue("the navigation bar (Circle to Search) comes with the controls", navBar())
        // holding the T (handwriting → text) opens its fonts; picking one keeps it for typed text from then on
        compose.onNodeWithContentDescription("Handwriting → text (experimental)").performTouchInput { longClick() }
        compose.mainClock.advanceTimeBy(400)
        compose.onNode(isPopup()).captureRoboImage(File(TestSupport.shots, "04b-reader-text-fonts.png").path)     // (the menu is a pop-up window)
        compose.onNodeWithText("Amiri").performClick()
        compose.mainClock.advanceTimeBy(400)
        assertEquals("amiri", AppData.get(ApplicationProvider.getApplicationContext()).prefs.getString("hand_font", null))
        compose.onAllNodesWithText("Font for typed text").assertCountEquals(0)
        // Share hands the book itself to the app picked in the system's share sheet
        compose.onNodeWithContentDescription("Share").performClick()
        val chooser = shadowOf(compose.activity).nextStartedActivity
        assertEquals(Intent.ACTION_CHOOSER, chooser.action)
        val send = chooser.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)!!
        assertEquals("application/pdf", send.type)
        val uri = send.getParcelableExtra(Intent.EXTRA_STREAM, android.net.Uri::class.java)!!
        assertEquals("content", uri.scheme)
        val bytes = compose.activity.contentResolver.openInputStream(uri)!!.use { it.readBytes() }
        assertEquals(File(view.path!!).length(), bytes.size.toLong())
        compose.onNodeWithContentDescription("Contents").performClick()
        compose.mainClock.advanceTimeBy(400)
        shot("05-reader-contents")
        assertTrue(view.ink.pages[view.currentPage()]?.strokes?.size == 2)
        compose.onNodeWithContentDescription("Contents").performClick()
        compose.mainClock.advanceTimeBy(400)
        tap(view, 1280f, 1200f)                    // another tap hides them again
        compose.mainClock.advanceTimeBy(600)
        compose.onAllNodesWithContentDescription("Contents").assertCountEquals(0)
        assertFalse("…and goes with them", navBar())

        // long-press in the margin and draw a loop round the ink: it's picked up, with a bar to delete it
        shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)
        val t0 = SystemClock.uptimeMillis()
        fun lasso(action: Int, x: Float, y: Float, t: Long) = view.dispatchTouchEvent(MotionEvent.obtain(t0, t, action, x, y, 0))
        lasso(MotionEvent.ACTION_DOWN, 150f, 420f, t0)
        shadowOf(Looper.getMainLooper()).idleFor(800, TimeUnit.MILLISECONDS)          // long-press
        val loop = listOf(150f to 420f, 1750f to 420f, 1750f to 880f, 150f to 880f, 150f to 430f)
        var t = SystemClock.uptimeMillis()
        for (k in 1 until loop.size) for (j in 1..10) {
            val (ax, ay) = loop[k - 1]; val (bx, by) = loop[k]
            lasso(MotionEvent.ACTION_MOVE, ax + (bx - ax) * j / 10, ay + (by - ay) * j / 10, t++)
        }
        lasso(MotionEvent.ACTION_UP, 150f, 430f, t)
        compose.mainClock.advanceTimeBy(400)
        shot("06-reader-ink-picked")
        compose.onNodeWithContentDescription("Delete").performClick()
        compose.mainClock.advanceTimeBy(400)
        assertEquals("both strokes deleted", 0, view.ink.pages[view.currentPage()]?.strokes?.size ?: 0)
        compose.onAllNodesWithContentDescription("Delete").assertCountEquals(0)
        view.undo()

        // select a word: the copy bar sits just above it; scroll it out of view and the bar goes too
        val page = view.currentPage()
        waitFor { view.hasText(page) }
        val word = view.charPoint(page, view.pageText(page)!!.indexOf("quick") + 1)!!
        val down = SystemClock.uptimeMillis()
        fun finger(action: Int, y: Float, t: Long) = view.dispatchTouchEvent(MotionEvent.obtain(down, t, action, word.x, y, 0))
        finger(MotionEvent.ACTION_DOWN, word.y, down)
        shadowOf(Looper.getMainLooper()).idleFor(800, TimeUnit.MILLISECONDS)          // long-press
        finger(MotionEvent.ACTION_UP, word.y, down + 800)
        compose.mainClock.advanceTimeBy(400)
        shot("07-reader-selection")
        val bar = compose.onNodeWithContentDescription("Copy").fetchSemanticsNode().boundsInRoot
        assertTrue("bar above the word: $bar vs ${word.y}", bar.bottom < word.y && bar.bottom > word.y - 200)

        // translate it: the box replaces the bar; a tap elsewhere or back only closes it (the selection stays)
        Translate.engine = { Translate.Result("سريع", listOf("adjective" to listOf("سريع", "عاجل")), listOf("adjective" to "moving fast.")) }
        for (close in listOf("tap", "back")) {
            compose.onNodeWithContentDescription("Translate").performClick()
            compose.mainClock.advanceTimeBy(400)
            compose.onNodeWithText("سريع، عاجل").assertExists()
            compose.onNodeWithText("moving fast.").assertExists()
            if (close == "tap") {
                shot("07b-reader-translation")
                compose.onRoot().performTouchInput { click(androidx.compose.ui.geometry.Offset(60f, 1450f)) }
            } else compose.runOnUiThread { compose.activity.onBackPressedDispatcher.onBackPressed() }
            compose.mainClock.advanceTimeBy(400)
            compose.onAllNodesWithText("moving fast.").assertCountEquals(0)
            compose.onNodeWithContentDescription("Copy").assertExists()          // the selection is still there
        }
        val x = if (word.x < 1280) 2000f else 400f
        repeat(3) {
            val t0 = SystemClock.uptimeMillis()
            view.dispatchTouchEvent(MotionEvent.obtain(t0, t0, MotionEvent.ACTION_DOWN, x, 1500f, 0))
            for (k in 1..10) view.dispatchTouchEvent(MotionEvent.obtain(t0, t0 + 16L * k, MotionEvent.ACTION_MOVE, x, 1500f - 140f * k, 0))
            view.dispatchTouchEvent(MotionEvent.obtain(t0, t0 + 176, MotionEvent.ACTION_UP, x, 100f, 0))
        }
        compose.mainClock.advanceTimeBy(400)
        compose.onAllNodesWithContentDescription("Copy").assertCountEquals(0)
    }

    /** A finger tap on the page (after the pen's palm guard), confirmed as a single tap. */
    private fun tap(view: PageView, x: Float, y: Float) {
        shadowOf(Looper.getMainLooper()).idleFor(PageView.PALM_GUARD_MS + 50, TimeUnit.MILLISECONDS)
        val down = SystemClock.uptimeMillis()
        view.dispatchTouchEvent(MotionEvent.obtain(down, down, MotionEvent.ACTION_DOWN, x, y, 0))
        view.dispatchTouchEvent(MotionEvent.obtain(down, down + 60, MotionEvent.ACTION_UP, x, y, 0))
        shadowOf(Looper.getMainLooper()).idleFor(400, TimeUnit.MILLISECONDS)     // no second tap follows: a single tap
    }

    @Config(qualifiers = "w411dp-h891dp-port-xxhdpi")
    @Test fun phone() {
        compose.waitForIdle()
        shot("06-phone-home")
        compose.onRoot().performTouchInput { click(Sky.screen(compose, MED)) }      // the star: its boxes come out
        compose.mainClock.advanceTimeBy(1000)
        shot("07-phone-boxes")
    }

    @Config(qualifiers = "w977dp-h451dp-land-560dpi")
    @Test fun phoneSideways() {
        AppData.get(ApplicationProvider.getApplicationContext()).setBool("finger_draws", true)
        compose.onNodeWithContentDescription("Recently opened").performClick()
        compose.mainClock.advanceTimeBy(1000)
        shot("08-phone-sideways-home")
        compose.onNodeWithText("Lecture 1").performClick()                          // (Recently opened's)
        waitFor { runCatching { pageView().hasVisiblePages() }.getOrDefault(false) }
        val view = pageView()
        tap(view, view.width / 2f, view.height * 0.7f)
        compose.mainClock.advanceTimeBy(600)
        shot("09-phone-sideways-reader")
        compose.onAllNodesWithContentDescription("Eraser").assertCountEquals(0)     // the pen palette waits for its button
        assertFalse("nothing to draw with yet: a finger scrolls", view.fingerDraws)
        compose.onNodeWithContentDescription("Pen tools").performClick()
        compose.mainClock.advanceTimeBy(600)
        shot("10-phone-sideways-pen")
        compose.onNodeWithContentDescription("Eraser").assertExists()
        assertTrue("switched on, and the palette is out", view.fingerDraws)
        compose.onNodeWithContentDescription("Pen tools").performClick()
        compose.mainClock.advanceTimeBy(600)
        compose.waitForIdle()
        assertFalse("put away: a finger scrolls again", view.fingerDraws)
    }
}

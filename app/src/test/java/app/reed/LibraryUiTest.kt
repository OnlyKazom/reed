package app.reed

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.click
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.test.performTouchInput
import androidx.test.core.app.ApplicationProvider
import app.reed.data.AppData
import app.reed.pdf.DocEngine
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/**
 * The library's star map: stars for folders, their boxes, the hold menus — and every change shows up right away
 * (on the tablet it once only did after leaving and coming back).
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1138dp-h711dp-land-xhdpi")
class LibraryUiTest {
    private val data get() = AppData.get(ApplicationProvider.getApplicationContext())
    private lateinit var surgery: String
    private lateinit var anatomy: String

    init {
        DocEngine.testRenderer = DocEngine::pixmapRender
        AppData.resetForTests()
        val d = AppData.get(ApplicationProvider.getApplicationContext())
        val dir = TestSupport.createTempDir()
        surgery = d.store.addFolder("surgery").id
        d.store.placeFiles(surgery, listOf(TestSupport.sample("sample.pdf", dir).path))
        anatomy = d.store.addFolder("anatomy").id
        Sky.place(d, surgery to SURGERY, anatomy to ANATOMY)
        d.prefs.edit().putString("map_open", surgery).apply()          // surgery's boxes are out
    }

    @get:Rule val compose = createAndroidComposeRule<MainActivity>()

    @Test fun tapAStarToHideAndShowItsBoxes() {
        compose.waitForIdle()
        compose.onNodeWithText("sample").assertExists()
        tapStar(SURGERY)
        compose.onAllNodesWithText("sample").assertCountEquals(0)
        tapStar(SURGERY)
        compose.onNodeWithText("sample").assertExists()
    }

    /** Recently opened comes and goes (sliding on a tablet, out of its arrow on a phone); however it's tapped meanwhile, everything ends up where it is without animations. */
    private fun recentsFlyIn() {
        val dir = TestSupport.createTempDir()
        val names = (1..7).map { "r$it" }
        for (n in names.reversed()) data.addRecent(File(dir, "$n.pdf").also { TestSupport.sample("sample.pdf", dir).copyTo(it) }.path)
        compose.waitForIdle()
        fun places() = (names + "Recently opened" + "Clear").associateWith { n -> compose.onAllNodesWithText(n).fetchSemanticsNodes().map { it.boundsInRoot } }
        fun tapArrow() = compose.onNodeWithContentDescription("Recently opened").performClick()
        fun tapAndWait() { tapArrow(); compose.waitForIdle() }
        tapAndWait()
        val animated = places()
        assertEquals("the files are there: $animated", 1, animated["r1"]!!.size)
        tapAndWait()
        compose.onAllNodesWithText("r1").assertCountEquals(0)

        compose.mainClock.autoAdvance = false
        for (gap in listOf(7, 10, 16, 25, 33)) {                       // tapped again before it's done, five times: open at the end
            tapArrow()
            compose.waitForIdle()                                     // (the clock stands still)
            repeat(gap) { compose.mainClock.advanceTimeBy(16) }
        }
        compose.mainClock.autoAdvance = true
        compose.waitForIdle()
        assertEquals("after tapping it over and over", animated, places())
        tapAndWait()
        compose.onAllNodesWithText("r1").assertCountEquals(0)

        data.setBool("animations", false)
        compose.activityRule.scenario.recreate()                      // (the map reads the setting when it starts)
        compose.waitForIdle()
        tapAndWait()
        assertEquals("without animations", places(), animated)
    }

    @Test fun recentsFlyInOnTheTablet() = recentsFlyIn()

    @Test @Config(qualifiers = "w451dp-h977dp-port-560dpi") fun recentsFlyInOnThePhone() = recentsFlyIn()

    /** The screen's size picks the layout: a phone, either way up, has Recently opened along the bottom; a tablet on the right. */
    private fun recentsArrow() = compose.onNodeWithContentDescription("Recently opened").fetchSemanticsNode().boundsInRoot.center.let { c ->
        val root = compose.onRoot().fetchSemanticsNode().boundsInRoot
        Offset(c.x / root.width, c.y / root.height)
    }
    private fun assertAtTheBottom() = recentsArrow().let { assertTrue("$it", it.x in 0.45f..0.55f && it.y > 0.9f) }
    private fun assertOnTheRight() = recentsArrow().let { assertTrue("$it", it.x > 0.95f && it.y in 0.4f..0.6f) }
    @Test @Config(qualifiers = "w451dp-h977dp-port-560dpi") fun phoneLayout() = assertAtTheBottom()
    @Test @Config(qualifiers = "w977dp-h451dp-land-560dpi") fun phoneLayoutSideways() = assertAtTheBottom()
    @Test fun tabletLayout() = assertOnTheRight()
    @Test @Config(qualifiers = "w711dp-h1138dp-port-xhdpi") fun tabletLayoutUpright() = assertOnTheRight()

    @Test fun deleteAStar() {
        holdStar(ANATOMY)
        compose.onNodeWithText("Delete star…").performClick()
        compose.onNodeWithText("Delete").performClick()
        compose.waitForIdle()
        assertEquals(listOf("surgery"), data.store.folders.map { it.name })
    }

    @Test fun addAStarFromTheSky() {
        holdAt(Sky.screen(compose, Offset(0f, 250f)))
        compose.onNodeWithText("Add star").performClick()
        typeAndConfirm("pharmacology", "Add")
        assertEquals(listOf("surgery", "anatomy", "pharmacology"), data.store.folders.map { it.name })
    }

    @Test fun drawWithAFingerIsOffUntilSwitchedOn() {
        assertFalse(data.bool("finger_draws", false))
        for (on in listOf(true, false)) {
            holdAt(Sky.screen(compose, Offset(0f, 250f)))
            compose.onNodeWithText("Draw with a finger").performClick()
            compose.waitForIdle()
            assertEquals(on, data.bool("finger_draws", false))
            org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idleFor(java.time.Duration.ofSeconds(2))    // the clock catches up with the hold's made-up times
        }
    }

    @Test fun newGroupShowsUp() {
        compose.waitForIdle()
        compose.onNodeWithText("+  New group").performClick()
        typeAndConfirm("pathology", "Create")
        compose.onNodeWithText("pathology").assertExists()
    }

    @Test fun newColumnShowsUp() {
        holdStar(SURGERY)
        compose.onNodeWithText("Add column…").performClick()
        typeAndConfirm("Exams", "Add")
        compose.onNodeWithText("Exams").assertExists()
        assertEquals("Exams", data.store.folder(surgery)!!.columns[1].title)
    }

    @Test fun moveFileShowsUp() {
        compose.waitForIdle()
        compose.onNodeWithText("+  New group").performClick()
        typeAndConfirm("later", "Create")
        hold(compose.onNodeWithText("sample").fetchSemanticsNode().boundsInRoot.center)
        compose.onNodeWithText("Move to group…").performClick()
        compose.waitForIdle()
        compose.onAllNodesWithText("later").let { it[it.fetchSemanticsNodes().size - 1] }.performClick()     // (the menu's)
        compose.waitForIdle()
        val header = compose.onNodeWithText("later").fetchSemanticsNode().boundsInRoot
        val row = compose.onNodeWithText("sample").fetchSemanticsNode().boundsInRoot
        assertTrue("row ${row.top} should be below the heading ${header.bottom}", row.top >= header.bottom)
    }

    @Test fun clearRecentlyOpened() {
        val book = data.store.files(data.store.folder(surgery)!!).single()
        data.addRecent(book)
        compose.waitForIdle()
        compose.onNodeWithContentDescription("Recently opened").performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Clear").performClick()
        compose.onAllNodesWithText("Clear").let { it[it.fetchSemanticsNodes().size - 1] }.performClick()   // confirm
        compose.waitForIdle()
        assertEquals(emptyList<String>(), data.recents())
        compose.onNodeWithText("Files you open will show up here.").assertExists()
        assertTrue("the file itself stays", java.io.File(book).exists())
    }

    @Test fun markAFileDoneAndUnmarkIt() {
        compose.waitForIdle()
        val file = data.store.files(data.store.folder(surgery)!!).single()
        val row = compose.onNodeWithText("sample").fetchSemanticsNode().boundsInRoot
        hold(row.center)
        compose.onNodeWithText("Mark as done").performClick()
        compose.waitForIdle()
        assertTrue(data.isDone(file))
        // the check mark at the row's right end takes it off again
        val spot = Offset(row.right + 30f, row.center.y)
        compose.onRoot().performTouchInput { click(spot) }
        compose.waitForIdle()
        assertFalse(data.isDone(file))
    }

    /** Hold a star, then drag: it moves (no menu). Seen on the tablet: holding first used to open the menu instead. */
    @Test fun holdAStarThenDragItMovesIt() {
        compose.waitForIdle()
        val from = Sky.screen(compose, ANATOMY)
        compose.onRoot().performTouchInput {
            down(from); advanceEventTime(1200)
            for (k in 1..15) { advanceEventTime(16); moveTo(from + Offset(0f, 20f * k)) }
            advanceEventTime(16); up()
        }
        compose.waitForIdle()
        compose.onAllNodesWithText("Delete star…").assertCountEquals(0)
        val y = data.prefs.getString("map_star_$anatomy", null)!!.split(",")[1].toFloat()
        assertTrue("the star went down: $y", y > ANATOMY.y + 50f)
        assertTrue("when it moved is noted (sync keeps the newest place)", data.prefs.getLong("map_t_star_$anatomy", 0L) > 0L)
    }

    /** Hold a box's name, then drag: the box moves (no menu). */
    @Test fun holdABoxNameThenDragItMovesTheBox() {
        compose.waitForIdle()
        val before = compose.onNodeWithText("Column 1").fetchSemanticsNode().boundsInRoot
        compose.onRoot().performTouchInput {
            down(before.center); advanceEventTime(1200)
            for (k in 1..15) { advanceEventTime(16); moveTo(before.center + Offset(0f, 16f * k)) }
            advanceEventTime(16); up()
        }
        compose.waitForIdle()
        compose.onAllNodesWithText("Remove column (keep its files)").assertCountEquals(0)
        val after = compose.onNodeWithText("Column 1").fetchSemanticsNode().boundsInRoot
        assertTrue("the box went down: ${before.top} → ${after.top}", after.top > before.top + 100f)
    }

    /** The ⋮ beside a box's name opens the column's menu. */
    @Test fun columnMenuFromItsDots() {
        compose.waitForIdle()
        compose.onNodeWithContentDescription("Column menu").performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Remove column (keep its files)").assertExists()
        compose.onNodeWithText("New group").performClick()
        typeAndConfirm("pathology", "Create")
        compose.onNodeWithText("pathology").assertExists()
    }

    // ------------------------------------------------------------------ helpers

    private fun tapStar(at: Offset) {
        compose.waitForIdle()
        compose.onRoot().performTouchInput { click(Sky.screen(compose, at)) }
        compose.waitForIdle()
    }

    private fun holdStar(at: Offset) { compose.waitForIdle(); holdAt(Sky.screen(compose, at)) }

    private fun hold(p: Offset) = holdAt(p)

    private fun holdAt(p: Offset) {
        compose.onRoot().performTouchInput { down(p); advanceEventTime(1200); up() }
        compose.waitForIdle()
    }

    private fun typeAndConfirm(text: String, button: String) {
        compose.waitForIdle()
        compose.onNode(androidx.compose.ui.test.hasSetTextAction() and androidx.compose.ui.test.isFocused()).performTextReplacement(text)
        compose.onAllNodesWithText(button).let { it[it.fetchSemanticsNodes().size - 1] }.performClick()
        compose.waitForIdle()
    }

    companion object {
        val SURGERY = Offset(-260f, -120f)            // where the stars are on the map (dp from the centre point)
        val ANATOMY = Offset(260f, -120f)
    }
}

/** Puts stars where a test wants them and finds them on screen (the map's centre point is the window's middle). */
object Sky {
    fun place(data: AppData, vararg stars: Pair<String, Offset>) {
        val e = data.prefs.edit().remove("map_view")
        for ((id, at) in stars) e.putString("map_star_$id", "${at.x},${at.y}")
        e.apply()
    }

    fun screen(compose: androidx.compose.ui.test.junit4.AndroidComposeTestRule<*, *>, at: Offset): Offset {
        val root = compose.onRoot().fetchSemanticsNode().boundsInRoot
        val density = compose.activity.resources.displayMetrics.density
        return root.center + at * density
    }
}

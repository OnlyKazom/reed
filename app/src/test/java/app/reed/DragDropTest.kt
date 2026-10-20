package app.reed

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.click
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.test.core.app.ApplicationProvider
import app.reed.data.AppData
import app.reed.pdf.DocEngine
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/** Long-press a recently opened file and drag it into a folder's board (the gesture that failed on the tablet). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1138dp-h711dp-land-xhdpi")
class DragDropTest {
    private lateinit var folderId: String
    private lateinit var book: String

    init {
        DocEngine.testRenderer = DocEngine::pixmapRender
        AppData.resetForTests()
        val data = AppData.get(ApplicationProvider.getApplicationContext())
        val dir = TestSupport.createTempDir()
        book = TestSupport.sample("book.epub", dir).path
        folderId = data.store.addFolder("surgery").id
        data.addRecent(book)
        data.prefs.edit().putString("open_folder", folderId).apply()
    }

    @get:Rule val compose = createAndroidComposeRule<MainActivity>()

    @Test fun dragRecentIntoFolder() {
        compose.waitForIdle()
        val board = compose.onNodeWithText("Long-press a file and drop it here").fetchSemanticsNode().boundsInRoot
        val row = compose.onAllNodesWithText("book")[0]
        row.performTouchInput {
            down(center)
            advanceEventTime(1200)                 // hold: long press
            val target = Offset(board.center.x - visibleSize.width * 0f, board.center.y) - Offset(left, top) - row.fetchSemanticsNode().boundsInRoot.topLeft + Offset(left, top)
            for (k in 1..20) moveTo(center + (target - center) * (k / 20f))
            up()
        }
        compose.waitForIdle()
        val data = AppData.get(ApplicationProvider.getApplicationContext())
        assertEquals(listOf("book.epub"), data.store.files(data.store.folder(folderId)!!).map { File(it).name })
        // and the board shows it straight away (on the tablet it only appeared after re-entering the folder)
        compose.onAllNodesWithText("Long-press a file and drop it here").assertCountEquals(0)
    }

    /** Dropped between two files of a group, a file lands right there (it used to land at the top of the next group). */
    @Test fun dropFileBetweenTwoFilesOfAGroup() {
        val data = AppData.get(ApplicationProvider.getApplicationContext())
        val dir = TestSupport.createTempDir()
        val sample = TestSupport.sample("sample.pdf", dir)
        val files = listOf("a1", "a2", "a3", "b1", "b2").map { n -> File(dir, "$n.pdf").also { sample.copyTo(it) }.path }
        data.store.placeFiles(folderId, files.take(3))
        data.store.renameGroup(folderId, 0, 0, "anatomy")
        val g = data.store.addGroup(folderId, 0, "physiology")
        data.store.placeFiles(folderId, files.drop(3), 0, g)
        compose.waitForIdle()
        val a1 = compose.onNodeWithText("a1").fetchSemanticsNode().boundsInRoot
        val a2 = compose.onNodeWithText("a2").fetchSemanticsNode().boundsInRoot
        val drop = Offset(a1.center.x, (a1.center.y + a2.center.y) / 2)
        val row = compose.onNodeWithText("b2")
        val from = row.fetchSemanticsNode().boundsInRoot.topLeft
        row.performTouchInput {
            down(center)
            advanceEventTime(1200)                 // hold: long press
            val target = drop - from
            for (k in 1..20) moveTo(center + (target - center) * (k / 20f))
            up()
        }
        compose.waitForIdle()
        val groups = data.store.folder(folderId)!!.columns[0].groups.map { gr -> gr.items.map { File(it).nameWithoutExtension } }
        assertEquals(listOf(listOf("a1", "b2", "a2", "a3"), listOf("b1")), groups)
    }

    /** While one finger carries a file, a second finger scrolls the column, so the file can go to a place that was out of view. */
    @Test fun secondFingerScrollsWhileDragging() {
        val data = AppData.get(ApplicationProvider.getApplicationContext())
        val dir = TestSupport.createTempDir()
        val sample = TestSupport.sample("sample.pdf", dir)
        data.store.placeFiles(folderId, (1..30).map { n -> File(dir, "f%02d.pdf".format(n)).also { sample.copyTo(it) }.path })
        compose.waitForIdle()
        compose.onAllNodesWithText("f25").assertCountEquals(0)              // far down, out of view
        val first = compose.onNodeWithText("f01").fetchSemanticsNode().boundsInRoot
        val root = compose.onRoot()
        root.performTouchInput {
            down(0, first.center)
            advanceEventTime(1200)                 // hold: long press picks the file up
            moveBy(0, Offset(30f, 0f))
        }
        root.performTouchInput {                   // a second finger swipes the column up, several times
            val x = first.center.x + 200f
            repeat(3) {
                down(1, Offset(x, 1300f))
                for (k in 1..12) { advanceEventTime(16); moveTo(1, Offset(x, 1300f - 80f * k)) }
                advanceEventTime(200)                // held still before lifting: no fling
                up(1)
            }
        }
        compose.waitForIdle()
        val a = compose.onNodeWithText("f24").fetchSemanticsNode().boundsInRoot
        val b = compose.onNodeWithText("f25").fetchSemanticsNode().boundsInRoot
        root.performTouchInput {
            val to = Offset(a.center.x, (a.center.y + b.center.y) / 2)
            val from = currentPosition(0)!!
            for (k in 1..10) { advanceEventTime(16); moveTo(0, from + (to - from) * (k / 10f)) }
            advanceEventTime(16)
            up(0)
        }
        compose.waitForIdle()
        val names = data.store.files(data.store.folder(folderId)!!).map { File(it).nameWithoutExtension }
        assertEquals("f01 dropped between f24 and f25: $names", 23, names.indexOf("f01"))
        assertEquals(30, names.size)
    }

    /** Seen on the tablet: two identical folders — a double tap on "Create" must only create one. */
    @Test fun doubleTapOnCreateMakesOneFolder() {
        compose.waitForIdle()
        compose.onNodeWithContentDescription("All folders").performClick()
        compose.waitForIdle()
        compose.onAllNodesWithText("New folder")[0].performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Folder name").performTextInput("anatomy")
        val create = compose.onNodeWithText("Create")
        create.performTouchInput { click(); advanceEventTime(60); click() }     // two taps before the screen updates
        compose.waitForIdle()
        val data = AppData.get(ApplicationProvider.getApplicationContext())
        assertEquals(1, data.store.folders.count { it.name == "anatomy" })
    }
}

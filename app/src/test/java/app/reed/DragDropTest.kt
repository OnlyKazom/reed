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

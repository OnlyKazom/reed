package app.reed

import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTextReplacement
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

/** The library must show every change right away — on the tablet it only did after leaving and re-entering a folder. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1138dp-h711dp-land-xhdpi")
class LibraryUiTest {
    private val data get() = AppData.get(ApplicationProvider.getApplicationContext())
    private lateinit var surgery: String

    init {
        DocEngine.testRenderer = DocEngine::pixmapRender
        AppData.resetForTests()
        val d = AppData.get(ApplicationProvider.getApplicationContext())
        val dir = TestSupport.createTempDir()
        surgery = d.store.addFolder("surgery").id
        d.store.placeFiles(surgery, listOf(TestSupport.sample("sample.pdf", dir).path))
        d.store.addFolder("anatomy")
        d.prefs.edit().putString("open_folder", null).apply()
    }

    @get:Rule val compose = createAndroidComposeRule<MainActivity>()

    @Test fun deleteFolderFromHome() {
        compose.waitForIdle()
        compose.onAllNodesWithContentDescription("Folder options")[1].performClick()
        compose.onNodeWithText("Delete folder…").performClick()
        compose.onNodeWithText("Delete").performClick()
        compose.waitForIdle()
        assertEquals(listOf("surgery"), data.store.folders.map { it.name })
        compose.onAllNodesWithText("anatomy").assertCountEquals(0)
    }

    @Test fun newGroupShowsUp() {
        openSurgery()
        compose.onNodeWithContentDescription("New group").performClick()
        compose.onAllNodesWithText("Create")[0].assertExistsOrFail()
        typeAndConfirm("physiology", "Create")
        compose.onNodeWithText("physiology").assertExists()
        // and the one from the column's "+ New group" link
        compose.onNodeWithText("+  New group").performClick()
        typeAndConfirm("pathology", "Create")
        compose.onNodeWithText("pathology").assertExists()
    }

    @Test fun newColumnShowsUpAndCanBeNamed() {
        openSurgery()
        compose.onNodeWithContentDescription("New column").performClick()
        compose.waitForIdle()
        compose.onNodeWithText("Column 2").assertExists()
        compose.onNodeWithText("Column 2").performClick()           // tap the header to name it
        typeAndConfirm("Exams", "Rename")
        compose.onNodeWithText("Exams").assertExists()
        assertEquals("Exams", data.store.folder(surgery)!!.columns[1].title)
    }

    @Test fun moveFileShowsUp() {
        openSurgery()
        compose.onNodeWithContentDescription("New group").performClick()
        typeAndConfirm("later", "Create")
        compose.onNodeWithContentDescription("File options").performClick()
        compose.onNodeWithText("Move to later").performClick()
        compose.waitForIdle()
        // the file now sits under the "later" heading
        val header = compose.onNodeWithText("later").fetchSemanticsNode().boundsInRoot
        val row = compose.onNodeWithText("sample").fetchSemanticsNode().boundsInRoot
        org.junit.Assert.assertTrue("row ${row.top} should be below the heading ${header.bottom}", row.top >= header.bottom)
    }

    @Test fun clearRecentlyOpened() {
        val book = data.store.files(data.store.folder(surgery)!!).single()
        data.addRecent(book)
        compose.waitForIdle()
        compose.onNodeWithText("Clear").performClick()
        compose.onAllNodesWithText("Clear").let { it[it.fetchSemanticsNodes().size - 1] }.performClick()   // confirm
        compose.waitForIdle()
        assertEquals(emptyList<String>(), data.recents())
        compose.onNodeWithText("Files you open will show up here.").assertExists()
        org.junit.Assert.assertTrue("the file itself stays", java.io.File(book).exists())
    }

    @Test fun markAFileDoneAndUnmarkIt() {
        openSurgery()
        val file = data.store.files(data.store.folder(surgery)!!).single()
        compose.onAllNodesWithContentDescription("Done — tap to remove the check mark").assertCountEquals(0)
        compose.onNodeWithContentDescription("File options").performClick()
        compose.onNodeWithText("Mark as done").performClick()
        compose.waitForIdle()
        org.junit.Assert.assertTrue(data.isDone(file))
        compose.onNodeWithContentDescription("Done — tap to remove the check mark").assertExists().performClick()
        compose.waitForIdle()
        org.junit.Assert.assertFalse(data.isDone(file))
        compose.onAllNodesWithContentDescription("Done — tap to remove the check mark").assertCountEquals(0)
        compose.onAllNodesWithText("%", substring = true).assertCountEquals(0)        // no reading percentages any more
    }

    private fun openSurgery() {
        compose.waitForIdle()
        compose.onNodeWithText("surgery").performClick()
        compose.waitForIdle()
    }

    private fun typeAndConfirm(text: String, button: String) {
        compose.waitForIdle()
        compose.onAllNodesWithText(button).let { it[it.fetchSemanticsNodes().size - 1] }   // dialog is open
        compose.onNode(androidx.compose.ui.test.hasSetTextAction() and androidx.compose.ui.test.isFocused()).performTextReplacement(text)
        compose.onAllNodesWithText(button).let { it[it.fetchSemanticsNodes().size - 1] }.performClick()
        compose.waitForIdle()
    }

    private fun androidx.compose.ui.test.SemanticsNodeInteraction.assertExistsOrFail() = assertExists()
}

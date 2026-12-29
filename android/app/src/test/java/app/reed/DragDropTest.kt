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
import app.reed.ui.fileClip
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/** Long-press a file and carry it: onto a star, or to a place in a box (the gestures that failed on the tablet before). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1138dp-h711dp-land-xhdpi")
class DragDropTest {
    private lateinit var folderId: String
    private lateinit var book: String
    private val data get() = AppData.get(ApplicationProvider.getApplicationContext())

    init {
        DocEngine.testRenderer = DocEngine::pixmapRender
        AppData.resetForTests()
        val data = AppData.get(ApplicationProvider.getApplicationContext())
        val dir = TestSupport.createTempDir()
        book = TestSupport.sample("book.epub", dir).path
        folderId = data.store.addFolder("surgery").id
        data.addRecent(book)
        Sky.place(data, folderId to STAR)
        data.prefs.edit().putString("map_open", folderId).apply()
    }

    @get:Rule val compose = createAndroidComposeRule<MainActivity>()

    /** Carry [from] (screen px) along to [to] after holding it, and let go. */
    private fun carry(from: Offset, to: Offset) {
        compose.onRoot().performTouchInput {
            down(from)
            advanceEventTime(1200)                 // hold: long press picks it up
            for (k in 1..20) { advanceEventTime(16); moveTo(from + (to - from) * (k / 20f)) }
            advanceEventTime(16)
            up()
        }
        compose.waitForIdle()
    }

    @Test fun dragRecentOntoAStar() {
        compose.waitForIdle()
        compose.onNodeWithContentDescription("Recently opened").performClick()
        compose.waitForIdle()
        val row = compose.onAllNodesWithText("book")[0].fetchSemanticsNode().boundsInRoot
        carry(row.center, Sky.screen(compose, STAR))
        assertEquals(listOf("book.epub"), data.store.files(data.store.folder(folderId)!!).map { File(it).name })
        // and its box shows it straight away (on the tablet it once only appeared after re-entering the folder)
        compose.onAllNodesWithText("book").assertCountEquals(2)          // in Recently opened and in the box
    }

    /** Dropped between two files of a group, a file lands right there (it used to land at the top of the next group). */
    @Test fun dropFileBetweenTwoFilesOfAGroup() {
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
        val b2 = compose.onNodeWithText("b2").fetchSemanticsNode().boundsInRoot
        carry(b2.center, Offset(a1.center.x, (a1.center.y + a2.center.y) / 2))
        val groups = data.store.folder(folderId)!!.columns[0].groups.map { gr -> gr.items.map { File(it).nameWithoutExtension } }
        assertEquals(listOf(listOf("a1", "b2", "a2", "a3"), listOf("b1")), groups)
    }

    /** While one finger carries a file, a second finger moves the map, so the file can go to a place that was out of view. */
    @Test fun secondFingerMovesTheMapWhileDragging() {
        val dir = TestSupport.createTempDir()
        val sample = TestSupport.sample("sample.pdf", dir)
        data.store.placeFiles(folderId, (1..30).map { n -> File(dir, "f%02d.pdf".format(n)).also { sample.copyTo(it) }.path })
        compose.waitForIdle()
        val height = compose.onRoot().fetchSemanticsNode().boundsInRoot.height
        fun onScreen(name: String) = compose.onNodeWithText(name).fetchSemanticsNode().boundsInRoot.let { it.top >= 0 && it.bottom <= height }
        org.junit.Assert.assertFalse("f25 starts out of view", onScreen("f25"))
        val first = compose.onNodeWithText("f01").fetchSemanticsNode().boundsInRoot
        val root = compose.onRoot()
        root.performTouchInput {
            down(0, first.center)
            advanceEventTime(1200)                 // hold: long press picks the file up
            moveBy(0, Offset(30f, 0f))
        }
        var swipes = 0
        while (!onScreen("f25") && swipes++ < 8) {
            root.performTouchInput {               // a second finger swipes the map up, a bit at a time
                val x = first.center.x + 600f
                down(1, Offset(x, 1100f))
                for (k in 1..10) { advanceEventTime(16); moveTo(1, Offset(x, 1100f - 30f * k)) }
                advanceEventTime(200)              // held still before lifting: no glide
                up(1)
            }
            compose.waitForIdle()
        }
        org.junit.Assert.assertTrue("f25 came into view", onScreen("f25"))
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

    /** What another app gets when a file is dropped on it: the file's type, name and contents. */
    @Test fun aFileDraggedOutCanBeReadByTheOtherApp() {
        val app = ApplicationProvider.getApplicationContext<android.app.Application>()
        val file = File(app.filesDir, "Lecture 1.pdf").also { TestSupport.sample("sample.pdf", TestSupport.createTempDir()).copyTo(it, overwrite = true) }
        // a fresh provider: it remembers the folders of the test before this one
        org.robolectric.Robolectric.buildContentProvider(androidx.core.content.FileProvider::class.java)
            .create(app.packageManager.resolveContentProvider("${app.packageName}.files", android.content.pm.PackageManager.GET_META_DATA)!!)
        val clip = fileClip(app, file.path)
        assertEquals("application/pdf", clip.description.getMimeType(0))
        val uri = clip.getItemAt(0).uri
        assertEquals("Lecture 1.pdf", uri.lastPathSegment!!.substringAfterLast('/'))
        org.junit.Assert.assertArrayEquals(file.readBytes(), app.contentResolver.openInputStream(uri)!!.use { it.readBytes() })
    }

    /** Seen on the tablet: two identical folders — a double tap on the dialog's button must only make one star. */
    @Test fun doubleTapOnAddMakesOneStar() {
        compose.waitForIdle()
        compose.onRoot().performTouchInput { down(Sky.screen(compose, Offset(300f, 250f))); advanceEventTime(1200); up() }
        compose.waitForIdle()
        compose.onNodeWithText("Add star").performClick()
        compose.waitForIdle()
        compose.onNode(androidx.compose.ui.test.hasSetTextAction()).performTextReplacement("anatomy")
        compose.onNodeWithText("Add").performTouchInput { click(); advanceEventTime(60); click() }     // two taps before the screen updates
        compose.waitForIdle()
        assertEquals(1, data.store.folders.count { it.name == "anatomy" })
    }

    companion object { val STAR = Offset(-200f, -300f) }
}

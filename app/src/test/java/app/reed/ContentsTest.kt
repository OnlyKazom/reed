package app.reed

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import app.reed.pdf.TocEntry
import app.reed.ui.Contents
import app.reed.ui.tocParents
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = "w1138dp-h711dp-land-xhdpi")
class ContentsTest {
    @get:Rule val compose = createComposeRule()

    // 3 chapters × 2 sections × 2 parts, one page per part
    private val toc = buildList {
        var p = 0
        for (c in 1..3) {
            add(TocEntry(1, "Chapter $c", p))
            for (s in 1..2) { add(TocEntry(2, "Section $c.$s", p)); for (x in listOf("a", "b")) add(TocEntry(3, "Part $c.$s.$x", p++)) }
        }
    }

    @Test fun parents() {
        assertArrayEquals(intArrayOf(-1, 0, 1, 1, 0, 4, 4), tocParents(toc).take(7).toIntArray())
    }

    @Test fun foldedExceptTheWayToTheCurrentPage() {
        var picked: TocEntry? = null
        compose.setContent { Box(Modifier.fillMaxSize().background(Color.DarkGray)) { Contents(toc, page = 6, modifier = Modifier) { picked = it } } }
        // page index 6 = Part 2.2.a → chapter 2 and section 2.2 are open, everything else folded
        for (t in listOf("Chapter 1", "Chapter 2", "Section 2.1", "Section 2.2", "Part 2.2.a", "Part 2.2.b", "Chapter 3")) compose.onNodeWithText(t).assertExists()
        for (t in listOf("Section 1.1", "Part 2.1.a", "Section 3.1")) compose.onAllNodesWithText(t).assertCountEquals(0)
        compose.onRoot().captureRoboImage(File(TestSupport.shots, "contents-folded.png").path)

        // the arrow unfolds without jumping; tapping a title jumps
        compose.onAllNodesWithContentDescription("Unfold")[0].performClick()       // Chapter 1
        compose.onNodeWithText("Section 1.1").assertExists()
        assertEquals(null, picked)
        compose.onAllNodesWithContentDescription("Fold")[0].performClick()
        compose.onAllNodesWithText("Section 1.1").assertCountEquals(0)
        compose.onNodeWithText("Section 2.1").performClick()
        assertEquals("Section 2.1", picked?.title)
    }
}

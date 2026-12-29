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
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.swipe
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.unit.dp
import org.junit.Assert.assertTrue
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

    @Test fun opensFoldedWithTheWayToTheCurrentPageMarked() {
        var picked: TocEntry? = null
        var width = 340.dp
        var widthDone = false
        compose.setContent {
            Box(Modifier.fillMaxSize().background(Color.DarkGray)) {
                Contents(toc, page = 6, modifier = Modifier, width = width, onWidth = { w, done -> width = w; widthDone = done }) { picked = it }
            }
        }
        // page index 6 = Part 2.2.a: everything is folded, only the main chapters show (Chapter 2 is marked)
        for (t in listOf("Chapter 1", "Chapter 2", "Chapter 3")) compose.onNodeWithText(t).assertExists()
        for (t in listOf("Section 1.1", "Section 2.1", "Part 2.2.a")) compose.onAllNodesWithText(t).assertCountEquals(0)
        compose.onRoot().captureRoboImage(File(TestSupport.shots, "contents-folded.png").path)

        // long-press opens a chapter's sub-chapters (and folds them again) without jumping
        compose.onNodeWithText("Chapter 2").performTouchInput { longClick() }
        compose.onNodeWithText("Section 2.2").assertExists()
        compose.onNodeWithText("Section 2.2").performTouchInput { longClick() }
        compose.onNodeWithText("Part 2.2.a").assertExists()
        assertEquals(null, picked)
        compose.onRoot().captureRoboImage(File(TestSupport.shots, "contents-unfolded.png").path)
        compose.onNodeWithText("Chapter 2").performTouchInput { longClick() }
        compose.onAllNodesWithText("Section 2.2").assertCountEquals(0)
        // a tap anywhere on a chapter's row goes there, on its arrow too (folding is the long-press's job)
        compose.onAllNodesWithContentDescription("Unfold")[0].performClick()       // Chapter 1's arrow
        assertEquals("Chapter 1", picked?.title)
        compose.onAllNodesWithText("Section 1.1").assertCountEquals(0)
        compose.onNodeWithText("Chapter 1").performTouchInput { longClick() }
        compose.onNodeWithText("Section 1.1").performClick()
        assertEquals("Section 1.1", picked?.title)

        // drag the right edge to widen the panel
        compose.onRoot().performTouchInput { swipe(Offset(329.dp.toPx(), 300.dp.toPx()), Offset(449.dp.toPx(), 300.dp.toPx()), 400) }
        assertTrue("wider: $width", width > 420.dp && widthDone)
    }
}

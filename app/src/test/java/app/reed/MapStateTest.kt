package app.reed

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import app.reed.ui.GAP
import app.reed.ui.MapState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The star map's geometry: nothing lands on top of anything, lines meet boxes on the side facing their star and fan apart. */
class MapStateTest {
    private fun Rect.at(p: Offset) = Rect(p, size)
    private fun clear(a: Rect, b: Rect) = a.right + GAP <= b.left || b.right + GAP <= a.left || a.bottom + GAP <= b.top || b.bottom + GAP <= a.top

    @Test fun aFreeSpotStaysPut() {
        val r = Rect(0f, 0f, 100f, 50f)
        assertEquals(r.topLeft, MapState.nearestFree(r, listOf(Rect(300f, 300f, 400f, 400f))))
    }

    @Test fun anOverlappingBoxMovesTheShortestWayOut() {
        val r = Rect(0f, 0f, 100f, 50f)
        val other = Rect(80f, -200f, 400f, 400f)          // tall, overlapping its right end: out to the left is nearest
        val p = MapState.nearestFree(r, listOf(other))
        assertTrue(clear(r.at(p), other))
        assertEquals(other.left - GAP - r.width, p.x, 0.01f)
        assertEquals(0f, p.y, 0.01f)
    }

    @Test fun itFindsAGapBetweenSeveral() {
        val r = Rect(0f, 0f, 60f, 60f)
        val others = listOf(Rect(-200f, -200f, 30f, 400f), Rect(40f, -200f, 400f, 20f), Rect(40f, 50f, 400f, 400f))
        val p = MapState.nearestFree(r, others)
        others.forEach { assertTrue("clear of $it at $p", clear(r.at(p), it)) }
    }

    @Test fun lineMeetsTheSideFacingTheStar() {
        val box = Rect(100f, -100f, 340f, 300f)
        val (left, faceL) = MapState.anchor(box, Offset(0f, 0f), 14f)
        assertEquals(box.left, left.x, 0.01f); assertEquals(Offset(-1f, 0f), faceL)
        assertTrue("off the corners", left.y > box.top + 14f && left.y < box.bottom - 14f)
        val (top, faceT) = MapState.anchor(box, Offset(220f, -600f), 14f)
        assertEquals(box.top, top.y, 0.01f); assertEquals(Offset(0f, -1f), faceT)
    }

    @Test fun lineMeetingPointLeansTowardsTheStar() {
        val box = Rect(100f, -100f, 340f, 300f)
        val high = MapState.anchor(box, Offset(-50f, -90f), 14f).first.y
        val low = MapState.anchor(box, Offset(-50f, 290f), 14f).first.y
        assertTrue("not always the top corner: $high vs $low", high < box.center.y && low > box.center.y)
    }

    @Test fun neighbouringLinesBowApart() {
        val pos = mapOf("a" to Offset(300f, 0f), "b" to Offset(300f, 60f), "far" to Offset(-300f, 0f))
        val a = MapState.bend("a", pos); val b = MapState.bend("b", pos)
        assertTrue("opposite ways: $a, $b", a * b < 0)
        assertTrue("the near pair bow more than a lone star", kotlin.math.abs(a) > kotlin.math.abs(MapState.bend("far", pos)))
        assertFalse(MapState.bend("a", mapOf("a" to Offset(300f, 0f))) == 0f)   // a lone star still curves a little
    }
}

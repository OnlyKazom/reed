package app.reed

import android.graphics.RectF
import app.reed.ink.InkDoc
import app.reed.ink.InkGeometry
import app.reed.ink.Stroke
import app.reed.ink.TextMark
import app.reed.ink.Tool
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.GraphicsMode
import java.io.File

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class InkTest {
    private fun line(pressureFrom: Float, pressureTo: Float, n: Int = 40) = FloatArray(n * 3).also {
        for (i in 0 until n) { it[3 * i] = 10f + i * 2f; it[3 * i + 1] = 50f; it[3 * i + 2] = pressureFrom + (pressureTo - pressureFrom) * i / (n - 1) }
    }

    @Test fun pressureMakesStrokesWider() {
        assertTrue(InkGeometry.widthAt(2f, 1f) > InkGeometry.widthAt(2f, 0.2f) * 2)
        assertTrue("a feather-light touch is still visible", InkGeometry.widthAt(2f, 0f) > 0.5f)
        val light = RectF(); InkGeometry.outline(line(0.1f, 0.1f), 3f).computeBounds(light, true)
        val heavy = RectF(); InkGeometry.outline(line(1f, 1f), 3f).computeBounds(heavy, true)
        assertTrue("heavy stroke is taller: ${heavy.height()} vs ${light.height()}", heavy.height() > light.height() * 2)
        // the outline covers the whole stroke plus round caps
        assertTrue(heavy.left < 10f && heavy.right > 10f + 39 * 2f)
    }

    @Test fun smoothingPassesThroughSamplesAndFillsGaps() {
        val pts = floatArrayOf(0f, 0f, 0.5f, 10f, 10f, 0.5f, 20f, 0f, 0.5f)
        val s = InkGeometry.smooth(pts, 1f)
        assertTrue("densified", s.size / 3 > 20)
        assertEquals(20f, s[s.size - 3], 1e-4f); assertEquals(0f, s[s.size - 2], 1e-4f)
    }

    @Test fun eraserHitsOnlyNearbyStrokes() {
        val doc = InkDoc(null)
        doc.addStroke(0, Stroke(Tool.PEN, 0, 2f, line(0.5f, 0.5f)))
        doc.addStroke(0, Stroke(Tool.PEN, 0, 2f, line(0.5f, 0.5f).also { for (i in 1 until it.size step 3) it[i] = 200f }))
        assertFalse(doc.erase(0, 50f, 120f, 4f))
        assertTrue(doc.erase(0, 50f, 51f, 4f))
        assertEquals(1, doc.pages[0]!!.strokes.size)
        doc.undo()
        assertEquals(2, doc.pages[0]!!.strokes.size)
        doc.redo()
        assertEquals(1, doc.pages[0]!!.strokes.size)
    }

    @Test fun savesAndLoads() {
        val f = File(TestSupport.createTempDir(), "ink.json")
        val doc = InkDoc(f)
        doc.addStroke(3, Stroke(Tool.HIGHLIGHTER, 0x7fffd600, 14f, line(1f, 1f)))
        doc.addMark(3, TextMark(0xffffd600.toInt(), listOf(RectF(1f, 2f, 30f, 12f)), "hello"))
        doc.save()
        val back = InkDoc.load(f)
        assertEquals(1, back.pages[3]!!.strokes.size)
        assertEquals(Tool.HIGHLIGHTER, back.pages[3]!!.strokes[0].tool)
        assertEquals(120, back.pages[3]!!.strokes[0].points.size)
        assertEquals("hello", back.pages[3]!!.marks[0].text)
        assertFalse(back.canUndo)
    }

    @Test fun sharpTurnsGetRoundJoints() {
        // a "v": down then sharply up again
        val v = floatArrayOf(0f, 0f, 1f, 5f, 10f, 1f, 10f, 0f, 1f)
        val p = InkGeometry.outline(v, 4f)
        val b = RectF(); p.computeBounds(b, true)
        assertTrue(b.bottom > 10f)
    }
}

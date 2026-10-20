package app.reed

import android.graphics.RectF
import app.reed.ink.InkDoc
import app.reed.ink.InkGeometry
import app.reed.ink.Stroke
import app.reed.ink.TextMark
import app.reed.ink.TextNote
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

    /** Handwriting swapped for typed text: one undo brings the strokes back; the text is saved with the rest of the ink. */
    @Test fun typedTextReplacesStrokesAndIsSaved() {
        val f = File(TestSupport.createTempDir(), "ink.json")
        val doc = InkDoc(f)
        val a = Stroke(Tool.PEN, 0, 2f, line(0.5f, 0.5f)); val b = Stroke(Tool.PEN, 0, 2f, line(0.5f, 0.5f))
        doc.addStroke(2, a); doc.addStroke(2, b)
        val note = TextNote.make("hello", 0xff112233.toInt(), 14f, 10f, 50f, rtl = false)
        assertTrue(doc.toText(2, listOf(a, b), note))
        assertEquals(0, doc.pages[2]!!.strokes.size)
        assertFalse("strokes that are gone can't be swapped again", doc.toText(2, listOf(a), note))
        doc.undo()
        assertEquals(listOf(a, b), doc.pages[2]!!.strokes)
        assertEquals(0, doc.pages[2]!!.texts.size)
        doc.redo()
        doc.save()
        val back = InkDoc.load(f).pages[2]!!.texts.single()
        assertEquals("hello", back.text)
        assertEquals(note.box, back.box)
        assertEquals(14f, back.size)
    }

    /** Picked-up ink resized and turned: points, line widths, typed text (size, angle, where it can be hit), all undone in one step. */
    @Test fun transformResizesAndTurnsInOneUndo() {
        val f = File(TestSupport.createTempDir(), "ink.json")
        val doc = InkDoc(f)
        val s = Stroke(Tool.PEN, 0, 2f, floatArrayOf(10f, 0f, 0.5f, 20f, 0f, 0.5f))
        doc.addStroke(0, s)
        val note = TextNote("hi", 0, 10f, RectF(0f, 0f, 20f, 10f))
        doc.page(0).texts += note
        val m = android.graphics.Matrix().apply { setScale(2f, 2f); postRotate(90f) }        // twice the size, a quarter turn
        val (ss, tt) = doc.transform(0, listOf(s), listOf(note), m)
        assertEquals(listOf(0f, 20f, 0.5f, 0f, 40f, 0.5f), ss[0].points.map { Math.round(it * 1000) / 1000f })
        assertEquals("lines get thicker with the size", 4f, ss[0].width, 1e-4f)
        val t = tt[0]
        assertEquals(20f, t.size, 1e-4f); assertEquals(90f, t.angle, 1e-3f)
        assertEquals(-10f, t.box.centerX(), 1e-3f); assertEquals(20f, t.box.centerY(), 1e-3f)
        assertEquals("upright box of the turned text", 20f, t.bounds.width(), 1e-3f)
        assertTrue("hit where it is now (turned)", t.contains(-10f, 35f, 0f))
        assertFalse(t.contains(5f, 20f, 0f))
        doc.save()
        assertEquals(90f, InkDoc.load(f).pages[0]!!.texts.single().angle, 1e-3f)
        doc.undo()
        assertEquals(listOf(s), doc.pages[0]!!.strokes)
        assertEquals(listOf(note), doc.pages[0]!!.texts)
    }

    /** Typed text keeps its font: saved, and through a move, resize or turn. */
    @Test fun typedTextKeepsItsFont() {
        val f = File(TestSupport.createTempDir(), "ink.json")
        val doc = InkDoc(f)
        val note = TextNote("hi", 0, 10f, RectF(0f, 0f, 20f, 10f), font = "amiri")
        doc.page(0).texts += note
        val (_, moved) = doc.transform(0, emptyList(), listOf(note), android.graphics.Matrix().apply { setScale(2f, 2f) })
        assertEquals("amiri", moved[0].font)
        doc.save()
        assertEquals("amiri", InkDoc.load(f).pages[0]!!.texts.single().font)
    }

    /** The bug seen on the tablet: white holes at sharp turns and stroke tips. Every centre-line point must be inked. */
    @Test fun noHolesAtSharpTurnsOrTips() {
        val shapes = mapOf(
            "V" to floatArrayOf(10f, 10f, 0.9f, 25f, 60f, 1f, 40f, 10f, 0.9f),
            "zigzag" to FloatArray(3 * 9) { k -> val i = k / 3; when (k % 3) { 0 -> 10f + i * 9f; 1 -> if (i % 2 == 0) 10f else 55f; else -> 0.2f + 0.1f * i } },
            "hook" to floatArrayOf(10f, 50f, 0.5f, 30f, 50f, 0.6f, 32f, 48f, 0.8f, 31f, 46f, 1f, 12f, 47f, 1f),
            "tight loop" to FloatArray(3 * 30) { k -> val i = k / 3; val t = i / 29f * 6.6f; when (k % 3) { 0 -> 40f + 6f * kotlin.math.cos(t) + i; 1 -> 40f + 6f * kotlin.math.sin(t); else -> 1f } },
        )
        for ((name, pts) in shapes) {
            val scale = 4f
            val bmp = android.graphics.Bitmap.createBitmap(500, 360, android.graphics.Bitmap.Config.ARGB_8888)
            val c = android.graphics.Canvas(bmp); c.drawColor(android.graphics.Color.WHITE); c.scale(scale, scale)
            c.drawPath(InkGeometry.outline(pts, 4f), android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply { color = android.graphics.Color.BLUE })
            val centre = InkGeometry.smooth(pts, 0.2f)
            var holes = 0
            for (i in centre.indices step 3) {
                val px = (centre[i] * scale).toInt(); val py = (centre[i + 1] * scale).toInt()
                if (px in 0 until 500 && py in 0 until 360 && android.graphics.Color.red(bmp.getPixel(px, py)) > 40) holes++
            }
            java.io.FileOutputStream(java.io.File(TestSupport.shots, "ink-$name.png")).use { bmp.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, it) }
            assertEquals("$name has holes along its centre line", 0, holes)
        }
    }

    @Test fun sharpTurnsGetRoundJoints() {
        // a "v": down then sharply up again
        val v = floatArrayOf(0f, 0f, 1f, 5f, 10f, 1f, 10f, 0f, 1f)
        val p = InkGeometry.outline(v, 4f)
        val b = RectF(); p.computeBounds(b, true)
        assertTrue(b.bottom > 10f)
    }
}

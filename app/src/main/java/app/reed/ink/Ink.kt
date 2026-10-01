package app.reed.ink

import android.graphics.Path
import android.graphics.RectF
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest
import kotlin.math.abs
import kotlin.math.acos
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin

enum class Tool { NONE, PEN, HIGHLIGHTER, ERASER }

/** One stroke, in page points. points = x, y, pressure, x, y, pressure, … */
class Stroke(val tool: Tool, val color: Int, val width: Float, val points: FloatArray) {
    /** Built lazily and kept: drawing the same Path object every frame is cheap on the GPU. */
    var path: Path? = null
        get() { if (field == null) field = InkGeometry.pathFor(this); return field }

    val bounds: RectF by lazy {
        val r = RectF(Float.MAX_VALUE, Float.MAX_VALUE, -Float.MAX_VALUE, -Float.MAX_VALUE)
        for (i in points.indices step 3) r.union(points[i], points[i + 1])
        r.inset(-width, -width); r
    }

    fun toJson(): JSONObject = JSONObject().put("t", tool.name).put("c", color).put("w", width.toDouble())
        .put("p", JSONArray().apply { points.forEach { put((Math.round(it * 100) / 100.0)) } })

    companion object {
        fun fromJson(o: JSONObject): Stroke {
            val a = o.getJSONArray("p")
            return Stroke(Tool.valueOf(o.getString("t")), o.getInt("c"), o.getDouble("w").toFloat(),
                FloatArray(a.length()) { a.getDouble(it).toFloat() })
        }
    }
}

/** A text highlight made from a selection: the rectangles of the selected lines (page points). */
class TextMark(val color: Int, val rects: List<RectF>, val text: String) {
    fun toJson(): JSONObject = JSONObject().put("c", color).put("s", text)
        .put("r", JSONArray().apply { rects.forEach { put(JSONArray(listOf(it.left, it.top, it.right, it.bottom).map { v -> v.toDouble() })) } })

    fun contains(x: Float, y: Float, slop: Float) = rects.any { x in it.left - slop..it.right + slop && y in it.top - slop..it.bottom + slop }

    companion object {
        fun fromJson(o: JSONObject): TextMark {
            val ra = o.getJSONArray("r")
            val rects = List(ra.length()) { i -> ra.getJSONArray(i).let { RectF(it.getDouble(0).toFloat(), it.getDouble(1).toFloat(), it.getDouble(2).toFloat(), it.getDouble(3).toFloat()) } }
            return TextMark(o.getInt("c"), rects, o.optString("s"))
        }
    }
}

class PageInk {
    val strokes = mutableListOf<Stroke>()
    val marks = mutableListOf<TextMark>()
    fun isEmpty() = strokes.isEmpty() && marks.isEmpty()
}

/** All the ink of one document, with undo/redo. Saved as JSON next to the app's other data. */
class InkDoc(private val file: File?) {
    val pages = HashMap<Int, PageInk>()
    private val undo = ArrayDeque<Edit>()
    private val redo = ArrayDeque<Edit>()
    var dirty = false
        private set

    private sealed class Edit(val page: Int) {
        class AddStroke(page: Int, val stroke: Stroke) : Edit(page)
        class RemoveStrokes(page: Int, val strokes: List<Pair<Int, Stroke>>) : Edit(page)
        class AddMark(page: Int, val mark: TextMark) : Edit(page)
        class RemoveMarks(page: Int, val marks: List<Pair<Int, TextMark>>) : Edit(page)
    }

    val canUndo get() = undo.isNotEmpty()
    val canRedo get() = redo.isNotEmpty()

    fun page(i: Int) = pages.getOrPut(i) { PageInk() }

    fun addStroke(page: Int, stroke: Stroke) { apply(Edit.AddStroke(page, stroke)); record(Edit.AddStroke(page, stroke)) }

    fun addMark(page: Int, mark: TextMark) { apply(Edit.AddMark(page, mark)); record(Edit.AddMark(page, mark)) }

    /** Remove strokes and text highlights under (x, y) within radius (page points). Returns true if anything went. */
    fun erase(page: Int, x: Float, y: Float, radius: Float): Boolean {
        val ink = pages[page] ?: return false
        val hitStrokes = ink.strokes.withIndex().filter { (_, s) -> InkGeometry.hits(s, x, y, radius) }.map { it.index to it.value }
        val hitMarks = ink.marks.withIndex().filter { (_, m) -> m.contains(x, y, radius) }.map { it.index to it.value }
        if (hitStrokes.isNotEmpty()) Edit.RemoveStrokes(page, hitStrokes).let { apply(it); record(it) }
        if (hitMarks.isNotEmpty()) Edit.RemoveMarks(page, hitMarks).let { apply(it); record(it) }
        return hitStrokes.isNotEmpty() || hitMarks.isNotEmpty()
    }

    /** Returns the page that changed, or -1. */
    fun undo(): Int { val e = undo.removeLastOrNull() ?: return -1; revert(e); redo.addLast(e); dirty = true; return e.page }

    fun redo(): Int { val e = redo.removeLastOrNull() ?: return -1; apply(e); undo.addLast(e); dirty = true; return e.page }

    private fun record(e: Edit) { undo.addLast(e); if (undo.size > 200) undo.removeFirst(); redo.clear(); dirty = true }

    private fun apply(e: Edit) {
        val ink = page(e.page)
        when (e) {
            is Edit.AddStroke -> ink.strokes += e.stroke
            is Edit.RemoveStrokes -> e.strokes.map { it.second }.toSet().let { gone -> ink.strokes.removeAll { it in gone } }
            is Edit.AddMark -> ink.marks += e.mark
            is Edit.RemoveMarks -> e.marks.map { it.second }.toSet().let { gone -> ink.marks.removeAll { it in gone } }
        }
    }

    private fun revert(e: Edit) {
        val ink = page(e.page)
        when (e) {
            is Edit.AddStroke -> ink.strokes.remove(e.stroke)
            is Edit.RemoveStrokes -> e.strokes.sortedBy { it.first }.forEach { (i, s) -> ink.strokes.add(min(i, ink.strokes.size), s) }
            is Edit.AddMark -> ink.marks.remove(e.mark)
            is Edit.RemoveMarks -> e.marks.sortedBy { it.first }.forEach { (i, m) -> ink.marks.add(min(i, ink.marks.size), m) }
        }
    }

    fun save() {
        if (file == null || !dirty) return
        val pagesJson = JSONObject()
        for ((i, ink) in pages) if (!ink.isEmpty()) pagesJson.put(i.toString(), JSONObject()
            .put("strokes", JSONArray().apply { ink.strokes.forEach { put(it.toJson()) } })
            .put("marks", JSONArray().apply { ink.marks.forEach { put(it.toJson()) } }))
        file.parentFile?.mkdirs()
        val tmp = File(file.path + ".tmp")
        tmp.writeText(JSONObject().put("version", 1).put("pages", pagesJson).toString())
        tmp.renameTo(file)
        dirty = false
    }

    companion object {
        fun load(file: File): InkDoc {
            val doc = InkDoc(file)
            runCatching {
                if (!file.exists()) return doc
                val pages = JSONObject(file.readText()).getJSONObject("pages")
                for (key in pages.keys()) {
                    val o = pages.getJSONObject(key)
                    val ink = doc.page(key.toInt())
                    o.optJSONArray("strokes")?.let { a -> for (i in 0 until a.length()) ink.strokes += Stroke.fromJson(a.getJSONObject(i)) }
                    o.optJSONArray("marks")?.let { a -> for (i in 0 until a.length()) ink.marks += TextMark.fromJson(a.getJSONObject(i)) }
                }
            }
            return doc
        }

        fun keyFor(path: String): String =
            MessageDigest.getInstance("SHA-1").digest(File(path).absolutePath.toByteArray()).joinToString("") { "%02x".format(it) }.take(20)
    }
}

/** Turning raw stylus samples into smooth, pressure-sensitive shapes. */
object InkGeometry {
    /** Pressure → width factor. Light touches stay visible; full pressure is a little wider than nominal. */
    fun widthAt(base: Float, pressure: Float): Float = base * (0.3f + 0.95f * pressure.coerceIn(0f, 1f).pow(0.8f))

    fun pathFor(s: Stroke): Path = when (s.tool) {
        Tool.HIGHLIGHTER -> centerline(s.points)
        else -> outline(s.points, s.width)
    }

    /**
     * Resample through the samples with a centripetal Catmull-Rom spline, so curves stay round
     * whatever the sample rate. Returns x, y, pressure triples, spaced at most [step] apart.
     */
    fun smooth(points: FloatArray, step: Float): FloatArray {
        val n = points.size / 3
        if (n < 3) return points
        val out = ArrayList<Float>(n * 6)
        fun px(i: Int) = points[3 * i.coerceIn(0, n - 1)]
        fun py(i: Int) = points[3 * i.coerceIn(0, n - 1) + 1]
        fun pp(i: Int) = points[3 * i.coerceIn(0, n - 1) + 2]
        for (i in 0 until n - 1) {
            val len = hypot(px(i + 1) - px(i), py(i + 1) - py(i))
            val steps = max(1, (len / step).toInt())
            for (k in 0 until steps) {
                val t = k / steps.toFloat()
                out += catmull(px(i - 1), px(i), px(i + 1), px(i + 2), t)
                out += catmull(py(i - 1), py(i), py(i + 1), py(i + 2), t)
                out += pp(i) + (pp(i + 1) - pp(i)) * t
            }
        }
        out += px(n - 1); out += py(n - 1); out += pp(n - 1)
        return out.toFloatArray()
    }

    private fun catmull(p0: Float, p1: Float, p2: Float, p3: Float, t: Float): Float {
        val t2 = t * t; val t3 = t2 * t
        return 0.5f * (2 * p1 + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)
    }

    /**
     * Filled outline of a pressure-sensitive pen stroke: left edge forward, a round cap, right edge
     * back, a round cap. Where the stroke turns sharply the inner edge folds over itself, which a
     * plain polygon would render as a notch, so a round joint is added there (all shapes are wound the
     * same way, so with the non-zero rule they simply merge).
     */
    fun outline(points: FloatArray, base: Float): Path {
        val p = smooth(points, max(base * 0.35f, 0.25f))
        val n = p.size / 3
        val path = Path().apply { fillType = Path.FillType.WINDING }
        if (n == 0) return path
        if (n == 1 || totalLength(p) < base * 0.3f) {        // a dot
            path.addCircle(p[0], p[1], widthAt(base, p[2]) / 2, Path.Direction.CW)
            return path
        }
        val lx = FloatArray(n); val ly = FloatArray(n); val rx = FloatArray(n); val ry = FloatArray(n); val half = FloatArray(n)
        for (i in 0 until n) {
            val a = max(i - 1, 0); val b = min(i + 1, n - 1)
            var dx = p[3 * b] - p[3 * a]; var dy = p[3 * b + 1] - p[3 * a + 1]
            val d = hypot(dx, dy).takeIf { it > 1e-6f } ?: 1f
            dx /= d; dy /= d
            half[i] = widthAt(base, p[3 * i + 2]) / 2
            lx[i] = p[3 * i] - dy * half[i]; ly[i] = p[3 * i + 1] + dx * half[i]
            rx[i] = p[3 * i] + dy * half[i]; ry[i] = p[3 * i + 1] - dx * half[i]
        }
        path.moveTo(lx[0], ly[0])
        for (i in 1 until n) path.lineTo(lx[i], ly[i])
        cap(path, p[3 * (n - 1)], p[3 * (n - 1) + 1], lx[n - 1], ly[n - 1], half[n - 1])
        for (i in n - 1 downTo 0) path.lineTo(rx[i], ry[i])
        cap(path, p[0], p[1], rx[0], ry[0], half[0])
        path.close()
        // round joints at sharp turns, wound the same way as the outline
        val dir = if (signedArea(lx, ly, rx, ry) >= 0) Path.Direction.CCW else Path.Direction.CW
        for (i in 1 until n - 1) {
            if (turnAngle(p, i) > SHARP_TURN) path.addCircle(p[3 * i], p[3 * i + 1], half[i], dir)
        }
        return path
    }

    /** Half-circle from the current point (one edge) around (cx, cy) to the other edge. */
    private fun cap(path: Path, cx: Float, cy: Float, fromX: Float, fromY: Float, r: Float) {
        val start = atan2(fromY - cy, fromX - cx)
        val segments = 8
        for (k in 1..segments) {
            val a = start - Math.PI.toFloat() * k / segments
            path.lineTo(cx + r * cos(a), cy + r * sin(a))
        }
    }

    private fun turnAngle(p: FloatArray, i: Int): Float {
        val ax = p[3 * i] - p[3 * (i - 1)]; val ay = p[3 * i + 1] - p[3 * (i - 1) + 1]
        val bx = p[3 * (i + 1)] - p[3 * i]; val by = p[3 * (i + 1) + 1] - p[3 * i + 1]
        val la = hypot(ax, ay); val lb = hypot(bx, by)
        if (la < 1e-6f || lb < 1e-6f) return 0f
        return acos(((ax * bx + ay * by) / (la * lb)).coerceIn(-1f, 1f))
    }

    private fun signedArea(lx: FloatArray, ly: FloatArray, rx: FloatArray, ry: FloatArray): Float {
        var s = 0f
        val xs = lx.toList() + rx.reversed(); val ys = ly.toList() + ry.reversed()
        for (i in xs.indices) { val j = (i + 1) % xs.size; s += xs[i] * ys[j] - xs[j] * ys[i] }
        return s
    }

    private fun totalLength(p: FloatArray): Float {
        var len = 0f
        for (i in 1 until p.size / 3) len += hypot(p[3 * i] - p[3 * i - 3], p[3 * i + 1] - p[3 * i - 2])
        return len
    }

    /** Smoothed centre line (for the highlighter, which is drawn with a wide stroked paint). */
    fun centerline(points: FloatArray): Path {
        val p = smooth(points, 1.5f)
        val path = Path()
        if (p.isEmpty()) return path
        path.moveTo(p[0], p[1])
        if (p.size == 3) path.lineTo(p[0] + 0.01f, p[1])
        for (i in 1 until p.size / 3) path.lineTo(p[3 * i], p[3 * i + 1])
        return path
    }

    /** Is (x, y) within radius of the stroke's drawn shape? */
    fun hits(s: Stroke, x: Float, y: Float, radius: Float): Boolean {
        if (!s.bounds.let { x >= it.left - radius && x <= it.right + radius && y >= it.top - radius && y <= it.bottom + radius }) return false
        val pts = s.points
        val n = pts.size / 3
        for (i in 0 until n) {
            val half = if (s.tool == Tool.HIGHLIGHTER) s.width / 2 else widthAt(s.width, pts[3 * i + 2]) / 2
            val j = min(i + 1, n - 1)
            if (segmentDistance(x, y, pts[3 * i], pts[3 * i + 1], pts[3 * j], pts[3 * j + 1]) <= radius + half) return true
        }
        return false
    }

    fun segmentDistance(px: Float, py: Float, ax: Float, ay: Float, bx: Float, by: Float): Float {
        val dx = bx - ax; val dy = by - ay
        val len2 = dx * dx + dy * dy
        val t = if (len2 < 1e-9f) 0f else (((px - ax) * dx + (py - ay) * dy) / len2).coerceIn(0f, 1f)
        return hypot(px - (ax + t * dx), py - (ay + t * dy))
    }

    private const val SHARP_TURN = 0.6f        // radians (~35°)

    @Suppress("unused") private fun nearlyEqual(a: Float, b: Float) = abs(a - b) < 1e-4f
}

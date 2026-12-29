package app.reed.ink

import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.graphics.Typeface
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
        // (not RectF.union(x, y): from an empty rect it never moves right/bottom for the first point, so lines
        // drawn leftwards or upwards, and dots, got a box with no area and the eraser could never hit them)
        var l = Float.MAX_VALUE; var t = Float.MAX_VALUE; var r = -Float.MAX_VALUE; var b = -Float.MAX_VALUE
        for (i in points.indices step 3) { l = min(l, points[i]); r = max(r, points[i]); t = min(t, points[i + 1]); b = max(b, points[i + 1]) }
        RectF(l - width, t - width, r + width, b + width)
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

/**
 * Typed text on the page (handwriting turned into text): its box in page points, font size and colour, how far
 * it's turned (degrees, clockwise, about the box's centre) and its font (a NoteFonts id; "" = the system font).
 */
class TextNote(val text: String, val color: Int, val size: Float, val box: RectF, val angle: Float = 0f, val font: String = "") {
    fun toJson(): JSONObject = JSONObject().put("s", text).put("c", color).put("z", size.toDouble())
        .put("r", JSONArray(listOf(box.left, box.top, box.right, box.bottom).map { it.toDouble() }))
        .apply { if (angle != 0f) put("a", angle.toDouble()); if (font.isNotEmpty()) put("f", font) }

    /** The upright box round it (turned text takes more room). */
    val bounds: RectF get() = if (angle == 0f) box else RectF(box).also { turn(angle).mapRect(it) }

    fun contains(x: Float, y: Float, slop: Float): Boolean {
        val p = floatArrayOf(x, y)
        if (angle != 0f) turn(-angle).mapPoints(p)
        return p[0] in box.left - slop..box.right + slop && p[1] in box.top - slop..box.bottom + slop
    }

    private fun turn(degrees: Float) = Matrix().apply { setRotate(degrees, box.centerX(), box.centerY()) }

    companion object {
        /** The paint that measures and draws typed text (Arabic is shaped and runs right to left). */
        fun paint(size: Float, typeface: Typeface? = null) = Paint(Paint.ANTI_ALIAS_FLAG).apply { textSize = size; this.typeface = typeface }

        /** Text set from x (its right edge for right-to-left text, else its left edge), centred on cy, in a font (`typeface` is it). */
        fun make(text: String, color: Int, size: Float, x: Float, cy: Float, rtl: Boolean, font: String = "", typeface: Typeface? = null): TextNote {
            val p = paint(size, typeface)
            val w = p.measureText(text)
            val h = p.descent() - p.ascent()
            val left = if (rtl) x - w else x
            return TextNote(text, color, size, RectF(left, cy - h / 2, left + w, cy + h / 2), font = font)
        }

        fun fromJson(o: JSONObject): TextNote {
            val r = o.getJSONArray("r")
            return TextNote(o.getString("s"), o.getInt("c"), o.getDouble("z").toFloat(),
                RectF(r.getDouble(0).toFloat(), r.getDouble(1).toFloat(), r.getDouble(2).toFloat(), r.getDouble(3).toFloat()),
                o.optDouble("a", 0.0).toFloat(), o.optString("f", ""))
        }
    }
}

class PageInk {
    val strokes = mutableListOf<Stroke>()
    val marks = mutableListOf<TextMark>()
    val texts = mutableListOf<TextNote>()
    fun isEmpty() = strokes.isEmpty() && marks.isEmpty() && texts.isEmpty()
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
        class ToText(page: Int, val strokes: List<Pair<Int, Stroke>>, val text: TextNote) : Edit(page)
        class RemoveTexts(page: Int, val texts: List<Pair<Int, TextNote>>) : Edit(page)
        class Reshape(page: Int, val strokes: List<Pair<Stroke, Stroke>>, val texts: List<Pair<TextNote, TextNote>>) : Edit(page)   // (before, after)
        class Delete(page: Int, val strokes: List<Pair<Int, Stroke>>, val texts: List<Pair<Int, TextNote>>) : Edit(page)
    }

    val canUndo get() = undo.isNotEmpty()
    val canRedo get() = redo.isNotEmpty()

    fun page(i: Int) = pages.getOrPut(i) { PageInk() }

    fun addStroke(page: Int, stroke: Stroke) { apply(Edit.AddStroke(page, stroke)); record(Edit.AddStroke(page, stroke)) }

    fun addMark(page: Int, mark: TextMark) { apply(Edit.AddMark(page, mark)); record(Edit.AddMark(page, mark)) }

    /** Swap handwritten strokes for typed text (one undo brings the handwriting back). False if a stroke is gone already. */
    fun toText(page: Int, strokes: List<Stroke>, text: TextNote): Boolean {
        val ink = pages[page] ?: return false
        val found = strokes.map { s -> ink.strokes.indexOf(s) to s }
        if (found.any { it.first < 0 }) return false
        Edit.ToText(page, found, text).let { apply(it); record(it) }
        return true
    }

    /**
     * Move, resize and turn strokes and typed text, as one undo step. `m` maps page points: a move, an even scale and
     * a turn (lines get thicker or thinner with the scale). Returns them as they are now.
     */
    fun transform(page: Int, strokes: List<Stroke>, texts: List<TextNote>, m: Matrix): Pair<List<Stroke>, List<TextNote>> {
        val v = FloatArray(9).also { m.getValues(it) }
        val scale = hypot(v[Matrix.MSCALE_X], v[Matrix.MSKEW_Y])
        val angle = Math.toDegrees(atan2(v[Matrix.MSKEW_Y], v[Matrix.MSCALE_X]).toDouble()).toFloat()
        val xy = FloatArray(2)
        val moved = strokes.map { s ->
            s to Stroke(s.tool, s.color, s.width * scale, s.points.copyOf().also { p ->
                for (i in p.indices step 3) { xy[0] = p[i]; xy[1] = p[i + 1]; m.mapPoints(xy); p[i] = xy[0]; p[i + 1] = xy[1] }
            })
        }
        val movedTexts = texts.map { t ->
            val c = floatArrayOf(t.box.centerX(), t.box.centerY()).also { m.mapPoints(it) }
            val w = t.box.width() * scale / 2; val h = t.box.height() * scale / 2
            t to TextNote(t.text, t.color, t.size * scale, RectF(c[0] - w, c[1] - h, c[0] + w, c[1] + h), t.angle + angle, t.font)
        }
        Edit.Reshape(page, moved, movedTexts).let { apply(it); record(it) }
        return moved.map { it.second } to movedTexts.map { it.second }
    }

    /** Delete strokes and typed text, as one undo step. */
    fun delete(page: Int, strokes: List<Stroke>, texts: List<TextNote>) {
        val ink = pages[page] ?: return
        val e = Edit.Delete(page, strokes.map { ink.strokes.indexOf(it) to it }.filter { it.first >= 0 },
            texts.map { ink.texts.indexOf(it) to it }.filter { it.first >= 0 })
        if (e.strokes.isNotEmpty() || e.texts.isNotEmpty()) { apply(e); record(e) }
    }

    /** Remove strokes, text highlights and typed text under (x, y) within radius (page points). Returns true if anything went. */
    fun erase(page: Int, x: Float, y: Float, radius: Float): Boolean {
        val ink = pages[page] ?: return false
        val hitStrokes = ink.strokes.withIndex().filter { (_, s) -> InkGeometry.hits(s, x, y, radius) }.map { it.index to it.value }
        val hitMarks = ink.marks.withIndex().filter { (_, m) -> m.contains(x, y, radius) }.map { it.index to it.value }
        val hitTexts = ink.texts.withIndex().filter { (_, t) -> t.contains(x, y, radius) }.map { it.index to it.value }
        if (hitStrokes.isNotEmpty()) Edit.RemoveStrokes(page, hitStrokes).let { apply(it); record(it) }
        if (hitMarks.isNotEmpty()) Edit.RemoveMarks(page, hitMarks).let { apply(it); record(it) }
        if (hitTexts.isNotEmpty()) Edit.RemoveTexts(page, hitTexts).let { apply(it); record(it) }
        return hitStrokes.isNotEmpty() || hitMarks.isNotEmpty() || hitTexts.isNotEmpty()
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
            is Edit.ToText -> { e.strokes.map { it.second }.toSet().let { gone -> ink.strokes.removeAll { it in gone } }; ink.texts += e.text }
            is Edit.RemoveTexts -> e.texts.map { it.second }.toSet().let { gone -> ink.texts.removeAll { it in gone } }
            is Edit.Reshape -> { swap(ink.strokes, e.strokes); swap(ink.texts, e.texts) }
            is Edit.Delete -> {
                e.strokes.map { it.second }.toSet().let { gone -> ink.strokes.removeAll { it in gone } }
                e.texts.map { it.second }.toSet().let { gone -> ink.texts.removeAll { it in gone } }
            }
        }
    }

    /** Each `first` in the list is replaced by its `second`, in the same place. */
    private fun <T> swap(list: MutableList<T>, pairs: List<Pair<T, T>>) {
        for ((from, to) in pairs) { val i = list.indexOf(from); if (i >= 0) list[i] = to }
    }

    private fun revert(e: Edit) {
        val ink = page(e.page)
        when (e) {
            is Edit.AddStroke -> ink.strokes.remove(e.stroke)
            is Edit.RemoveStrokes -> e.strokes.sortedBy { it.first }.forEach { (i, s) -> ink.strokes.add(min(i, ink.strokes.size), s) }
            is Edit.AddMark -> ink.marks.remove(e.mark)
            is Edit.RemoveMarks -> e.marks.sortedBy { it.first }.forEach { (i, m) -> ink.marks.add(min(i, ink.marks.size), m) }
            is Edit.ToText -> { ink.texts.remove(e.text); e.strokes.sortedBy { it.first }.forEach { (i, s) -> ink.strokes.add(min(i, ink.strokes.size), s) } }
            is Edit.RemoveTexts -> e.texts.sortedBy { it.first }.forEach { (i, t) -> ink.texts.add(min(i, ink.texts.size), t) }
            is Edit.Reshape -> { swap(ink.strokes, e.strokes.map { it.second to it.first }); swap(ink.texts, e.texts.map { it.second to it.first }) }
            is Edit.Delete -> {
                e.strokes.sortedBy { it.first }.forEach { (i, s) -> ink.strokes.add(min(i, ink.strokes.size), s) }
                e.texts.sortedBy { it.first }.forEach { (i, t) -> ink.texts.add(min(i, ink.texts.size), t) }
            }
        }
    }

    fun save() {
        if (file == null || !dirty) return
        val pagesJson = JSONObject()
        for ((i, ink) in pages) if (!ink.isEmpty()) pagesJson.put(i.toString(), JSONObject()
            .put("strokes", JSONArray().apply { ink.strokes.forEach { put(it.toJson()) } })
            .put("marks", JSONArray().apply { ink.marks.forEach { put(it.toJson()) } })
            .put("texts", JSONArray().apply { ink.texts.forEach { put(it.toJson()) } }))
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
                    o.optJSONArray("texts")?.let { a -> for (i in 0 until a.length()) ink.texts += TextNote.fromJson(a.getJSONObject(i)) }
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
     * The filled shape of a pressure-sensitive pen stroke, built as a union of simple convex pieces:
     * a quadrilateral for every segment between samples plus a circle at every sample (the circles at
     * both ends are the round caps; the ones in between fill the outside of every turn). Every piece is
     * wound clockwise, so with the non-zero fill rule they always merge into one solid shape — sharp
     * turns and the inner side of tight curves can never leave holes.
     */
    fun outline(points: FloatArray, base: Float): Path {
        val p = smooth(points, max(base * 0.35f, 0.25f))
        val n = p.size / 3
        val path = Path().apply { fillType = Path.FillType.WINDING }
        if (n == 0) return path
        val half = FloatArray(n) { widthAt(base, p[3 * it + 2]) / 2 }
        if (n == 1 || totalLength(p) < base * 0.3f) {        // a dot
            path.addCircle(p[0], p[1], half[0], Path.Direction.CW)
            return path
        }
        for (i in 0 until n - 1) {
            val x0 = p[3 * i]; val y0 = p[3 * i + 1]; val x1 = p[3 * i + 3]; val y1 = p[3 * i + 4]
            var dx = x1 - x0; var dy = y1 - y0
            val d = hypot(dx, dy)
            if (d < 1e-5f) continue
            dx /= d; dy /= d
            // corners: left/right of each end, perpendicular to this segment
            val ax = x0 - dy * half[i]; val ay = y0 + dx * half[i]
            val bx = x1 - dy * half[i + 1]; val by = y1 + dx * half[i + 1]
            val cx = x1 + dy * half[i + 1]; val cy = y1 - dx * half[i + 1]
            val ex = x0 + dy * half[i]; val ey = y0 - dx * half[i]
            val area = (ax * by - bx * ay) + (bx * cy - cx * by) + (cx * ey - ex * cy) + (ex * ay - ax * ey)
            if (area > 0) {            // positive area = clockwise on screen (y points down)
                path.moveTo(ax, ay); path.lineTo(bx, by); path.lineTo(cx, cy); path.lineTo(ex, ey)
            } else {
                path.moveTo(ex, ey); path.lineTo(cx, cy); path.lineTo(bx, by); path.lineTo(ax, ay)
            }
            path.close()
        }
        for (i in 0 until n) path.addCircle(p[3 * i], p[3 * i + 1], half[i], Path.Direction.CW)
        return path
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

    /** Is (x, y) inside the closed outline through these x, y pairs (a lasso)? */
    fun inside(outline: FloatArray, x: Float, y: Float): Boolean {
        var inside = false
        var j = outline.size - 2
        for (i in outline.indices step 2) {
            val xi = outline[i]; val yi = outline[i + 1]; val xj = outline[j]; val yj = outline[j + 1]
            if ((yi > y) != (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside
            j = i
        }
        return inside
    }

    fun segmentDistance(px: Float, py: Float, ax: Float, ay: Float, bx: Float, by: Float): Float {
        val dx = bx - ax; val dy = by - ay
        val len2 = dx * dx + dy * dy
        val t = if (len2 < 1e-9f) 0f else (((px - ax) * dx + (py - ay) * dy) / len2).coerceIn(0f, 1f)
        return hypot(px - (ax + t * dx), py - (ay + t * dy))
    }

}

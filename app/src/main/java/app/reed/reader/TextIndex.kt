package app.reed.reader

import android.graphics.RectF
import app.reed.pdf.PageText

/** Hit-testing and selection over one page's characters (port of desktop reed's PageText). */
class TextIndex(val text: PageText) {
    val size get() = text.size

    private fun box(i: Int) = RectF(text.boxes[4 * i], text.boxes[4 * i + 1], text.boxes[4 * i + 2], text.boxes[4 * i + 3])

    fun charAt(x: Float, y: Float, tol: Float): Int? {
        for (i in 0 until size) {
            val b = text.boxes
            if (x >= b[4 * i] - tol && x <= b[4 * i + 2] + tol && y >= b[4 * i + 1] - tol && y <= b[4 * i + 3] + tol) return i
        }
        return null
    }

    /** Closest character, strongly preferring the line under the point. */
    fun nearest(x: Float, y: Float): Int? {
        var best: Int? = null
        var bestD = Float.MAX_VALUE
        val b = text.boxes
        for (i in 0 until size) {
            val dx = maxOf(b[4 * i] - x, 0f, x - b[4 * i + 2])
            val dy = maxOf(b[4 * i + 1] - y, 0f, y - b[4 * i + 3])
            val d = dy * 4 + dx
            if (d < bestD) { bestD = d; best = i }
        }
        return best
    }

    fun wordBounds(i: Int): Pair<Int, Int> {
        val line = text.lines[i]
        var lo = i; var hi = i
        while (lo > 0 && text.lines[lo - 1] == line && !text.chars[lo - 1].isWhitespace()) lo--
        while (hi < size - 1 && text.lines[hi + 1] == line && !text.chars[hi + 1].isWhitespace()) hi++
        return lo to hi
    }

    fun text(lo: Int, hi: Int): String {
        val sb = StringBuilder()
        var prev = -1
        for (i in lo..hi) {
            if (prev >= 0 && text.lines[i] != prev) sb.append('\n')
            sb.append(text.chars[i]); prev = text.lines[i]
        }
        return sb.toString()
    }

    /** One rectangle per line segment of the range, for drawing a selection or highlight. */
    fun rects(lo: Int, hi: Int): List<RectF> {
        val out = ArrayList<RectF>()
        var cur: RectF? = null
        var curLine = -1
        for (i in lo..hi) {
            val r = box(i)
            if (cur != null && text.lines[i] == curLine) cur.union(r) else { cur?.let { out += it }; cur = r; curLine = text.lines[i] }
        }
        cur?.let { out += it }
        return out
    }
}

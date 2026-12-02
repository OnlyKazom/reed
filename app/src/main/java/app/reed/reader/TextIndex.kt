package app.reed.reader

import android.graphics.RectF
import app.reed.pdf.PageText

/** Hit-testing and selection over one page's characters (port of desktop reed's PageText). */
class TextIndex(val text: PageText) {
    val size get() = text.size

    /** Which printed line each character is on. MuPDF sometimes cuts one printed line into pieces
     *  (justified slides store every word separately, without spaces); pieces that follow each other
     *  on the same baseline, not too far apart, count as one line here. */
    val rows: IntArray = rows(text)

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
        // not the full stop, comma, bracket or quote around it (inside it stays: don't, COVID-19; so do 50%, #3)
        var a = lo; var b = hi
        while (a < b && isPunct(text.chars[a])) a++
        while (b > a && isPunct(text.chars[b])) b--
        return if (a == b && isPunct(text.chars[a])) lo to hi else a to b    // nothing but punctuation (a dash…): that, then
    }

    private fun isPunct(c: Char) = c !in KEEP_IN_WORDS && when (Character.getType(c).toByte()) {
        Character.CONNECTOR_PUNCTUATION, Character.DASH_PUNCTUATION, Character.START_PUNCTUATION, Character.END_PUNCTUATION,
        Character.INITIAL_QUOTE_PUNCTUATION, Character.FINAL_QUOTE_PUNCTUATION, Character.OTHER_PUNCTUATION -> true
        else -> false
    }

    fun text(lo: Int, hi: Int): String {
        val sb = StringBuilder()
        var prev = -1
        for (i in lo..hi) {
            if (prev >= 0 && text.lines[i] != text.lines[prev]) {
                if (rows[i] != rows[prev]) sb.append('\n')
                else if (!text.chars[i].isWhitespace() && !text.chars[prev].isWhitespace()) sb.append(' ')   // words stored as pieces
            }
            sb.append(text.chars[i]); prev = i
        }
        return sb.toString()
    }

    /** One rectangle per printed line of the range (gaps between its words filled), for drawing a selection or highlight. */
    fun rects(lo: Int, hi: Int): List<RectF> {
        val out = ArrayList<RectF>()
        var cur: RectF? = null
        var curRow = -1
        for (i in lo..hi) {
            val r = box(i)
            if (cur != null && rows[i] == curRow) cur.union(r) else { cur?.let { out += it }; cur = r; curRow = rows[i] }
        }
        cur?.let { out += it }
        return out
    }

    /** The box of character i, in page points. */
    fun charBox(i: Int) = box(i)

    companion object {
        const val KEEP_IN_WORDS = "%‰#&@§"        // punctuation that belongs to the word it's on (selecting a word keeps it)

        fun rows(text: PageText): IntArray {
            val n = text.size
            val b = text.boxes
            val out = IntArray(n)
            var row = 0
            var i = 0
            var prev: FloatArray? = null            // bbox of the previous piece
            while (i < n) {
                val line = text.lines[i]
                var j = i
                val p = floatArrayOf(b[4 * i], b[4 * i + 1], b[4 * i + 2], b[4 * i + 3])
                while (j < n && text.lines[j] == line) {
                    p[0] = minOf(p[0], b[4 * j]); p[1] = minOf(p[1], b[4 * j + 1]); p[2] = maxOf(p[2], b[4 * j + 2]); p[3] = maxOf(p[3], b[4 * j + 3])
                    j++
                }
                if (prev != null) {
                    val h = minOf(p[3] - p[1], prev[3] - prev[1])
                    val overlap = minOf(p[3], prev[3]) - maxOf(p[1], prev[1])
                    val gap = when {
                        p[0] >= prev[2] - 1 -> p[0] - prev[2]          // continues to the right
                        p[2] <= prev[0] + 1 -> prev[0] - p[2]          // right-to-left text continues to the left
                        else -> null
                    }
                    if (!(h > 0 && overlap > 0.5f * h && gap != null && gap <= 2.5f * h)) row++
                }
                for (k in i until j) out[k] = row
                prev = p
                i = j
            }
            return out
        }
    }
}

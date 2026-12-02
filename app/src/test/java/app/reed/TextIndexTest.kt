package app.reed

import app.reed.pdf.PageText
import app.reed.reader.TextIndex
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** Lines that a PDF stores word by word (justified slides) are still one line for selection. */
@RunWith(RobolectricTestRunner::class)
class TextIndexTest {
    /** Characters 10 pt wide, 12 pt tall; each word is its own MuPDF "line", like those slides. */
    private fun page(vararg words: Triple<String, Float, Float>): PageText {
        val boxes = ArrayList<Float>(); val chars = StringBuilder(); val lines = ArrayList<Int>()
        words.forEachIndexed { line, (w, x0, y) ->
            w.forEachIndexed { k, c -> boxes += listOf(x0 + 10 * k, y, x0 + 10 * k + 10, y + 12); chars.append(c); lines += line }
        }
        return PageText(boxes.toFloatArray(), chars.toString(), lines.toIntArray())
    }

    @Test fun wordPiecesOnOneBaselineAreOneLine() {
        // "Usually affects children" with wide justified gaps (9 pt), then "years" on the next line
        val t = TextIndex(page(Triple("Usually", 0f, 100f), Triple("affects", 79f, 100f), Triple("children", 158f, 100f), Triple("years", 0f, 116f)))
        val all = t.text(0, t.size - 1)
        assertEquals("Usually affects children\nyears", all)
        val r = t.rects(0, t.size - 1)
        assertEquals("one band for the first line, one for the second", 2, r.size)
        assertEquals(0f, r[0].left); assertEquals(238f, r[0].right)
        assertEquals("a word is still a word", 7 to 13, t.wordBounds(9))
    }

    @Test fun farApartPiecesStaySeparate() {
        // table cells: the gap (200 pt) is far wider than a word space
        val t = TextIndex(page(Triple("Mitral", 0f, 100f), Triple("Aortic", 260f, 100f)))
        assertEquals("Mitral\nAortic", t.text(0, t.size - 1))
        assertEquals(2, t.rects(0, t.size - 1).size)
    }

    /** Selecting a word: the punctuation at its ends stays out, the punctuation inside it stays in. */
    @Test fun aWordWithoutThePunctuationNextToIt() {
        fun word(line: String, at: String): String {
            val t = TextIndex(page(Triple(line, 0f, 100f)))
            val (lo, hi) = t.wordBounds(line.indexOf(at))
            return line.substring(lo, hi + 1)
        }
        assertEquals("heart", word("the heart, and", "ea"))
        assertEquals("lungs", word("see (lungs).", "un"))
        assertEquals("quoted", word("“quoted” word", "uot"))
        assertEquals("القلب", word("القلب، والرئة", "قل"))                 // the Arabic comma too
        assertEquals("don't", word("don't stop", "on"))
        assertEquals("COVID-19", word("COVID-19, again", "VI"))
        assertEquals("50%", word("about 50% of", "50"))
        assertEquals("كَتَبَ", word("كَتَبَ.", "كَ"))                          // Arabic vowel marks belong to the word
        assertEquals("...", word("wait ... then", "..."))                  // nothing but punctuation: kept as it is
    }

    @Test fun rightToLeftPiecesJoinToo() {
        val t = TextIndex(page(Triple("abc", 200f, 100f), Triple("def", 160f, 100f)))     // second piece continues to the left
        assertEquals(1, t.rects(0, t.size - 1).size)
    }
}

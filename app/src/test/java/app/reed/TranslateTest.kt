package app.reed

import app.reed.reader.Translate
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/** Reading Google Translate's answer and cleaning up selected PDF text (= desktop translate.py). */
@RunWith(RobolectricTestRunner::class)
class TranslateTest {
    private val google = """{"sentences":[{"trans":"اشتعال","orig":"inflammation"}],"src":"en",
        "dict":[{"pos":"noun","terms":["التهاب","اشتعال","تأجيج"]}],
        "definitions":[{"pos":"noun","entry":[{"gloss":"a reddened, swollen, hot, painful part of the body."}]}]}"""

    @Test fun googlesAnswerIsRead() {
        val r = Translate.parse(google)
        assertEquals("التهاب", r.translation)               // a word: the dictionary's first meaning
        assertEquals(listOf("noun" to listOf("التهاب", "اشتعال", "تأجيج")), r.meanings)
        assertEquals(listOf("noun" to "a reddened, swollen, hot, painful part of the body."), r.definitions)
        assertEquals("يضخ القلب", Translate.parse("""{"sentences":[{"trans":"يضخ "},{"trans":"القلب"}]}""").translation)
    }

    @Test fun pdfLinesBecomeRunningText() {
        assertEquals("the inflammation of the heart", Translate.clean("the inflam-\nmation of the\n  heart "))
    }
}

package app.reed.ink

import android.graphics.RectF
import android.os.Handler
import android.os.Looper
import app.reed.reader.PageView
import com.google.android.gms.tasks.Tasks
import com.google.mlkit.common.model.DownloadConditions
import com.google.mlkit.common.model.RemoteModelManager
import com.google.mlkit.vision.digitalink.recognition.DigitalInkRecognition
import com.google.mlkit.vision.digitalink.recognition.DigitalInkRecognitionModel
import com.google.mlkit.vision.digitalink.recognition.DigitalInkRecognitionModelIdentifier
import com.google.mlkit.vision.digitalink.recognition.DigitalInkRecognizer
import com.google.mlkit.vision.digitalink.recognition.DigitalInkRecognizerOptions
import com.google.mlkit.vision.digitalink.recognition.Ink
import com.google.mlkit.vision.digitalink.recognition.RecognitionContext
import com.google.mlkit.vision.digitalink.recognition.WritingArea
import kotlin.math.hypot
import kotlin.math.min

/*
 * EXPERIMENTAL: handwriting → typed text. While it's switched on (the "T" in the reader's pen palette), what the pen
 * writes turns into typed text, Arabic or English, as soon as the pen pauses. Recognition is Google's ML Kit Digital
 * Ink, on the tablet itself; each language's model is downloaded once (about 20 MB each).
 *
 * To remove it: delete this file and HandwritingTest.kt, the ML Kit line in app/build.gradle.kts, and the lines marked
 * "handwriting → text (experimental)" in ReaderScreen.kt (the T button, its font menu and the "text" icon go with
 * them). Text already made stays on the pages: typed text is ordinary page ink (TextNote in Ink.kt, fonts in
 * NoteFonts.kt and assets/fonts), and an undo still brings the handwriting back.
 */

/** Reads handwriting. */
interface Recognizer {
    /** The text in these strokes (page points, shown at `zoom`), written in `lang` ("en" or "ar"); null when there's none. */
    fun recognize(strokes: List<Stroke>, zoom: Float, lang: String, done: (String?) -> Unit)
}

/** Watches what the pen writes on [view]; when it pauses, the strokes since the last pause become typed text (in [font]'s NoteFonts font). */
class Handwriting(private val view: PageView, private val recognizer: Recognizer, private val font: () -> String = { "" }) {
    private val handler = Handler(Looper.getMainLooper())
    private val pending = mutableListOf<Stroke>()
    private var page = -1
    private var attached = true
    private val pause = Runnable { if (view.inking) later() else flush() }     // still writing: wait for the next lift
    private val listener: (Int, Stroke) -> Unit = { page, s -> stroke(page, s) }

    init { view.onPenStroke = listener }

    fun detach() {
        attached = false
        handler.removeCallbacks(pause)
        if (view.onPenStroke === listener) view.onPenStroke = null
    }

    private fun later() { handler.removeCallbacks(pause); handler.postDelayed(pause, PAUSE_MS) }

    private fun stroke(page: Int, s: Stroke) {
        // a new line (or a stroke far away, or on another page) is a new piece of writing
        if (pending.isNotEmpty() && (page != this.page || !near(s))) flush()
        this.page = page
        pending += s
        later()
    }

    private fun near(s: Stroke): Boolean {
        val box = boxOf(pending)
        val h = maxOf(box.height(), 12f)
        return RectF.intersects(RectF(box.left - 2 * h, box.top - 0.8f * h, box.right + 2 * h, box.bottom + 0.8f * h), s.bounds)
    }

    private fun flush() {
        handler.removeCallbacks(pause)
        val strokes = pending.filter { view.ink.pages[page]?.strokes?.contains(it) == true }     // (some may be erased already)
        val page = page
        pending.clear()
        if (strokes.isEmpty()) return
        val rtl = rightToLeft(strokes)
        recognizer.recognize(strokes, view.zoom, if (rtl) "ar" else "en") { text ->
            val t = text?.trim().orEmpty()
            if (attached && t.isNotEmpty()) view.replaceWithText(page, strokes, textFor(t, strokes, rtl))
        }
    }

    /** Typed text in the handwriting's place: as wide as it was written at most, and no taller. */
    private fun textFor(text: String, strokes: List<Stroke>, rtl: Boolean): TextNote {
        val box = boxOf(strokes)
        val font = font()
        val typeface = NoteFonts.typeface(view.context.assets, font)
        val probe = TextNote.paint(100f, typeface)
        val byHeight = box.height() / ((probe.descent() - probe.ascent()) / 100f)
        val byWidth = box.width() / (probe.measureText(text) / 100f)
        val size = min(byHeight, byWidth).coerceIn(6f, 72f)
        return TextNote.make(text, strokes[0].color, size, if (rtl) box.right else box.left, box.centerY(), rtl, font, typeface)
    }

    companion object {
        const val PAUSE_MS = 900L

        private fun boxOf(strokes: List<Stroke>) = RectF(strokes[0].bounds).apply { strokes.forEach { union(it.bounds) } }

        private fun length(s: Stroke): Float {
            var len = 0f
            for (i in 3 until s.points.size step 3) len += hypot(s.points[i] - s.points[i - 3], s.points[i + 1] - s.points[i - 2])
            return len
        }

        /**
         * Arabic is written right to left: a word's pieces mostly come one after another leftwards (each later piece
         * voting), and a single joined piece starts at its right end. Dots and other small marks don't count: they're
         * added afterwards, anywhere (like an English t crossed at the end of the word).
         */
        fun rightToLeft(strokes: List<Stroke>): Boolean {
            val longest = strokes.maxOf { length(it) }
            val main = strokes.filter { length(it) >= longest * 0.3f }
            var vote = 0
            for (a in main.indices) for (b in a + 1 until main.size) vote += Math.signum(main[b].bounds.centerX() - main[a].bounds.centerX()).toInt()
            if (vote != 0) return vote < 0
            val p = strokes.maxBy { length(it) }.points
            return p[p.size - 3] < p[0]
        }
    }
}

/** Google's ML Kit Digital Ink: English and Arabic, recognised on the device once the models are downloaded. */
class MlKitRecognizer : Recognizer {
    private val models = mapOf("en" to DigitalInkRecognitionModelIdentifier.EN_US, "ar" to DigitalInkRecognitionModelIdentifier.AR)
        .mapValues { DigitalInkRecognitionModel.builder(it.value).build() }
    private val clients = HashMap<String, DigitalInkRecognizer>()

    /** Gets both models onto the device (only the first time: `downloading` is called then). */
    fun prepare(downloading: () -> Unit, done: (Boolean) -> Unit) {
        val manager = RemoteModelManager.getInstance()
        Tasks.whenAllSuccess<Boolean>(models.values.map { manager.isModelDownloaded(it) }).addOnCompleteListener { have ->
            if (have.isSuccessful && have.result.all { it }) { done(true); return@addOnCompleteListener }
            downloading()
            Tasks.whenAll(models.values.map { manager.download(it, DownloadConditions.Builder().build()) })
                .addOnCompleteListener { done(it.isSuccessful) }
        }
    }

    override fun recognize(strokes: List<Stroke>, zoom: Float, lang: String, done: (String?) -> Unit) {
        // as it was on screen, in a writing area half a line taller and wider all round (tried on the tablet: without one,
        // or with the whole screen as the area, it reads far worse)
        val box = RectF(strokes[0].bounds).apply { strokes.forEach { union(it.bounds) } }
        val h = box.height() * zoom; val w = box.width() * zoom
        val ink = Ink.builder()
        for (s in strokes) {
            val b = Ink.Stroke.builder()
            for (i in s.points.indices step 3) b.addPoint(Ink.Point.create((s.points[i] - box.left) * zoom + h / 2, (s.points[i + 1] - box.top) * zoom + h / 2))
            ink.addStroke(b.build())
        }
        val area = RecognitionContext.builder().setPreContext("").setWritingArea(WritingArea(w + h, 2 * h)).build()
        val client = clients.getOrPut(lang) { DigitalInkRecognition.getClient(DigitalInkRecognizerOptions.builder(models.getValue(lang)).build()) }
        client.recognize(ink.build(), area)
            .addOnSuccessListener { done(it.candidates.firstOrNull()?.text) }
            .addOnFailureListener { done(null) }
    }

    fun close() = clients.values.forEach { it.close() }
}

package app.reed.reader

import android.net.Uri
import com.google.android.gms.tasks.Task
import com.google.mlkit.common.model.DownloadConditions
import com.google.mlkit.nl.translate.TranslateLanguage
import com.google.mlkit.nl.translate.Translation
import com.google.mlkit.nl.translate.TranslatorOptions
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/**
 * Translating selected text into Arabic (= desktop `translate.py`). With internet: Google Translate's free address
 * (no key, no account), which also gives a word's other meanings and its definitions. Without: Google's ML Kit on the
 * tablet itself (English → Arabic, translation only), its model downloaded once on Wi-Fi ([prepareOffline]).
 */
object Translate {
    const val TARGET = "ar"
    private const val MAX_CHARS = 5000
    private val URL_ = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=$TARGET&hl=en&dj=1&dt=t&dt=bd&dt=md"

    data class Result(
        val translation: String,
        val meanings: List<Pair<String, List<String>>> = emptyList(),     // part of speech → words
        val definitions: List<Pair<String, String>> = emptyList(),        // part of speech → definition
        val offline: Boolean = false,
    )

    /** What the reader asks; tests put a stand-in here. */
    var engine: suspend (String) -> Result = { text -> translate(text) }

    /** Text as selected in a PDF made into running text: words split at a line end joined, line breaks → spaces. */
    fun clean(text: String): String =
        text.replace(Regex("""(\w)-\s*\n\s*(\w)"""), "$1$2").replace(Regex("""\s+"""), " ").trim()

    fun parse(json: String): Result {
        val o = JSONObject(json)
        val sentences = o.optJSONArray("sentences")
        val translation = buildString {
            for (i in 0 until (sentences?.length() ?: 0)) append(sentences!!.getJSONObject(i).optString("trans"))
        }.trim()
        val meanings = mutableListOf<Pair<String, List<String>>>()
        o.optJSONArray("dict")?.let { d ->
            for (i in 0 until d.length()) {
                val e = d.getJSONObject(i)
                val terms = e.optJSONArray("terms") ?: continue
                meanings += e.optString("pos") to (0 until minOf(terms.length(), 5)).map { terms.getString(it) }
            }
        }
        val definitions = mutableListOf<Pair<String, String>>()
        o.optJSONArray("definitions")?.let { d ->
            for (i in 0 until d.length()) {
                val e = d.getJSONObject(i)
                val entries = e.optJSONArray("entry") ?: continue
                for (k in 0 until minOf(entries.length(), 3)) {
                    val gloss = entries.getJSONObject(k).optString("gloss")
                    if (gloss.isNotEmpty()) definitions += e.optString("pos") to gloss
                }
            }
        }
        // for a single word, the dictionary's first meaning is the better one ("inflammation": التهاب, not اشتعال)
        val best = meanings.firstOrNull()?.second?.firstOrNull()
        return Result(best ?: translation, meanings, definitions)
    }

    /** Online when it can be, on the tablet when it can't. Throws with a message for the box when neither works. */
    suspend fun translate(text: String): Result {
        val t = text.take(MAX_CHARS)
        return try {
            withContext(Dispatchers.IO) { online(t) }
        } catch (e: Exception) {
            offline(t)
        }
    }

    private fun online(text: String): Result {
        val c = URL(URL_).openConnection() as HttpURLConnection
        try {
            c.connectTimeout = 5000; c.readTimeout = 8000
            c.requestMethod = "POST"; c.doOutput = true
            c.setRequestProperty("Content-Type", "application/x-www-form-urlencoded;charset=utf-8")
            // Android's own "Dalvik/…" name gets sent to Google's "are you a robot?" page (then it always went offline)
            c.setRequestProperty("User-Agent", "Mozilla/5.0")
            c.instanceFollowRedirects = false
            c.outputStream.use { it.write(("q=" + URLEncoder.encode(text, "UTF-8")).toByteArray()) }
            if (c.responseCode != 200) error("Google said ${c.responseCode}")
            return parse(c.inputStream.bufferedReader().readText())
        } finally {
            c.disconnect()
        }
    }

    private val options = TranslatorOptions.Builder()
        .setSourceLanguage(TranslateLanguage.ENGLISH).setTargetLanguage(TranslateLanguage.ARABIC).build()
    private val translator by lazy { Translation.getClient(options) }
    private val onWifi get() = DownloadConditions.Builder().requireWifi().build()

    /** Gets the offline model onto the tablet (about 30 MB, on Wi-Fi, once; nothing happens once it's there). */
    fun prepareOffline() {
        runCatching { translator.downloadModelIfNeeded(onWifi) }
    }

    private suspend fun offline(text: String): Result = try {
        // finishes at once when the model is already here; without it (and no internet) it would wait for ever
        withTimeout(1500) { translator.downloadModelIfNeeded(onWifi).await() }
        Result(translator.translate(text).await(), offline = true)
    } catch (e: Exception) {
        throw IllegalStateException("No internet, and offline translation isn't ready yet: open a book once on Wi-Fi to get it.")
    }

    fun searchUri(text: String): Uri = Uri.parse("https://www.google.com/search?q=" + URLEncoder.encode(text.take(300), "UTF-8"))
}

private suspend fun <T> Task<T>.await(): T = suspendCancellableCoroutine { cont ->
    addOnSuccessListener { cont.resume(it) }
    addOnFailureListener { cont.resumeWithException(it) }
    addOnCanceledListener { cont.cancel() }
}

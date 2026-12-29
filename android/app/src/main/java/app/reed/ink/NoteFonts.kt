package app.reed.ink

import android.content.res.AssetManager
import android.graphics.Typeface
import android.graphics.fonts.Font
import android.graphics.fonts.FontFamily
import android.os.Build

/**
 * The fonts typed text can be set in (assets/fonts, all SIL Open Font License). Each covers English and Arabic;
 * a choice can pair two fonts (the second for what the first lacks), and the system font fills any other gap.
 */
object NoteFonts {
    class Choice(val id: String, val name: String, val files: List<String>)

    val all = listOf(
        Choice("", "Default", emptyList()),
        Choice("handwriting", "Handwriting", listOf("Caveat.ttf", "ArefRuqaa-Regular.ttf")),    // Caveat for English, Ruqaa for Arabic
        Choice("amiri", "Amiri", listOf("Amiri-Regular.ttf")),
        Choice("plex", "IBM Plex", listOf("IBMPlexSansArabic-Regular.ttf")),
        Choice("cairo", "Cairo", listOf("Cairo.ttf")),
        Choice("kufi", "Kufi", listOf("NotoKufiArabic.ttf")),
    )

    private val cache = HashMap<String, Typeface>()

    fun typeface(assets: AssetManager, id: String): Typeface = cache.getOrPut(id) {
        val files = all.firstOrNull { it.id == id }?.files.orEmpty()
        if (files.isEmpty()) return@getOrPut Typeface.DEFAULT
        runCatching {
            if (Build.VERSION.SDK_INT >= 29) {
                val families = files.map { FontFamily.Builder(Font.Builder(assets, "fonts/$it").build()).build() }
                Typeface.CustomFallbackBuilder(families[0]).apply { families.drop(1).forEach { addCustomFallback(it) } }
                    .setSystemFallback("sans-serif").build()
            } else Typeface.createFromAsset(assets, "fonts/${files[0]}")
        }.getOrDefault(Typeface.DEFAULT)
    }
}

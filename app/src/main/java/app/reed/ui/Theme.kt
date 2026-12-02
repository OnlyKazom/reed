package app.reed.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

/** Same look as desktop reed, "sketchbook": ink on paper, after the quiet hand-drawn manga of Tsukumizu.
 *  Bars, panels, columns and menus are sheets of paper with hand-drawn ink outlines ([sketch]); what's
 *  selected or dropped onto gets screentone dots ([tone]); folders are colour washes inside ink lines. */
object Reed {
    val ink = Color(0xFF3A3733)              // lines, icons, what's selected
    fun ink(alpha: Float) = ink.copy(alpha = alpha)
    val accent get() = ink

    val text = Color(0xFF33312E)
    val dim = Color(0xFF8A847A)
    val paper = Color(0xFFF3EFE6)            // the window (or a picture you choose, washed over with it)
    val sheet = Color(0xFFFBF9F4)            // bars, panels, menus
    val backdrop = paper
    /** How solid bars, panels, columns and menus are: Settings → Panel transparency. Compose state, so they follow at once. */
    var panelOpacity by mutableFloatStateOf(0.88f)
    /** Floating panels and menus: paper. */
    val panel get() = sheet.copy(alpha = panelOpacity)
    val menu get() = sheet.copy(alpha = panelOpacity)
    val panelSolid = sheet
    val frame = ink(0.88f)                  // the outline of panels, columns and menus
    val card get() = sheet.copy(alpha = panelOpacity)     // columns, side panels
    val groupCard = ink(0.035f)             // a group inside a column: a faint pencil wash
    val border = Color(0x383A3733)
    val hover = Color(0x123A3733)
    val wash = Color(0x0F3A3733)            // input fields and soft fills
    val danger = Color(0xFFB9473F)           // red ink: late deadlines, deleting
    val onDark = Color.White                 // text and icons over a dark part of a background picture
    val onDarkDim = Color(0xFFE4DFD6)

    // (white inside a glass panel over a dark part of the background picture: see LocalOnDark)
    val title @Composable get() = TextStyle(fontSize = 28.sp, fontWeight = FontWeight.SemiBold, color = onInk())
    val heading @Composable get() = TextStyle(fontSize = 17.sp, fontWeight = FontWeight.SemiBold, color = onInk())
    val body @Composable get() = TextStyle(fontSize = 15.sp, color = onInk())
    val small @Composable get() = TextStyle(fontSize = 13.sp, color = onInkDim())

    val folderColors = listOf("#8ab4ff", "#7ad7c4", "#9ee493", "#f6d365", "#ffb37a", "#ff8fa3",
        "#d29bff", "#a3a8b8", "#5fb3ff", "#ff7a7a", "#c7a27a", "#6be0ff")
    val emojis = listOf("", "📚", "📖", "📝", "🧠", "🫀", "🫁", "🦴", "🧬", "🩺", "💊", "🔬",
        "🧪", "🦠", "🩻", "🎓", "📐", "💻", "⚖️", "🌍", "🎨", "🎵", "💡", "⭐")

    // ink palettes
    val penColors = listOf(0xFF14182A, 0xFF2F5BEA, 0xFFE0343F, 0xFF1E9E5A, 0xFF8A3FD1, 0xFFE07B1A).map { it.toInt() }
    val markerColors = listOf(0xFFFFD600, 0xFF7CE07C, 0xFFFF8FB8, 0xFF7CC4FF, 0xFFFFA347).map { it.toInt() }
    val penWidths = listOf(0.8f, 1.6f, 2.8f, 4.5f)
    val markerWidths = listOf(9f, 14f, 22f)
}

fun hexColor(hex: String): Color = Color(android.graphics.Color.parseColor(hex))

fun mix(a: Color, b: Color, t: Float) = Color(a.red + (b.red - a.red) * t, a.green + (b.green - a.green) * t, a.blue + (b.blue - a.blue) * t)

/** A folder's colour as the sketchbook shows it: a soft watercolour wash of the same hue. */
fun wash(c: Color): Color {
    val hsl = FloatArray(3)
    androidx.core.graphics.ColorUtils.colorToHSL(c.toArgb(), hsl)
    return Color.hsl(hsl[0], hsl[1] * 0.55f, 0.62f + hsl[2] * 0.18f)
}

@Composable
fun ReedTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = lightColorScheme(
            primary = Reed.ink, onPrimary = Reed.sheet, background = Reed.paper, surface = Reed.sheet,
            onSurface = Reed.text, onBackground = Reed.text, surfaceVariant = Reed.paper, onSurfaceVariant = Reed.dim,
            surfaceContainerHigh = Reed.sheet, surfaceContainer = Reed.sheet, surfaceContainerLow = Reed.sheet,
            surfaceContainerHighest = Reed.paper, outline = Reed.border, secondaryContainer = Reed.ink(0.1f),
        ),
        content = content,
    )
}

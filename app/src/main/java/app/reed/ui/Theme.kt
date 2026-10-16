package app.reed.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

/** Same palette as desktop reed: a calm dark background, and one "frame colour" (picked in Settings)
 *  that frames and tints the columns, panels and menus and marks what's selected or active. */
object Reed {
    /** The frame colour. Compose state, so everything drawn with it follows a change at once. */
    var secondary by mutableStateOf(Color(0xFFF0A35E))
    val accent get() = secondary            // selected / active things use the frame colour too
    fun secondary(alpha: Float) = secondary.copy(alpha = alpha)
    val frameColors = listOf("Amber" to 0xFFF0A35E, "Peach" to 0xFFF4B08A, "Terracotta" to 0xFFDF7B5B, "Coral" to 0xFFEE8579,
        "Rose" to 0xFFE3909E, "Plum" to 0xFFC58FB6, "Honey" to 0xFFE3C06B, "Sage" to 0xFFA7BB8C)

    val text = Color(0xFFEEF0F6)
    val dim = Color(0xFFA3A8B8)
    val backdrop = Color(0xFF10121A)
    /** Floating panels (slightly see-through), tinted with the frame colour. */
    val panel get() = mix(Color(0xFF181A24), secondary, 0.30f).copy(alpha = 0.95f)
    /** Menus and sheets. */
    val menu get() = mix(Color(0xFF1E212D), secondary, 0.24f)
    val panelSolid = Color(0xFF1E212D)
    val frame get() = secondary(0.8f)        // the outline of panels, columns and menus
    val card get() = secondary(0.14f)        // columns, side panel
    val groupCard get() = secondary(0.12f)   // a group inside a column
    val border = Color(0x17FFFFFF)
    val hover = Color(0x14FFFFFF)
    val danger = Color(0xFFFF8A8A)

    val title = TextStyle(fontSize = 28.sp, fontWeight = FontWeight.SemiBold, color = text)
    val heading = TextStyle(fontSize = 17.sp, fontWeight = FontWeight.SemiBold, color = text)
    val body = TextStyle(fontSize = 15.sp, color = text)
    val small = TextStyle(fontSize = 13.sp, color = dim)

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

/** Text drawn on a solid patch of the frame colour. */
fun onSecondary(): Color = if (Reed.secondary.luminance() > 0.35f) Color(0xFF1B140F) else Color.White

@Composable
fun ReedTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Reed.accent, onPrimary = onSecondary(), background = Reed.backdrop, surface = Reed.panelSolid,
            onSurface = Reed.text, onBackground = Reed.text, surfaceVariant = Color(0xFF272A38), onSurfaceVariant = Reed.dim,
            surfaceContainerHigh = Reed.panelSolid, surfaceContainer = Reed.panelSolid, outline = Color(0x40FFFFFF),
        ),
        content = content,
    )
}

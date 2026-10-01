package app.reed.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

/** Same palette as desktop reed: dark, calm, one soft-blue accent. */
object Reed {
    val accent = Color(0xFF8AB4FF)
    val text = Color(0xFFEEF0F6)
    val dim = Color(0xFFA3A8B8)
    val backdrop = Color(0xFF10121A)
    val panel = Color(0xF2181A24)          // floating panels (slightly see-through)
    val panelSolid = Color(0xFF1E212D)
    val card = Color(0x0FFFFFFF)            // columns, side panel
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

@Composable
fun ReedTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Reed.accent, onPrimary = Color(0xFF0D1020), background = Reed.backdrop, surface = Reed.panelSolid,
            onSurface = Reed.text, onBackground = Reed.text, surfaceVariant = Color(0xFF272A38), onSurfaceVariant = Reed.dim,
            surfaceContainerHigh = Reed.panelSolid, surfaceContainer = Reed.panelSolid, outline = Color(0x40FFFFFF),
        ),
        content = content,
    )
}

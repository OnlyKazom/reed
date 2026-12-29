package app.reed.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.unit.dp

/** Line icons drawn from SVG path data (the same set as desktop reed, plus the ink tools). */
object ReedIcons {
    private fun circle(cx: Float, cy: Float, r: Float) = "M${cx - r} $cy a$r $r 0 1 0 ${2 * r} 0 a$r $r 0 1 0 ${-2 * r} 0"

    private val paths = mapOf(
        "menu" to listOf("M4 7h16M4 12h16M4 17h16"),
        "back" to listOf("M19 12H5M11 18l-6-6 6-6"),
        "zoom-in" to listOf(circle(11f, 11f, 7f), "M20 20l-4-4M11 8v6M8 11h6"),
        "zoom-out" to listOf(circle(11f, 11f, 7f), "M20 20l-4-4M8 11h6"),
        "fit-width" to listOf("M3 12h18M7 8l-4 4 4 4M17 8l4 4-4 4"),
        "fit-page" to listOf("M8 3h8a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z", "M10 8h4M10 12h4M10 16h2"),
        "search" to listOf(circle(11f, 11f, 7f), "M20 20l-4-4"),
        "moon" to listOf("M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"),
        "contrast" to listOf(circle(12f, 12f, 9f), "M12 3a9 9 0 0 0 0 18z"),
        "folder-plus" to listOf("M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z", "M12 10v6M9 13h6"),
        "import" to listOf("M12 3v12M7 10l5 5 5-5M5 21h14"),
        "plus" to listOf("M12 5v14M5 12h14"),
        "drag" to listOf("M5 9h14M5 15h14"),
        "sync" to listOf("M20 11a8 8 0 0 0-14.3-4.9L4 8M4 3v5h5", "M4 13a8 8 0 0 0 14.3 4.9L20 16M20 21v-5h-5"),
        "shield" to listOf("M12 3l7 3v6c0 4.5-3 7.8-7 9-4-1.2-7-4.5-7-9V6z", "M9 12l2 2 4-4"),
        "file" to listOf("M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z", "M14 3v5h5"),
        "columns" to listOf("M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z", "M9 4v16M15 4v16"),
        "group-plus" to listOf("M4 6h12M4 12h12M4 18h7M18 15v6M15 18h6"),
        "edit" to listOf("M4 20h4L19 9l-4-4L4 16z", "M14 6l4 4"),
        "close" to listOf("M6 6l12 12M18 6L6 18"),
        "toc" to listOf("M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"),
        "up" to listOf("M6 15l6-6 6 6"),
        "down" to listOf("M6 9l6 6 6-6"),
        "right" to listOf("M9 6l6 6-6 6"),
        "check" to listOf("M5 12.5l4.5 4.5L19 7.5"),
        "more" to listOf("M12 5h.01M12 12h.01M12 19h.01"),
        "sliders" to listOf("M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1", circle(15f, 6f, 2f), circle(9f, 12f, 2f), circle(17f, 18f, 2f)),
        "clock" to listOf(circle(12f, 12f, 9f), "M12 7v5l3 2"),
        "help" to listOf(circle(12f, 12f, 9f), "M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .8-1 1.5v.7M12 17h.01"),
        "home" to listOf("M3 11l9-7 9 7M5 10v10h14V10"),
        "pen" to listOf("M4 20l1-4L16.5 4.5a2.1 2.1 0 0 1 3 3L8 19z", "M14.5 6.5l3 3"),
        "highlighter" to listOf("M9 15l-4 4h6l2-2", "M9 15l7.5-10.5 3.5 3.5L9.5 15.5z", "M4 21h16"),
        "eraser" to listOf("M7 21h13", "M5.5 14.5l8-8a2 2 0 0 1 2.8 0l2.2 2.2a2 2 0 0 1 0 2.8l-7.5 7.5-3 .5-3-3z", "M9 11l4.5 4.5"),
        "hand" to listOf("M8 13V5.5a1.5 1.5 0 0 1 3 0V12", "M11 11.5v-7a1.5 1.5 0 0 1 3 0v7", "M14 11.5V6.5a1.5 1.5 0 0 1 3 0V12",
            "M17 9.5a1.5 1.5 0 0 1 3 0V14a7 7 0 0 1-7 7h-1.5a7 7 0 0 1-5-2.1L3.3 15.6a1.6 1.6 0 0 1 2.4-2.1L8 15"),
        "undo" to listOf("M9 14L4 9l5-5", "M4 9h11a5 5 0 0 1 0 10h-3"),
        "redo" to listOf("M15 14l5-5-5-5", "M20 9H9a5 5 0 0 0 0 10h3"),
        "text" to listOf("M4 7V4h16v3", "M12 4v16", "M9 20h6"),
        "share" to listOf(circle(18f, 5f, 3f), circle(6f, 12f, 3f), circle(18f, 19f, 3f), "M8.6 13.5l6.8 4M15.4 6.5l-6.8 4"),
        "translate" to listOf("M3 5h9M7.5 3v2M5 5c.4 3.8 2.6 6.6 6 8", "M10 5c-.6 3.6-2.8 6.4-6.5 8", "M12.5 21l4.5-10 4.5 10M14 17.5h6"),
        "globe" to listOf(circle(12f, 12f, 9f), "M3 12h18", "M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9s1.3-6.3 3.8-9z"),
        "copy" to listOf("M9 9h10a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H9a1 1 0 0 1-1-1V10a1 1 0 0 1 1-1z", "M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"),
        "trash" to listOf("M4 7h16M10 11v6M14 11v6M5 7l1 12a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2l1-12M9 7V4h6v3"),
        "fullscreen" to listOf("M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M3 16v3a2 2 0 0 0 2 2h3M16 21h3a2 2 0 0 0 2-2v-3"),
    )

    private val cache = HashMap<String, ImageVector>()

    fun get(name: String): ImageVector = cache.getOrPut(name) {
        val b = ImageVector.Builder(name, 24.dp, 24.dp, 24f, 24f)
        for (d in paths.getValue(name)) {
            b.addPath(
                pathData = PathParser().parsePathString(d).toNodes(),
                stroke = SolidColor(Color.White), strokeLineWidth = 1.8f,
                strokeLineCap = StrokeCap.Round, strokeLineJoin = StrokeJoin.Round,
            )
        }
        b.build()
    }
}

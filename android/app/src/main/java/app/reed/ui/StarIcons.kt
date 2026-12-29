package app.reed.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.unit.dp

/** The icons a star can wear in its middle: simple white line drawings on a 24 × 24 grid, the same set as desktop
 *  reed's reed/staricons.py (converted from it). Which star wears which is kept on this tablet only. */
object StarIcons {
    class Icon(val label: String, val rotate: Float, val paths: List<String>)

    val all: Map<String, Icon> = linkedMapOf(
        "heart" to Icon("Heart", 0f, listOf("M12 20s-7.5-4.6-7.5-10.2A4.2 4.2 0 0 1 12 7.2a4.2 4.2 0 0 1 7.5 2.6C19.5 15.4 12 20 12 20z")),
        "pulse" to Icon("Pulse", 0f, listOf("M3 12h4l2.2-5 4 10 2.3-5H21")),
        "brain" to Icon("Brain", 0f, listOf("M12 5.5A3 3 0 0 0 6.3 6 3 3 0 0 0 4 10.6a3 3 0 0 0 .9 4.6A3.2 3.2 0 0 0 9 19a3 3 0 0 0 3-1.5z", "M12 5.5A3 3 0 0 1 17.7 6 3 3 0 0 1 20 10.6a3 3 0 0 1-.9 4.6A3.2 3.2 0 0 1 15 19a3 3 0 0 1-3-1.5z", "M7.5 10.5c1.2 0 2.2.7 2.2 1.8M16.5 10.5c-1.2 0-2.2.7-2.2 1.8")),
        "lungs" to Icon("Lungs", 0f, listOf("M12 3v7.5M12 10.5c-.8 1-1.5 1.5-2.5 1.5M12 10.5c.8 1 1.5 1.5 2.5 1.5", "M9 6.5c-2.6 0-5 3.6-5 9.3 0 2 1 3.2 2.6 3.2S10 18 10 16.5V8c0-.8-.4-1.5-1-1.5z", "M15 6.5c2.6 0 5 3.6 5 9.3 0 2-1 3.2-2.6 3.2S14 18 14 16.5V8c0-.8.4-1.5 1-1.5z")),
        "stomach" to Icon("Stomach", 0f, listOf("M9.5 3v4c0 2-3.5 3-3.5 7.5A6 6 0 0 0 12 20.5h2.5a4 4 0 0 0 0-8c-2.2 0-2.5-1.7-2.5-4V3")),
        "kidney" to Icon("Kidney", 0f, listOf("M15 4c-4.5 0-9 3.5-9 9.2 0 4 2.6 6.8 5.6 6.8 2.4 0 3-1.9 2.4-3.4-.6-1.4-1.3-2.6.3-3.9C16.4 11.2 19 10.4 19 7.6 19 5.4 17.5 4 15 4z")),
        "bone" to Icon("Bone", -45f, listOf("M7.5 10.3h9M7.5 13.7h9", "M7.5 10.3a2.2 2.2 0 1 0-2.4-2.1 2.2 2.2 0 0 0-1 4 2.2 2.2 0 0 0 1 3.8 2.2 2.2 0 1 0 2.4 1.7", "M16.5 10.3a2.2 2.2 0 1 1 2.4-2.1 2.2 2.2 0 0 1 1 4 2.2 2.2 0 0 1-1 3.8 2.2 2.2 0 1 1-2.4 1.7")),
        "tooth" to Icon("Tooth", 0f, listOf("M7.5 3.5c-2.2 0-3.5 1.8-3.5 4 0 3 1.5 4.2 2 7s1 6.5 2.5 6.5 1.5-5.5 3.5-5.5 2 5.5 3.5 5.5 2-3.7 2.5-6.5 2-4 2-7c0-2.2-1.3-4-3.5-4-2 0-2.8 1-4.5 1s-2.5-1-4.5-1z")),
        "eye" to Icon("Eye", 0f, listOf("M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z", "M9 12a3 3 0 1 0 6 0a3 3 0 1 0 -6 0")),
        "baby" to Icon("Baby", 0f, listOf("M4.5 12.5a7.5 7.5 0 1 0 15 0a7.5 7.5 0 1 0 -15 0", "M12 5c-1.2 1.4-.6 3 1 2.6", "M9.3 11.5h.01M14.7 11.5h.01", "M9.7 14.8a2.8 2.8 0 0 0 4.6 0")),
        "mother" to Icon("Mother", 0f, listOf("M8.5 4.5a2 2 0 1 0 4 0a2 2 0 1 0 -4 0", "M10.5 8c-2 0-3 2-3 4.2V21", "M10.5 8c1 0 1.6.9 1.6 2 2.6 0 4.4 1.6 4.4 3.6s-1.6 3.4-4.2 3.4L12 21")),
        "rattle" to Icon("Rattle", 0f, listOf("M4 9a5 5 0 1 0 10 0a5 5 0 1 0 -10 0", "M7 7.5h.01M11 8.5h.01M8.5 11h.01", "M12.6 12.6L19 19M17.4 20.6l3.2-3.2")),
        "scalpel" to Icon("Scalpel", 0f, listOf("M3.5 20.5l6.5-6.5", "M10 14l8.6-8.6a1.9 1.9 0 0 1 2.7 2.7C19 12.6 14.7 15 10 14z")),
        "bandage" to Icon("Bandage", -45f, listOf("M6.5 8h11a4 4 0 0 1 4 4v0a4 4 0 0 1 -4 4h-11a4 4 0 0 1 -4 -4v-0a4 4 0 0 1 4 -4z", "M9.5 8v8M14.5 8v8M11.5 11h.01M12.5 13h.01")),
        "stethoscope" to Icon("Stethoscope", 0f, listOf("M5 3h2M13 3h2M6 3v5a4 4 0 0 0 8 0V3", "M10 12v3a4 4 0 0 0 8 0v-2", "M16 11a2 2 0 1 0 4 0a2 2 0 1 0 -4 0")),
        "thermometer" to Icon("Thermometer", 0f, listOf("M14 14.5V5a2 2 0 0 0-4 0v9.5a4 4 0 1 0 4 0z", "M12 17.5v-6")),
        "syringe" to Icon("Syringe", -45f, listOf("M7.5 9.5h8a1 1 0 0 1 1 1v3a1 1 0 0 1 -1 1h-8a1 1 0 0 1 -1 -1v-3a1 1 0 0 1 1 -1z", "M3 12h3.5M3 10v4M16.5 12H21M9.5 9.5V11M12.5 9.5V11")),
        "pill" to Icon("Pill", -45f, listOf("M7 8.5h10a3.5 3.5 0 0 1 3.5 3.5v0a3.5 3.5 0 0 1 -3.5 3.5h-10a3.5 3.5 0 0 1 -3.5 -3.5v-0a3.5 3.5 0 0 1 3.5 -3.5z", "M12 8.5v7")),
        "drop" to Icon("Drop", 0f, listOf("M12 3s-6 7-6 11.2a6 6 0 0 0 12 0C18 10 12 3 12 3z")),
        "virus" to Icon("Germ", 0f, listOf("M7 12a5 5 0 1 0 10 0a5 5 0 1 0 -10 0", "M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.9 2.9M15.5 15.5l2.9 2.9M5.6 18.4l2.9-2.9M15.5 8.5l2.9-2.9", "M10.5 11h.01M13.5 13h.01")),
        "dna" to Icon("DNA", 0f, listOf("M8 3c0 4.5 8 4.5 8 9s-8 4.5-8 9M16 3c0 4.5-8 4.5-8 9s8 4.5 8 9", "M9.4 6.2h5.2M9.4 17.8h5.2")),
        "microscope" to Icon("Microscope", 0f, listOf("M5 21h14M9 18h6", "M8.5 3.5l4 2-3.2 6.4-4-2z", "M14.5 9.5a5 5 0 0 1-2.5 8.5")),
        "flask" to Icon("Flask", 0f, listOf("M9 3h6M10 3v6l-5.2 9.2A2 2 0 0 0 6.6 21h10.8a2 2 0 0 0 1.8-2.8L14 9V3", "M7.3 15h9.4")),
        "molecule" to Icon("Molecule", 0f, listOf("M9.5 6a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0 -5 0", "M3.5 17a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0 -5 0", "M15.5 17a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0 -5 0", "M10.8 8.2l-3.6 6.6M13.2 8.2l3.6 6.6M8.5 17h7")),
        "cross" to Icon("Medical cross", 0f, listOf("M9.5 3.5h5v6h6v5h-6v6h-5v-6h-6v-5h6z")),
        "skull" to Icon("Skull", 0f, listOf("M12 3a8 8 0 0 0-8 8c0 2.5 1 4 2.5 5v3a1 1 0 0 0 1 1h9a1 1 0 0 0 1-1v-3c1.5-1 2.5-2.5 2.5-5a8 8 0 0 0-8-8z", "M7.2 11.5a1.8 1.8 0 1 0 3.6 0a1.8 1.8 0 1 0 -3.6 0", "M13.2 11.5a1.8 1.8 0 1 0 3.6 0a1.8 1.8 0 1 0 -3.6 0", "M10 20v-2M14 20v-2M12 14.5l-.8 1.5h1.6z")),
        "people" to Icon("People", 0f, listOf("M5.5 8a3.5 3.5 0 1 0 7 0a3.5 3.5 0 1 0 -7 0", "M3 20a6 6 0 0 1 12 0", "M14.5 9a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0 -5 0", "M16 14.5a4.5 4.5 0 0 1 5 4.5")),
        "globe" to Icon("Globe", 0f, listOf("M3 12a9 9 0 1 0 18 0a9 9 0 1 0 -18 0", "M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18")),
        "scales" to Icon("Scales", 0f, listOf("M12 4v16M7.5 20h9M5 7.5h14M12 4v3.5", "M5 7.5l-2.8 6a2.8 2.8 0 0 0 5.6 0z", "M19 7.5l-2.8 6a2.8 2.8 0 0 0 5.6 0z")),
        "chart" to Icon("Chart", 0f, listOf("M4 20h16M7 16.5v-5M12 16.5V6M17 16.5v-8")),
        "book" to Icon("Book", 0f, listOf("M4.5 5a2 2 0 0 1 2-2h13v15h-13a2 2 0 0 0-2 2z", "M4.5 19a2 2 0 0 0 2 2h13v-3")),
        "clipboard" to Icon("Clipboard", 0f, listOf("M7 4.5h10a2 2 0 0 1 2 2v12.5a2 2 0 0 1 -2 2h-10a2 2 0 0 1 -2 -2v-12.5a2 2 0 0 1 2 -2z", "M9 4.5V3h6v1.5M9 10h6M9 14h6M9 18h3")),
        "cap" to Icon("Graduation cap", 0f, listOf("M2 9l10-5 10 5-10 5z", "M6 11v5c3 2 9 2 12 0v-5M22 9v6")),
        "leaf" to Icon("Leaf", 0f, listOf("M5 19c0-9 6-14 15-14 0 9-5 15-14 15", "M5 19l8-8")),
        "star" to Icon("Star", 0f, listOf("M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 16.9l-5.2 2.8 1-5.9-4.3-4.1 5.9-.8z")),
    )

    private val cache = HashMap<String, ImageVector>()

    fun get(name: String): ImageVector? = all[name]?.let { icon ->
        cache.getOrPut(name) {
            val b = ImageVector.Builder(name, 24.dp, 24.dp, 24f, 24f)
            b.addGroup(rotate = icon.rotate, pivotX = 12f, pivotY = 12f)
            for (d in icon.paths) b.addPath(PathParser().parsePathString(d).toNodes(), stroke = SolidColor(Color.White),
                strokeLineWidth = 1.7f, strokeLineCap = StrokeCap.Round, strokeLineJoin = StrokeJoin.Round)
            b.clearGroup()
            b.build()
        }
    }
}

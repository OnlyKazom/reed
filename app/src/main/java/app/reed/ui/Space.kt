package app.reed.ui

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Canvas
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.CanvasDrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin

/*
 * The library's look, as desktop reed's reed/space.py and frames.paint_box: a dark blue-black night sky full of
 * still stars (near ones bigger, with a soft glow), and "night boxes" on it — dark glass with a thin white edge —
 * for the boxes, menus, dialogs and panels. Text on them is plain white (no outline: LocalOutlined).
 */
object Space {
    val sky = Color(0xFF1F242A)               // the window: the dark blue-black of the night sky
    val night = Color(0xFF0F1217)             // night boxes and dialogs
    val box = Color(15, 18, 23, 242)
    val edge = Color(255, 255, 255, 150)
    val hover = Color(255, 255, 255, 20)      // what's pressed, on the dark boxes

    private class Star(val x: Float, val y: Float, val r: Float, val color: Color, val glow: Boolean)

    private const val TILE_W = 2800f          // the sky repeats every this many dp (bigger than any screen)
    private const val TILE_H = 1700f
    // depth layers: (stars per million dp², smallest and biggest radius, brightness range)
    private val LAYERS = listOf(
        Triple(150, 0.45f to 0.8f, 0.25f to 0.6f),     // far: many, tiny, faint
        Triple(45, 0.7f to 1.15f, 0.45f to 0.85f),     // middle
        Triple(10, 1.0f to 1.6f, 0.7f to 1.0f),        // near: few, bigger, bright, with a soft glow
    )
    private val TINTS = listOf(Color(255, 255, 255), Color(205, 220, 255), Color(255, 236, 214))     // white, cool blue, warm

    /** The same sky every time reed starts. */
    private val stars: List<Star> by lazy {
        val rnd = java.util.Random(7)
        fun between(a: Float, b: Float) = a + rnd.nextFloat() * (b - a)
        buildList {
            for ((density, radius, bright) in LAYERS) repeat((density * TILE_W * TILE_H / 1e6f).roundToInt()) {
                val roll = rnd.nextInt(11)
                val tint = TINTS[if (roll < 8) 0 else if (roll < 10) 1 else 2]
                add(Star(between(0f, TILE_W), between(0f, TILE_H), between(radius.first, radius.second),
                    tint.copy(alpha = between(bright.first, bright.second)), glow = radius.first >= 1f))
            }
        }
    }

    /** The sky drawn once for a window of [size] px at [density], kept as a picture. */
    private fun picture(size: Size, density: Float): ImageBitmap {
        val w = size.width.roundToInt().coerceAtLeast(1); val h = size.height.roundToInt().coerceAtLeast(1)
        val image = ImageBitmap(w, h)
        CanvasDrawScope().draw(androidx.compose.ui.unit.Density(density), LayoutDirection.Ltr, Canvas(image), Size(w.toFloat(), h.toFloat())) {
            drawRect(sky)
            val tw = TILE_W * density; val th = TILE_H * density
            for (s in stars) {
                var y = s.y * density
                while (y < h + 10) {
                    var x = s.x * density
                    while (x < w + 10) {
                        val c = Offset(x, y); val r = s.r * density
                        if (s.glow) drawCircle(Brush.radialGradient(listOf(s.color.copy(alpha = s.color.alpha * 0.22f), Color.Transparent), c, r * 4), r * 4, c)
                        drawCircle(s.color, r, c)
                        x += tw
                    }
                    y += th
                }
            }
        }
        return image
    }

    /** The night sky behind everything in the library. */
    fun Modifier.sky(): Modifier = this.drawWithCache {
        val image = picture(size, density)
        onDrawBehind { drawImage(image) }
    }
}

/** A four-pointed star of light (long thin rays across, short ones on the diagonals), centred on 0, 0. */
fun sparkle(r: Float): Path = Path().apply {
    for (k in 0 until 8) {
        val a = k * Math.PI / 4
        val reach = r * (if (k % 2 == 0) 2.6f else 1.25f)
        val p = Offset((cos(a) * reach).toFloat(), (sin(a) * reach).toFloat())
        if (k == 0) moveTo(p.x, p.y) else lineTo(p.x, p.y)
        val b = a + Math.PI / 8
        lineTo((cos(b) * r * 0.28f).toFloat(), (sin(b) * r * 0.28f).toFloat())
    }
    close()
}

/** A box on the night sky: dark glass with a thin smooth white edge (boxes, menus, dialogs, panels). */
fun Modifier.nightBox(radius: Dp = 12.dp): Modifier = this.clip(RoundedCornerShape(radius)).drawBehind {
    val inset = 1.dp.toPx()
    val r = CornerRadius((radius.toPx() - inset).coerceAtLeast(0f))
    val s = Size(size.width - 2 * inset, size.height - 2 * inset)
    drawRoundRect(Space.box, Offset(inset, inset), s, r)
    drawRoundRect(Space.edge, Offset(inset, inset), s, r, style = Stroke(1.2.dp.toPx()))
}

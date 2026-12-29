package app.reed.ui

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.PathMeasure
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.positionOnScreen
import androidx.compose.ui.composed
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageShader
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.ShaderBrush
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.TileMode
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlin.math.PI
import kotlin.math.sin

/*
 * The sketchbook look's two hand-made touches, as in desktop reed (frames.py, theme.tone):
 * outlines drawn by hand — a rounded rectangle whose edge wobbles a little, smoothly, with a second fainter
 * pencil line that doesn't quite follow it — and screentone, the grey dots of printed manga.
 */

private const val WOBBLE_DP = 1.3f       // how far an outline strays from the straight line: clearly sketched, not messy
private const val STEP_DP = 9f           // one wobble point every this many dp along the edge

/** A closed, smoothly wobbling outline of a [size] rounded rectangle at [origin]; the same size and seed give the same line. */
private fun sketchPath(origin: Offset, size: Size, radius: Float, seed: Int, amount: Float, step: Float): Path {
    val base = android.graphics.Path().apply {
        addRoundRect(origin.x, origin.y, origin.x + size.width, origin.y + size.height, radius, radius, android.graphics.Path.Direction.CW)
    }
    val measure = PathMeasure(base, true)
    val rnd = java.util.Random(seed.toLong())
    val waves = listOf(Triple(intArrayOf(2, 3, 4)[rnd.nextInt(3)], rnd.nextDouble() * 2 * PI, 0.6),
                       Triple(intArrayOf(7, 9, 11)[rnd.nextInt(3)], rnd.nextDouble() * 2 * PI, 0.4))
    val n = maxOf(24, (measure.length / step).toInt())
    val pos = FloatArray(2); val tan = FloatArray(2)
    val pts = Array(n) { k ->
        measure.getPosTan(measure.length * k / n, pos, tan)
        val u = 2 * PI * k / n
        val d = amount * waves.sumOf { (f, ph, wt) -> sin(f * u + ph) * wt }.toFloat()
        Offset(pos[0] - tan[1] * d, pos[1] + tan[0] * d)          // along the normal
    }
    return Path().apply {
        val start = (pts[0] + pts[n - 1]) / 2f
        moveTo(start.x, start.y)
        for (k in 0 until n) {                                    // through the midpoints, curving at each point
            val a = pts[k]; val b = pts[(k + 1) % n]
            quadraticTo(a.x, a.y, (a.x + b.x) / 2, (a.y + b.y) / 2)
        }
        close()
    }
}

/**
 * A reader panel, like desktop reed's reader bars: dark glass (a dark wash, nothing blurred) with a faint shadow line
 * and a bright rim, brightest top left. Outside the reader it's just a sheet of paper.
 */
fun Modifier.readerPanel(radius: Dp): Modifier = this.composed {
    if (!LocalReaderGlass.current) return@composed this.sketchDraw(Reed.panel, radius, 0)
    this.clip(RoundedCornerShape(radius)).drawWithCache {
        val inset = 1.5.dp.toPx()
        val r = CornerRadius(radius.toPx())
        val inner = Path().apply { addRoundRect(RoundRect(Rect(inset, inset, size.width - inset, size.height - inset), r)) }
        val shadow = Path().apply { addRoundRect(RoundRect(Rect(inset - 0.8f, inset - 0.8f, size.width - inset + 0.8f, size.height - inset + 0.8f), r)) }
        val rim = Brush.linearGradient(listOf(Color.White.copy(alpha = 0.85f), Color.White.copy(alpha = 0.22f), Color.White.copy(alpha = 0.5f)),
            Offset.Zero, Offset(size.width, size.height))
        onDrawWithContent {
            drawPath(inner, Space.box)
            drawContent()
            drawPath(shadow, Color.Black.copy(alpha = 0.18f), style = Stroke(1.dp.toPx()))
            drawPath(inner, rim, style = Stroke(1.3.dp.toPx()))
        }
    }
}

/** Set inside the reader: its panels are dark glass over the page (menus and dialogs set it back to false). */
val LocalReaderGlass = compositionLocalOf { false }

private fun Modifier.sketchDraw(fill: Color, radius: Dp, seed: Int, behind: (DrawScope.(Path) -> Unit)? = null): Modifier = this.clip(RoundedCornerShape(radius)).drawWithCache {
    val inset = 2.dp.toPx()
    val r = radius.toPx()
    val s = Size(size.width - 2 * inset, size.height - 2 * inset)
    val key = seed * 31 + (size.width / 7).toInt() * 7919 + (size.height / 7).toInt()
    val outline = if (s.minDimension > 4) sketchPath(Offset(inset, inset), s, r, key, WOBBLE_DP.dp.toPx(), STEP_DP.dp.toPx()) else null
    val pencil = if (s.minDimension > 4) sketchPath(Offset(inset + 0.5f, inset + 0.6f), s, r, key + 1, WOBBLE_DP.dp.toPx() * 1.4f, STEP_DP.dp.toPx()) else null
    val main = Stroke(1.35.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round)
    val faint = Stroke(0.8.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round)
    onDrawWithContent {
        if (outline == null || pencil == null) { drawContent(); return@onDrawWithContent }
        behind?.invoke(this, outline)
        drawPath(outline, fill)
        drawContent()
        drawPath(pencil, Reed.ink(0.28f), style = faint)
        drawPath(outline, Reed.ink(0.88f), style = main)
    }
}

/** Screentone: a brush of small grey dots, like the printed tones in a manga ([alpha] fades the dots). */
fun tone(density: Float, alpha: Float = 1f): ShaderBrush {
    val cell = maxOf(4, (3 * density).toInt())               // one dot every 3 dp, staggered
    val bmp = Bitmap.createBitmap(cell * 2, cell * 2, Bitmap.Config.ARGB_8888)
    val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Reed.ink.copy(alpha = alpha).toArgbInt() }
    val c = Canvas(bmp)
    val r = cell * 0.32f
    c.drawCircle(cell * 0.5f, cell * 0.5f, r, paint)
    c.drawCircle(cell * 1.5f, cell * 1.5f, r, paint)
    return ShaderBrush(ImageShader(bmp.asImageBitmap(), TileMode.Repeated, TileMode.Repeated))
}

private fun Color.toArgbInt(): Int = android.graphics.Color.argb((alpha * 255).toInt(), (red * 255).toInt(), (green * 255).toInt(), (blue * 255).toInt())

package app.reed.ui

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.PathMeasure
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import app.reed.data.AppData
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.toSize
import androidx.compose.ui.layout.positionOnScreen
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.ui.composed
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.layout.positionInRoot
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import kotlin.math.roundToInt
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.draw.drawWithContent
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
 * A sheet of paper ([fill], usually [Reed.panel] or [Reed.card]) with an ink outline drawn by hand. Replaces
 * `.clip(shape).background(fill).border(…)` for panels, columns and menus; content is clipped to the rounded shape.
 */
fun Modifier.sketch(fill: Color, radius: Dp = 16.dp, seed: Int = 0, glass: Boolean = false): Modifier =
    if (glass) this.composed {
        // over a background picture: clear glass (the picture blurred behind, no tint, a sheen and a bright rim)
        val frost = Glass.image
        if (frost == null) this.sketchDraw(fill, radius, seed)
        else {
            var at by remember { mutableStateOf(Offset.Zero) }
            this.onGloballyPositioned { at = it.positionOnScreen() - Glass.origin }.glassDraw(radius) {   // (menus are windows of their own)
                drawImage(frost, dstOffset = IntOffset(-at.x.roundToInt(), -at.y.roundToInt()), dstSize = Glass.window,
                    filterQuality = FilterQuality.High)                             // always fully blurred
            }
        }
    } else this.sketchDraw(fill, radius, seed)

/** Clear glass: [behind] (something blurred) inside a rounded shape, a faint shadow line and a bright rim; no tint. */
private fun Modifier.glassDraw(radius: Dp, behind: DrawScope.() -> Unit): Modifier = this.clip(RoundedCornerShape(radius)).drawWithCache {
    val inset = 1.5.dp.toPx()
    val r = CornerRadius(radius.toPx())
    val inner = Path().apply { addRoundRect(RoundRect(Rect(inset, inset, size.width - inset, size.height - inset), r)) }
    val shadow = Path().apply { addRoundRect(RoundRect(Rect(inset - 0.8f, inset - 0.8f, size.width - inset + 0.8f, size.height - inset + 0.8f), r)) }
    val rim = Brush.linearGradient(listOf(Color.White.copy(alpha = 0.85f), Color.White.copy(alpha = 0.22f), Color.White.copy(alpha = 0.5f)),
        Offset.Zero, Offset(size.width, size.height))
    onDrawWithContent {
        clipPath(inner) { behind() }
        drawContent()
        drawPath(shadow, Color.Black.copy(alpha = 0.18f), style = Stroke(1.dp.toPx()))
        drawPath(inner, rim, style = Stroke(1.3.dp.toPx()))
    }
}

/**
 * A reader panel: Liquid Glass. The page behind it shows through, lightly blurred (still recognisable), with a bright
 * rim and no paper. Outside the reader it's just a sheet of paper.
 */
fun Modifier.readerPanel(radius: Dp): Modifier = this.composed {
    val glass = LocalReaderGlass.current ?: return@composed this.sketchDraw(Reed.panel, radius, 0)
    var at by remember { mutableStateOf(Offset.Zero) }
    val cache = remember { arrayOfNulls<Any>(2) }                 // (key, blurred image) of the last one worked out
    this.onGloballyPositioned { at = it.positionInRoot() }.glassDraw(radius) {
        val key = Triple(glass.tick, at, size)
        if (cache[0] != key) { cache[0] = key; cache[1] = glass.blurredBehind(at.x, at.y, size.width, size.height) }
        val image = cache[1] as ImageBitmap? ?: return@glassDraw
        drawImage(image, dstSize = IntSize(size.width.roundToInt(), size.height.roundToInt()), filterQuality = FilterQuality.High)
    }
}

/** The reader's pages, for the glass of its bars: [tick] changes whenever they do (scrolling, zooming, a page arriving). */
class ReaderGlass(private val view: app.reed.reader.PageView, private val density: Float) {
    var tick by mutableIntStateOf(0)

    /** The page behind a bar, blurred lightly: worked out at half size, a blur of [BLUR_DP]. */
    fun blurredBehind(x: Float, y: Float, w: Float, h: Float): ImageBitmap? {
        if (w < 4 || h < 4) return null
        val small = view.snapshot(x, y, w, h, SCALE)
        Glass.blurInPlace(small, maxOf(1, (BLUR_DP * density * SCALE / 1.7f).roundToInt()))
        return small.asImageBitmap()
    }

    /** Is the page dark behind [r] (root coordinates)? Then text and icons there are drawn white. */
    fun darkBehind(r: Rect): Boolean {
        if (r.width < 2 || r.height < 2) return false
        val b = view.snapshot(r.left, r.top, r.width, r.height, 0.1f)
        val px = IntArray(b.width * b.height).also { b.getPixels(it, 0, b.width, 0, 0, b.width, b.height) }
        val luma = px.sumOf { c -> (0.2126 * ((c shr 16) and 255) + 0.7152 * ((c shr 8) and 255) + 0.0722 * (c and 255)) / 255 } / px.size
        return luma < 0.45
    }

    private companion object { const val SCALE = 0.5f; const val BLUR_DP = 6f }
}

/** Measures where [content] sits on a reader bar; inside it, [onInk] / [onInkDim] are white over a dark part of the page. */
@Composable
fun ReaderInk(modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    val glass = LocalReaderGlass.current
    if (glass == null) { Box(modifier) { content() }; return }
    var bounds by remember { mutableStateOf(Rect.Zero) }
    val dark = remember(glass.tick, bounds) { glass.darkBehind(bounds) }
    val known = bounds != Rect.Zero                  // not drawn until measured, so it never shows the wrong ink for a frame
    Box(modifier.onGloballyPositioned { bounds = it.boundsInRoot() }.drawWithContent { if (known) drawContent() }) {
        CompositionLocalProvider(LocalOnDark provides dark) { content() }
    }
}

/** Set inside the reader: its panels are glass over the page (menus and dialogs set it back to none). */
val LocalReaderGlass = compositionLocalOf<ReaderGlass?> { null }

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


/** Inside [OnPicture]: is the background picture dark here? Then text and icons are drawn white. */
val LocalOnDark = compositionLocalOf { false }

/** Ink for text and icons drawn straight on the background: white where the picture behind is dark. */
@Composable fun onInk() = if (LocalOnDark.current) Reed.onDark else Reed.text
@Composable fun onInkDim() = if (LocalOnDark.current) Reed.onDarkDim else Reed.dim
/** Ink for lines and marks (white inside dark glass), at alpha. */
@Composable fun onLine(alpha: Float = 1f) = (if (LocalOnDark.current) Color.White else Reed.ink).copy(alpha = alpha)

/** A glass panel's content: is the picture dark behind the panel? Then what's inside is drawn white. */
@Composable
fun GlassContent(dark: Boolean, content: @Composable () -> Unit) = CompositionLocalProvider(LocalOnDark provides dark, content = content)

/** Whether the background picture is dark behind an element: give it the returned modifier. */
@Composable
fun rememberOnDark(data: AppData): Pair<Modifier, Boolean> {
    var bounds by remember { mutableStateOf(Rect.Zero) }
    val dark = data.darkBehind(bounds)
    // not drawn until it knows where it is: otherwise it shows ink for a frame and then turns white (a flicker on start
    // and on coming back from a book)
    val known = data.background == null || (bounds != Rect.Zero && data.windowSize.first > 0)
    return Modifier.onGloballyPositioned { bounds = Rect(it.positionOnScreen() - Glass.origin, it.size.toSize()) }
        .drawWithContent { if (known) drawContent() } to dark
}

/** Measures where [content] sits; inside it, [onInk] / [onInkDim] (and [IconBtn]'s tint) follow the picture behind. */
@Composable
fun OnPicture(data: AppData, modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    val (measure, dark) = rememberOnDark(data)
    Box(modifier.then(measure)) { CompositionLocalProvider(LocalOnDark provides dark) { content() } }
}

/** The background picture behind glassy panels, with a smooth blur (frosted glass), worked out once per picture and window. */
object Glass {
    var image by mutableStateOf<ImageBitmap?>(null)
    var window = IntSize.Zero
    /** Where the window's root is on screen: glass in a menu (a window of its own) finds its place from it. */
    var origin = Offset.Zero
    /** The window shows its final look (the blurred picture is in place, or there's no picture): the first frame may be drawn. */
    var ready = false
    /** How blurred (dp): Panel transparency 0 % → 40, 70 % → 6 (as desktop reed). */
    fun radiusDp(panelOpacity: Float): Float = 40f - ((1f - panelOpacity).coerceIn(0f, 0.7f) / 0.7f) * 34f

    fun show(frost: ImageBitmap?, w: Int, h: Int) {
        window = IntSize(w, h)
        image = frost
    }

    private var memo: Pair<List<Any>, ImageBitmap?>? = null

    /** The blurred picture for a [w]×[h] window; the last one is kept, so asking again (or ahead, at start) is free. */
    @Synchronized
    fun frosted(picture: Bitmap?, w: Int, h: Int, density: Float, radiusDp: Float): ImageBitmap? {
        val key = listOf(picture ?: 0, w, h, density, radiusDp)
        memo?.let { if (it.first == key) return it.second }
        return frostedNow(picture, w, h, density, radiusDp).also { memo = key to it }
    }

    private fun frostedNow(picture: Bitmap?, w: Int, h: Int, density: Float, radiusDp: Float): ImageBitmap? =
        if (picture == null || w <= 0 || h <= 0) null else {
            // the picture as it covers the window; a strong blur is worked out on a smaller copy (after it there's no
            // detail left that stretching could lose), a light one at full size, so it never looks blocky
            val scale = maxOf(w.toFloat() / picture.width, h.toFloat() / picture.height)
            val sw = (w / scale).toInt().coerceIn(1, picture.width); val sh = (h / scale).toInt().coerceIn(1, picture.height)
            val part = Bitmap.createBitmap(picture, (picture.width - sw) / 2, (picture.height - sh) / 2, sw, sh)
            val radius = radiusDp * density
            val down = (radius / 10f).coerceIn(1f, 4f)
            val qw = maxOf(8, (w / down).toInt()); val qh = maxOf(8, (h / down).toInt())
            val small = Bitmap.createScaledBitmap(part, qw, qh, true).copy(Bitmap.Config.ARGB_8888, true)
            blur(small, maxOf(1, (radius / down / 1.7f).toInt()))
            small.asImageBitmap()
        }

    fun blurInPlace(b: Bitmap, r: Int) = blur(b, r)

    /** Three box blurs, across and down, in place: as smooth as a Gaussian blur, and quick. */
    private fun blur(b: Bitmap, r: Int) {
        val w = b.width; val h = b.height
        val px = IntArray(w * h).also { b.getPixels(it, 0, w, 0, 0, w, h) }
        val tmp = IntArray(px.size)
        repeat(3) { box(px, tmp, w, h, r, true); box(tmp, px, w, h, r, false) }
        b.setPixels(px, 0, w, 0, 0, w, h)
    }

    /** One box blur pass (a running sum over 2r + 1 pixels, edges repeated), across or down. */
    private fun box(src: IntArray, dst: IntArray, w: Int, h: Int, r: Int, across: Boolean) {
        val lines = if (across) h else w; val len = if (across) w else h
        val n = 2 * r + 1
        for (line in 0 until lines) {
            fun at(i: Int): Int { val k = i.coerceIn(0, len - 1); return if (across) line * w + k else k * w + line }
            var a = 0; var rr = 0; var g = 0; var bb = 0
            for (i in -r..r) { val c = src[at(i)]; a += c ushr 24; rr += (c shr 16) and 255; g += (c shr 8) and 255; bb += c and 255 }
            for (i in 0 until len) {
                dst[at(i)] = ((a / n) shl 24) or ((rr / n) shl 16) or ((g / n) shl 8) or (bb / n)
                val out = src[at(i - r)]; val inn = src[at(i + r + 1)]
                a += (inn ushr 24) - (out ushr 24); rr += ((inn shr 16) and 255) - ((out shr 16) and 255)
                g += ((inn shr 8) and 255) - ((out shr 8) and 255); bb += (inn and 255) - (out and 255)
            }
        }
    }
}

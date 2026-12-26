package app.reed.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutLinearInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.runtime.Composable
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathMeasure
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.LayoutCoordinates
import androidx.compose.ui.layout.onPlaced
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.pow
import kotlin.math.sin

/*
 * Recently opened coming out of its arrow, in light, like a star's boxes: the arrow flares up into a star and throws
 * sparks, a line of light spreads from it and unfolds into the panel, two lights run round the panel's edge and meet,
 * and the files fly out of the arrow, turning, one after another. Put away, it all goes back into the arrow.
 * Everything here is read only while placing or drawing, so nothing is rebuilt while it moves.
 */

/** [up]: the panel is above its arrow (phone); otherwise to the left of it (tablet). [arrow]: the arrow's middle, in the panel's px. */
class RecentMotion(open: Boolean, private val up: Boolean, private val arrow: Density.(Size) -> Offset) {
    private val grow = Animatable(if (open) 1f else 0f)              // the panel: 0 in the arrow … 1 out (springs a little past it)
    private val clock = Animatable(if (open) 1f else 0f)             // the time the files have had, of FILES_MS; runs back when closing
    private val light = Animatable(1f)                               // the light's time, of LIGHT_MS (1: none)
    private var opening = true                                       // which light: the big one, or the small flash when it's all back in
    private var panel: LayoutCoordinates? = null

    val visible by derivedStateOf { grow.value > 0f }
    /** Which way the arrow points: -1 away … 1 out. */
    val turned get() = (grow.value * 2 - 1).coerceIn(-1f, 1f)

    suspend fun run(open: Boolean, animate: Boolean) = coroutineScope {
        val to = if (open) 1f else 0f
        when {
            !animate -> { grow.snapTo(to); clock.snapTo(to); light.snapTo(1f) }
            grow.value == to && clock.value == to -> light.snapTo(1f)
            open -> {
                if (grow.value == 0f) { grow.snapTo(0.001f); repeat(3) { withFrameNanos { } } }      // built out of sight first (~60 ms on a phone)
                opening = true
                light.snapTo(0f)
                launch { light.animateTo(1f, tween(LIGHT_MS, easing = LinearEasing)) }
                launch { clock.animateTo(1f, tween(((1 - clock.value) * FILES_MS).toInt(), easing = LinearEasing)) }
                grow.animateTo(1f, spring(dampingRatio = 0.74f, stiffness = 150f))
            }
            else -> {
                launch { light.animateTo(1f, tween(120)) }
                launch { clock.animateTo(0f, tween(300, easing = LinearEasing)) }
                delay(110)
                grow.animateTo(0f, tween(260, easing = FastOutLinearInEasing))
                opening = false
                light.snapTo(0f)
                light.animateTo(1f, tween(380, easing = LinearEasing))
            }
        }
    }

    // ------------------------------------------------------------------ the panel

    /** Goes before the panel's own look: it unfolds from the arrow, its edge alight. */
    fun Modifier.unfolding(): Modifier = this
        .graphicsLayer {
            val a = arrow(size)
            transformOrigin = TransformOrigin(a.x / size.width, a.y / size.height)
            scaleX = 0.88f + 0.12f * grow.value; scaleY = scaleX
        }
        .onPlaced { panel = it }
        .drawWithContent {
            val g = grow.value.coerceIn(0f, 1f)
            val l = if (opening) light.value else 1f
            if (g >= 1f && l >= 1f) { drawContent(); return@drawWithContent }
            val a = arrow(size)
            val r = unfolded(g, a)
            val round = CornerRadius(minOf(14.dp.toPx(), r.width / 2, r.height / 2))
            val shape = Path().apply { addRoundRect(RoundRect(r, round)) }
            clipPath(shape) {
                this@drawWithContent.drawContent()
                val bloom = (1 - part(l, 0.1f to 0.65f)) * (if (l < 1f) 0.5f else 0f)               // light from the arrow falls on the panel
                if (bloom > 0f) maxOf(size.width, size.height).let { d ->
                    drawRect(Brush.radialGradient(0f to GLOW.copy(alpha = bloom), 0.45f to GLOW.copy(alpha = bloom * 0.25f), 1f to Color.Transparent, center = a, radius = d)) }
            }
            val lit = if (l < 1f) 1 - part(l, 0.25f to 0.75f) else 1 - g                              // its edge: bright while it unfolds
            if (lit > 0f) for ((w, alpha) in HALO) drawPath(shape, GLOW.copy(alpha = alpha * lit), style = Stroke(w.dp.toPx()))
            val run = part(l, 0.2f to 0.85f)
            if (run > 0f && run < 1f) runners(shape, a, run)
        }

    /** What there is of the panel at [g]: a line of light beside the arrow that spreads, then opens. */
    private fun DrawScope.unfolded(g: Float, a: Offset): Rect {
        val spread = 1 - (1 - (g / 0.6f).coerceAtMost(1f)).pow(3)
        val thin = 3.dp.toPx(); val short = 10.dp.toPx()
        val open = part(g, 0.12f to 1f)
        return if (up) Rect(mix(a.x - short, 0f, spread), mix(size.height - thin, 0f, open), mix(a.x + short, size.width, spread), size.height)
        else Rect(mix(size.width - thin, 0f, open), mix(a.y - short, 0f, spread), size.width, mix(a.y + short, size.height, spread))
    }

    /** Two lights running round the edge from the arrow, one each way, until they meet on the far side. */
    private fun DrawScope.runners(shape: Path, a: Offset, t: Float) {
        val m = PathMeasure().apply { setPath(shape, true) }
        val all = m.length
        if (all <= 0f) return
        val from = (0 until 80).minByOrNull { (m.getPosition(all * it / 80) - a).getDistance() }!! * all / 80
        val head = (1 - (1 - t).pow(2)) * all / 2
        val fade = 1 - part(t, 0.8f to 1f)
        for (way in listOf(1, -1)) {
            for ((tail, w, alpha) in TAILS) {
                val p = Path()
                val x = from + way * head; val y = from + way * (head - all * tail).coerceAtLeast(0f)
                var lo = minOf(x, y); var hi = maxOf(x, y)
                if (lo < 0f) { lo += all; hi += all }
                m.getSegment(lo, minOf(hi, all), p, true)
                if (hi > all) m.getSegment(0f, hi - all, p, true)
                drawPath(p, GLOW.copy(alpha = alpha * fade), style = Stroke(w.dp.toPx(), cap = StrokeCap.Round))
            }
            spark(m.getPosition(((from + way * head) % all + all) % all), 4.dp.toPx(), fade, 0f)
        }
    }

    // ------------------------------------------------------------------ the files

    /** The file in place [i] flies out of the arrow to its place, turning over (files further along than fit come with the last). */
    @Composable
    fun Modifier.flying(i: Int): Modifier {
        val here = remember { arrayOfNulls<LayoutCoordinates>(1) }
        return this.onPlaced { here[0] = it }.graphicsLayer {
            val t = since(FIRST_MS + i.coerceAtMost(LAST) * STEP_MS, FILE_MS)
            if (t >= 1f) return@graphicsLayer
            val at = here[0]; val box = panel
            if (at == null || box == null || !at.isAttached || !box.isAttached) { alpha = 0f; return@graphicsLayer }
            val a = arrow(Size(box.size.width.toFloat(), box.size.height.toFloat()))
            val d = a - box.localPositionOf(at, Offset(size.width / 2, size.height / 2))
            val far = if (up) 0.8f else 0.25f                                                        // goes a little too far, and back (a row has less room)
            val p = 1 + (1 + far) * (t - 1).pow(3) + far * (t - 1).pow(2)
            translationX = d.x * (1 - p)
            translationY = d.y * (1 - p) - if (up) abs(d.x) * sin(PI.toFloat() * t) * 0.08f else 0f  // (the covers in a slight arc)
            scaleX = 0.12f + 0.88f * p; scaleY = scaleX
            alpha = (t * 5).coerceAtMost(1f)
            cameraDistance = 14f
            rotationY = (1 - t).pow(2) * 120f * (if (d.x > 0) 1 else -1)
            rotationZ = (1 - p) * (if (up) 38f * (if (d.x > 0) -1 else 1) else 16f * (if (d.y > 0) 1 else -1))
        }
    }

    /** The panel's words and buttons: they rise out of the light once it's open. */
    fun Modifier.settling(): Modifier = graphicsLayer {
        val t = since(120, 330)
        val p = 1 - (1 - t).pow(3)
        alpha = t; if (up) translationY = (1 - p) * 16.dp.toPx() else translationX = (1 - p) * 40.dp.toPx()
    }

    private fun since(from: Int, ms: Int) = ((clock.value * FILES_MS - from) / ms).coerceIn(0f, 1f)

    // ------------------------------------------------------------------ the light

    /** The arrow's burst, round [c]: a star flaring up, a ring going out, sparks thrown the panel's way. */
    fun DrawScope.burst(c: Offset) {
        val l = light.value
        if (l >= 1f) return
        val size = if (opening) 1f else 0.5f
        val flare = if (l < 0.1f) l / 0.1f else (1 - part(l, 0.1f to 0.62f)).pow(2)
        val glow = 95.dp.toPx() * size * (0.6f + 0.4f * flare)
        drawCircle(Brush.radialGradient(0f to GLOW.copy(alpha = 0.75f * flare), 0.35f to GLOW.copy(alpha = 0.22f * flare), 1f to Color.Transparent, center = c, radius = glow), glow, c)
        spark(c, 30.dp.toPx() * size * (0.35f + 0.65f * flare), flare, 50f * l)
        if (!opening) return
        val out = 1 - (1 - part(l, 0.02f to 0.6f)).pow(3)
        if (out < 1f) drawCircle(GLOW.copy(alpha = 0.55f * (1 - out)), 170.dp.toPx() * out, c, style = Stroke((3f - 2.4f * out).dp.toPx()))
        for (s in SPARKS) {
            val t = part(l, s.late to s.late + 0.72f)
            if (t <= 0f || t >= 1f) continue
            val far = (1 - (1 - t).pow(3)) * s.far.dp.toPx()
            val angle = (if (up) -PI / 2 else PI) + s.angle
            val twinkle = 0.75f + 0.25f * sin(t * 26 + s.angle * 9)
            spark(c + Offset((cos(angle) * far).toFloat(), (sin(angle) * far).toFloat()), s.r.dp.toPx(), (1 - t).pow(0.8f) * twinkle, s.angle * 40 + 120 * t, s.color)
        }
    }

    private fun DrawScope.spark(c: Offset, r: Float, alpha: Float, turn: Float, color: Color = Color.White) {
        if (alpha <= 0f || r <= 0f) return
        drawCircle(Brush.radialGradient(listOf(color.copy(alpha = 0.4f * alpha), Color.Transparent), c, r * 2.4f), r * 2.4f, c)
        withTransform({ translate(c.x, c.y); rotate(turn, Offset.Zero) }) { drawPath(sparkle(r), color.copy(alpha = alpha.coerceAtMost(1f))) }
    }

    private class Spark(val angle: Float, val far: Float, val r: Float, val late: Float, val color: Color)

    private companion object {
        const val LIGHT_MS = 1000
        const val FIRST_MS = 70; const val STEP_MS = 65; const val FILE_MS = 600; const val LAST = 8
        const val FILES_MS = FIRST_MS + LAST * STEP_MS + FILE_MS
        val GLOW = Color(214, 228, 255)                                          // the sky's cool white
        val HALO = listOf(14f to 0.10f, 7f to 0.20f, 2f to 0.95f)                // dp wide, how bright
        val TAILS = listOf(Triple(0.20f, 2f, 0.35f), Triple(0.12f, 5f, 0.25f), Triple(0.06f, 2.6f, 1f))      // part of the way round, dp wide, how bright
        val SPARKS = java.util.Random(5).let { rnd ->
            List(22) { Spark((rnd.nextFloat() - 0.5f) * 2.9f, 70f + 190f * rnd.nextFloat(), 1.6f + 3.4f * rnd.nextFloat(), 0.04f + 0.14f * rnd.nextFloat(),
                listOf(Color.White, Color(205, 220, 255), Color(255, 236, 214))[rnd.nextInt(3)]) }
        }
    }
}

private fun mix(a: Float, b: Float, t: Float) = a + (b - a) * t

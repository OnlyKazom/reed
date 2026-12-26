package app.reed.ui

import android.os.SystemClock
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateCentroid
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.wrapContentSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.snapshotFlow
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathMeasure
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.graphics.vector.VectorPainter
import androidx.compose.ui.graphics.vector.rememberVectorPainter
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

private const val EDGE_DP = 36f           // holding a dragged file this close to the map's edge moves the map…
private const val EDGE_SPEED_DP = 9f      // …this many dp per frame right at the edge (much less further in)

/**
 * The map: one finger on empty space (or on a box) moves it, two fingers pinch-zoom it (anywhere, over boxes too);
 * a star follows a finger that drags it (straight away, or after holding it), a tap opens or closes it; held and let go
 * without moving, a star opens its menu (empty space opens the map's menu as soon as it's held).
 */
@Composable
fun StarMap(lib: Lib, modifier: Modifier = Modifier) {
    val map = lib.map
    val store = lib.data.store
    val drag = lib.drag
    val density = LocalDensity.current.density
    map.density = density
    val haptics = LocalHapticFeedback.current
    val measurer = rememberTextMeasurer(cacheSize = 64)
    val labels = remember { HashMap<String, TextLayoutResult>() }
    val labelStyle = TextStyle(fontSize = LABEL_SP.sp, color = Color(236, 236, 240))
    fun label(name: String) = labels.getOrPut(name) { measurer.measure(name, labelStyle) }
    map.labelSize = { name -> label(name).size.let { Size(it.width / density + 8, it.height / density + 4) } }
    val icons: Map<String, VectorPainter> = StarIcons.all.keys.associateWith { rememberVectorPainter(StarIcons.get(it)!!) }

    // dragging a file or a group: where it would land (a box's slot, or a star), the map moving near its edge
    LaunchedEffect(Unit) {
        snapshotFlow { drag.item.takeIf { !drag.away } to drag.pos }.collect { (item, p) ->
            if (item == null) { map.dropOn(null); return@collect }
            val t = boxTarget(lib, item, p)
            drag.indicator = t?.second
            map.dropOn(if (t == null && item is DragItem.File) map.starAt(p) else null)
        }
    }
    LaunchedEffect(drag.item) {
        fun speed(inside: Float): Float {
            val zone = EDGE_DP * density
            return if (inside >= zone) 0f else ((zone - inside) / zone).coerceAtMost(1f).let { it * it } * EDGE_SPEED_DP * density
        }
        while (drag.item != null) {
            val p = drag.pos
            if (drag.moved && !drag.away) {
                val v = Offset(speed(map.size.width - p.x) - speed(p.x), speed(map.size.height - p.y) - speed(p.y))
                if (v != Offset.Zero) {
                    map.pan -= v
                    map.saveViewSoon()
                    drag.item?.let { item -> drag.indicator = boxTarget(lib, item, p)?.second }     // the map moved under a still finger
                }
            }
            delay(16)
        }
    }
    DisposableEffect(Unit) {
        drag.onDrop = { item, p ->
            val t = boxTarget(lib, item, p)?.first
            when {
                t is BoxTarget.File && item is DragItem.File -> store.placeFiles(t.folder, listOf(item.path), t.column, t.group, t.index)
                t is BoxTarget.Group && item is DragItem.Group -> store.moveGroup(t.folder, item.column, item.group, t.column, t.index)
                t == null && item is DragItem.File -> map.starAt(p)?.let { store.placeFiles(it, listOf(item.path)) }
                else -> {}
            }
            map.dropOn(null)
        }
        drag.onScroll = { _, d -> map.pan += d; map.saveViewSoon() }        // a second finger moves the map meanwhile
        drag.onFling = null
        onDispose { drag.onDrop = null; drag.onScroll = null }
    }

    Box(modifier.fillMaxSize().onSizeChanged { map.size = it }
        // two fingers: zoom round where they are and move with them (before the boxes see them)
        .pointerInput(Unit) {
            awaitEachGesture {
                awaitFirstDown(requireUnconsumed = false, pass = PointerEventPass.Initial)
                while (true) {
                    val e = awaitPointerEvent(PointerEventPass.Initial)
                    if (e.changes.none { it.pressed }) break
                    if (drag.item == null && e.changes.count { it.pressed } >= 2) {
                        map.finishSettle()
                        val z = e.calculateZoom()
                        val c = e.calculateCentroid(useCurrent = true)
                        if (z != 1f && c != Offset.Unspecified) map.zoomAround(map.zoom * z, c)
                        map.pan += e.calculatePan()
                        map.saveViewSoon()
                        e.changes.forEach { it.consume() }
                    }
                }
            }
        }
        // one finger
        .pointerInput(Unit) {
            awaitEachGesture {
                val down = awaitFirstDown(requireUnconsumed = false)
                if (drag.item != null) return@awaitEachGesture
                map.finishSettle()
                val onBox = map.boxAt(down.position) != null
                val star = if (onBox) null else map.starAt(down.position)
                map.press(star)
                val was = star?.let { map.pos[it] } ?: map.pan
                val longAt = down.uptimeMillis + viewConfiguration.longPressTimeoutMillis
                var moving = false
                var held = false                                              // a star held still: picked up
                try {
                    while (true) {
                        val wait = longAt - SystemClock.uptimeMillis()
                        val e = if (moving || held || onBox) awaitPointerEvent() else withTimeoutOrNull(max(1L, wait)) { awaitPointerEvent() }
                        if (e == null) {
                            haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                            if (star != null) { held = true; continue }       // a star: drag it now, or let go for its menu
                            lib.mapMenu(down.position)                        // the sky: its menu
                            do { val u = awaitPointerEvent(); u.changes.forEach { it.consume() } } while (u.changes.any { it.pressed })
                            break
                        }
                        val c = e.changes.firstOrNull { it.id == down.id } ?: break
                        if (e.changes.count { it.pressed } >= 2 || (c.isConsumed && !moving)) break      // pinching, or a box took it
                        if (!c.pressed) {
                            if (moving) { if (star != null) map.starDropped(star) else map.saveViewSoon() }
                            else if (held) { map.press(null); lib.starMenu(star!!, down.position) }
                            else if (star != null) map.toggle(star)
                            break
                        }
                        val d = c.position - down.position
                        if (!moving && d.getDistance() > viewConfiguration.touchSlop) moving = true
                        if (moving) {
                            if (star != null) map.moveStar(star, was + d / map.scale) else map.pan = was + d
                            c.consume()
                        }
                    }
                } finally {
                    map.press(null)
                }
            }
        }) {
        Canvas(Modifier.fillMaxSize()) { paintMap(map, lib, density, ::label, icons) }
        // the boxes of open stars (and of stars opening or closing: they fade in and out)
        for (fid in map.shown.toList()) key(fid) { StarBoxes(lib, fid) }
    }
}

/** The boxes of the open star [fid], in their places on the map. */
@Composable
private fun StarBoxes(lib: Lib, fid: String) {
    val map = lib.map
    val store = lib.data.store
    val density = LocalDensity.current.density
    val folder = store.folder(fid) ?: return
    val live = map.live(fid)
    // A star flying open gets its rows a few per picture, while its boxes can't be seen yet: all of them at
    // once made it catch. (Empty rows keep their place, so the boxes have their full size straight away.)
    val rowsReady = remember { mutableIntStateOf(if (live) Int.MAX_VALUE else 0) }
    LaunchedEffect(Unit) {
        val all = store.files(folder).size
        while (rowsReady.intValue < all) { withFrameNanos { }; rowsReady.intValue += max(3, all / 25) }
        rowsReady.intValue = Int.MAX_VALUE
    }
    folder.columns.forEachIndexed { ci, col ->
        key(col.id) {
            Box(Modifier
                .offset {
                    val at = map.pos[fid]; val off = map.offsets[col.id]
                    if (at == null || off == null) IntOffset(-40000, -40000)
                    else map.toScreen(at + off).let { IntOffset(it.x.roundToInt(), it.y.roundToInt()) }
                }
                .wrapContentSize(Alignment.TopStart, unbounded = true)
                .graphicsLayer {
                    scaleX = map.zoom; scaleY = map.zoom
                    transformOrigin = TransformOrigin(0f, 0f)
                    alpha = part(map.openness[fid] ?: 0f, FILL)
                }
                .onSizeChanged { map.boxMeasured(col.id, Size(it.width / density, it.height / density)) }
                .then(if (live) Modifier else Modifier.pointerInput(Unit) {       // (not to be used while it flies)
                    awaitPointerEventScope { while (true) awaitPointerEvent(PointerEventPass.Initial).changes.forEach { it.consume() } }
                })) {
                ColumnBox(lib, folder, ci, col, rowsReady)
            }
        }
    }
}

// ---------------------------------------------------------------------- painting

private val LINE = Color(255, 255, 255, 105)
private val EDGE = Color(255, 255, 255, 150)

private fun DrawScope.paintMap(map: MapState, lib: Lib, density: Float, label: (String) -> TextLayoutResult, icons: Map<String, VectorPainter>) {
    val store = lib.data.store
    val o = map.origin
    val s = map.scale
    val z = map.zoom
    val line = Stroke(max(0.8f, 1.4f * min(z, 1.2f)) * density, cap = StrokeCap.Round)
    for ((fid, at) in map.pos) drawPath(curve(o, map.toScreen(at), MapState.bend(fid, map.pos)), LINE, style = line)
    for (fid in map.shown) {                                // from an open star to each of its boxes (growing out)
        val star = map.toScreen(map.pos[fid] ?: continue)
        val grow = part(map.openness[fid] ?: 0f, GROW)
        for (c in store.folder(fid)?.columns.orEmpty()) {
            val r = map.boxRect(fid, c.id) ?: continue
            val (at, facing) = MapState.anchor(r, star, 20 * s)
            val path = branch(star, at, facing)
            if (grow >= 1f) drawPath(path, LINE, style = line) else if (grow > 0f) drawPath(firstPart(path, grow), LINE, style = line)
        }
    }
    paintCentre(o, s)
    for ((fid, at) in map.pos) {
        val f = store.folder(fid) ?: continue
        val lit = map.glow[fid] ?: 0f
        paintStar(map.toScreen(at), hexColor(f.color), s * (1 + 0.25f * lit), lit, density, map.icons[fid]?.let { icons[it] })
    }
    for (fid in map.pos.keys) {                             // names under the stars
        val f = store.folder(fid) ?: continue
        val c = map.toScreen(map.pos[fid]!!)
        val t = label(f.name)
        withTransform({ translate(c.x - t.size.width * z / 2, c.y + LABEL_GAP * s); scale(z, z, Offset.Zero) }) { drawText(t) }
    }
    val edge = Stroke(max(0.8f, 1.2f * z) * density, cap = StrokeCap.Round, join = StrokeJoin.Round)
    for (fid in map.shown) {                                // the outline running round boxes that are coming out (or going in)
        if (map.live(fid)) continue
        val e = map.openness[fid] ?: 0f
        val trace = part(e, TRACE); val fill = part(e, FILL)
        if (trace <= 0f || fill >= 1f) continue
        val star = map.toScreen(map.pos[fid] ?: continue)
        for (c in store.folder(fid)?.columns.orEmpty()) {
            val r = map.boxRect(fid, c.id) ?: continue
            val inner = Rect(r.left + s, r.top + s, r.right - s, r.bottom - s)
            for (half in traced(inner, 12 * s, MapState.anchor(r, star, 20 * s).first, trace)) drawPath(half, EDGE, style = edge)
        }
    }
}

/** From a to b, bowed to one side by [bow] (a part of its length; + bows toward the clockwise side). */
private fun curve(a: Offset, b: Offset, bow: Float): Path {
    val d = b - a
    val mid = (a + b) / 2f + Offset(-d.y, d.x) * bow
    return Path().apply { moveTo(a.x, a.y); quadraticTo(mid.x, mid.y, b.x, b.y) }
}

/** From a star at a to its box's side at b: leaves heading for the box and lands square on that side. */
private fun branch(a: Offset, b: Offset, facing: Offset): Path {
    val d = b - a
    val c1 = a + d * 0.3f
    val c2 = b + facing * (d.getDistance() * 0.45f)
    return Path().apply { moveTo(a.x, a.y); cubicTo(c1.x, c1.y, c2.x, c2.y, b.x, b.y) }
}

/** The first [f] of [path]. */
private fun firstPart(path: Path, f: Float): Path {
    val m = PathMeasure().apply { setPath(path, false) }
    return Path().also { m.getSegment(0f, m.length * f, it, true) }
}

/** The outline of [r] drawn [f] of the way round, from [start] both ways. */
private fun traced(r: Rect, radius: Float, start: Offset, f: Float): List<Path> {
    val outline = Path().apply { addRoundRect(androidx.compose.ui.geometry.RoundRect(r, androidx.compose.ui.geometry.CornerRadius(radius))) }
    val m = PathMeasure().apply { setPath(outline, true) }
    val n = max(24, (m.length / 6).toInt())
    val pts = (0 until n).map { m.getPosition(m.length * it / n) }
    val i = pts.indices.minByOrNull { (pts[it] - start).let { d -> kotlin.math.abs(d.x) + kotlin.math.abs(d.y) } } ?: 0
    val ring = pts.drop(i) + pts.take(i)
    val k = (f * ring.size / 2).toInt()
    fun line(points: List<Offset>) = Path().apply { moveTo(start.x, start.y); points.forEach { lineTo(it.x, it.y) } }
    return listOf(line(ring.take(k + 1)), line(listOf(ring[0]) + ring.reversed().take(k)))
}

private fun DrawScope.paintCentre(o: Offset, s: Float) {
    drawCircle(Brush.radialGradient(listOf(Color(255, 255, 255, 90), Color.Transparent), o, 22 * s), 22 * s, o)
    drawCircle(Color.White, 5 * s, o)
}

/** A four-ray star of light in the folder's colour; its icon (if it has one) in a disc in the middle. [s]: px per dp. */
private fun DrawScope.paintStar(c: Offset, color: Color, s: Float, lit: Float, density: Float, icon: VectorPainter?) {
    val glow = STAR * 4.2f * s                                    // the light around it, in its colour
    drawCircle(Brush.radialGradient(0f to color.copy(alpha = 0.42f + 0.25f * lit), 0.4f to color.copy(alpha = 0.12f + 0.08f * lit),
        1f to color.copy(alpha = 0f), center = c, radius = glow), glow, c)
    translate(c.x, c.y) {                                          // rays: white in the middle, its colour outward
        drawPath(sparkle(RAYS * s), Brush.radialGradient(0f to Color.White, 0.35f to lighter(color, 1.3f), 1f to color.copy(alpha = 0f),
            center = Offset.Zero, radius = RAYS * 2.6f * s))
    }
    if (icon != null) {
        val r = STAR * 1.3f * s
        drawCircle(Brush.radialGradient(listOf(darker(color, 1.2f), darker(color, 2.3f)), c + Offset(-0.3f, -0.4f) * STAR * s, STAR * 1.6f * s), r, c)
        drawCircle(lighter(color, 1.4f), r, c, style = Stroke(max(0.8f, 1.3f * s / density) * density))
        val px = STAR * 1.6f * s
        translate(c.x - px / 2, c.y - px / 2) { with(icon) { draw(Size(px, px)) } }
        return
    }
    drawCircle(Color.White, STAR * 0.42f * s, c)
}

/** Like Qt's QColor.lighter / darker: the colour's brightness times (or divided by) [f]. */
fun lighter(c: Color, f: Float): Color {
    val hsv = FloatArray(3).also { android.graphics.Color.colorToHSV(c.toArgb(), it) }
    var v = hsv[2] * f
    if (v > 1f) { hsv[1] = (hsv[1] - (v - 1f)).coerceAtLeast(0f); v = 1f }
    hsv[2] = v
    return Color(android.graphics.Color.HSVToColor(hsv)).copy(alpha = c.alpha)
}

fun darker(c: Color, f: Float): Color {
    val hsv = FloatArray(3).also { android.graphics.Color.colorToHSV(c.toArgb(), it) }
    hsv[2] /= f
    return Color(android.graphics.Color.HSVToColor(hsv)).copy(alpha = c.alpha)
}

/** A star drawn small (search results, the colour and icon dialogs). */
@Composable
fun MiniStar(color: Color, icon: String?, modifier: Modifier) {
    val painter = icon?.let { StarIcons.get(it) }?.let { rememberVectorPainter(it) }
    val density = LocalDensity.current.density
    Canvas(modifier) { paintStar(center, color, size.minDimension / (RAYS * 2.6f * 2) , 0f, density, painter) }
}


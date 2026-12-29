package app.reed.ui

import android.os.SystemClock
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.IntState
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChange
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.layout.LayoutCoordinates
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.reed.data.Formats
import app.reed.data.LibraryStore
import java.io.File

/*
 * A star's columns as boxes on the map (as desktop reed's reed/board.py): each box holds the column's groups and
 * numbered files, all rearrangeable by long-press and drag. Boxes are compact (small next to the stars): pinch to
 * read them bigger. Sizes here are a box's own, at zoom 1; the map scales the whole box.
 *
 * Touch: tap a file to open it (its check-mark spot, at the right end, ticks it); long-press and drag a file or a
 * group to move it (onto another box or a star too); long-press and let go: its menu. Drag a box by its name to
 * move it (or hold the name, then drag); double-tap the name to rename it; ⋮ beside the name: the column's menu.
 */

private const val ROW_H = 30
private const val HEADER_H = 24
private const val CHECK_W = 26
private val BOX_TEXT = 12.sp

/** Where each box's groups and rows are on screen (root px), for working out where a dragged item would land. */
class BoxGeometry {
    val boxes = HashMap<String, Rect>()                                 // column id → its box
    val where = HashMap<String, Pair<String, Int>>()                    // column id → (folder id, column index)
    val groups = HashMap<Pair<String, Int>, Rect>()                     // (column id, group) → its block
    val rows = HashMap<Triple<String, Int, Int>, Rect>()                // (column id, group, row) → the row
    val hints = HashMap<Pair<String, Int>, Rect>()                      // (column id, group) → its "drop here" hint
}

/** One column's box. [rowsReady]: how many of the star's file rows are there yet (the rest keep an empty place). */
@Composable
fun ColumnBox(lib: Lib, folder: LibraryStore.Folder, ci: Int, col: LibraryStore.Column, rowsReady: IntState) {
    val geo = lib.geo
    SideEffect { geo.where[col.id] = folder.id to ci }
    DisposableEffect(col.id) { onDispose { geo.boxes.remove(col.id); geo.where.remove(col.id) } }
    Column(Modifier.width(BOX_W.dp).nightBox(12.dp).trackBounds(geo.boxes, col.id).padding(horizontal = 6.dp, vertical = 6.dp)) {
        BoxName(lib, folder, ci, col)
        col.groups.forEachIndexed { gi, g -> key(g.id) { GroupBlock(lib, folder, col.id, ci, gi, g, only = col.groups.size == 1, rowsReady) } }
        Text("+  New group", style = Reed.small.copy(fontSize = 11.sp), modifier = Modifier.padding(top = 2.dp).clip(RoundedCornerShape(8.dp))
            .pointerInput(ci) { detectTapGestures { lib.dialog(LibDialog.NewGroup(folder.id, ci)) } }
            .padding(horizontal = 8.dp, vertical = 6.dp))
    }
}

/** A box's name. Drag it (straight away, or after holding it) to move the box around the map; double-tap to rename; ⋮ for the column's menu. */
@Composable
private fun BoxName(lib: Lib, folder: LibraryStore.Folder, ci: Int, col: LibraryStore.Column) {
    var dots by remember { mutableStateOf<LayoutCoordinates?>(null) }
    val map = lib.map
    val haptics = LocalHapticFeedback.current
    Row(Modifier.fillMaxWidth().height((HEADER_H + 4).dp)
        .pointerInput(col.id) {
            awaitEachGesture {
                val down = awaitFirstDown(requireUnconsumed = false)
                val longAt = down.uptimeMillis + viewConfiguration.longPressTimeoutMillis
                var moving = false
                var held = false
                while (true) {
                    val e = if (moving || held) awaitPointerEvent()
                            else withTimeoutOrNull(maxOf(1L, longAt - SystemClock.uptimeMillis())) { awaitPointerEvent() }
                    if (e == null) { held = true; haptics.performHapticFeedback(HapticFeedbackType.LongPress); continue }    // picked up
                    val c = e.changes.firstOrNull { it.id == down.id } ?: break
                    if (!c.pressed || e.changes.count { it.pressed } >= 2 || (c.isConsumed && !moving)) break
                    if (!moving && (c.position - down.position).getDistance() > viewConfiguration.touchSlop) { moving = true; map.finishSettle() }
                    if (moving) { map.moveBox(col.id, c.positionChange() * map.zoom); c.consume() }
                }
                if (moving) map.boxDropped(col.id)
            }
        }
        .pointerInput(col.id, ci) { detectTapGestures(onDoubleTap = { lib.dialog(LibDialog.RenameColumn(folder.id, ci, col.title)) }) }
        .drawBehind {
            val y = size.height - 2.dp.toPx()
            drawLine(Color.White, Offset(4.dp.toPx(), y), Offset(size.width - 4.dp.toPx(), y), 1.dp.toPx())
        }.padding(start = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(col.title.ifEmpty { "Column ${ci + 1}" }, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f),
            style = Reed.heading.copy(fontSize = 13.5.sp, color = if (col.title.isEmpty()) Reed.dim else Reed.text))
        IconBtn("more", "Column menu", onClick = {
            val at = dots?.let { it.localToRoot(Offset(it.size.width / 2f, it.size.height.toFloat())) } ?: Offset.Zero
            lib.columnMenu(folder, ci, at)
        }, size = 26.dp, modifier = Modifier.onGloballyPositioned { dots = it })
    }
}

@Composable
private fun GroupBlock(lib: Lib, folder: LibraryStore.Folder, colId: String, ci: Int, gi: Int, g: LibraryStore.Group, only: Boolean, rowsReady: IntState) {
    val geo = lib.geo
    DisposableEffect(colId, gi) { onDispose { geo.groups.remove(colId to gi); geo.hints.remove(colId to gi) } }
    Column(Modifier.fillMaxWidth().padding(vertical = 1.dp).clip(RoundedCornerShape(9.dp)).background(Color(255, 255, 255, 9))
        .trackBounds(geo.groups, colId to gi).padding(start = 3.dp, end = 3.dp, top = 2.dp, bottom = 4.dp)) {
        if (g.title.isNotEmpty()) GroupHeader(lib, folder, ci, gi, g)
        val before = folder.columns.take(ci).sumOf { c -> c.groups.sumOf { it.items.size } } + folder.columns[ci].groups.take(gi).sumOf { it.items.size }
        g.items.forEachIndexed { k, path ->
            key(path) {
                val ready by remember(before + k) { derivedStateOf { before + k < rowsReady.intValue } }
                if (ready) FileRow(lib, folder, colId, ci, gi, k, path) else Spacer(Modifier.height(ROW_H.dp))
            }
        }
        if (g.items.isEmpty()) EmptyHint(if (only) "Drop files here" else "Empty group — drop files here", Modifier.trackBounds(geo.hints, colId to gi))
    }
}

@Composable
private fun GroupHeader(lib: Lib, folder: LibraryStore.Folder, ci: Int, gi: Int, g: LibraryStore.Group) {
    val data = lib.data
    val done = g.items.count { data.isDone(it) }
    Column(Modifier.fillMaxWidth()
        .dragSource(lib.drag, onHold = { lib.groupMenu(folder, ci, gi, lib.drag.pos) }) { DragItem.Group(folder.id, ci, gi, g.title) }
        .pointerInput(folder.id, ci, gi) { detectTapGestures(onDoubleTap = { lib.dialog(LibDialog.RenameGroup(folder.id, ci, gi, g.title)) }) }) {
        Row(Modifier.fillMaxWidth().height(HEADER_H.dp).padding(start = 8.dp, end = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(g.title, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f),
                style = Reed.body.copy(fontSize = 13.sp, fontWeight = FontWeight.Bold))
            Text(if (done > 0) "$done/${g.items.size}" else "${g.items.size}", style = Reed.small.copy(fontSize = 11.sp),
                modifier = Modifier.padding(start = 6.dp))
        }
        DoneBar(done, g.items.size)
    }
}

/**
 * Under a group's name, across the group: how much of it is marked done. It opens out with the first finished
 * file and fills smoothly; once everything is done it shines a little brighter.
 */
@Composable
private fun DoneBar(done: Int, total: Int) {
    val shown by animateFloatAsState(if (done > 0) 1f else 0f, tween(320, easing = FastOutSlowInEasing), label = "bar")
    val fill by animateFloatAsState(if (total == 0) 0f else done / total.toFloat(), tween(700, easing = FastOutSlowInEasing), label = "fill")
    if (shown <= 0.01f) return
    val shape = RoundedCornerShape(2.5.dp)
    val end = Color.White.copy(alpha = if (fill >= 0.999f) 1f else 0.88f)          // brighter once all done
    Box(Modifier.fillMaxWidth().height(9.dp * shown).padding(start = 8.dp, end = 8.dp, bottom = 4.dp)
        .graphicsLayer { alpha = shown }.clip(shape).background(Color.Black.copy(alpha = 0.22f))) {      // the track: a faint dark groove
        Box(Modifier.fillMaxHeight().fillMaxWidth(fill.coerceIn(0f, 1f)).clip(shape)                       // what's done: white, edged in black
            .background(Brush.horizontalGradient(listOf(Color.White.copy(alpha = 0.75f), end))).border(1.dp, Color.Black, shape))
    }
}

@Composable
private fun FileRow(lib: Lib, folder: LibraryStore.Folder, colId: String, ci: Int, gi: Int, k: Int, path: String) {
    val data = lib.data
    val geo = lib.geo
    val missing = !File(path).exists()
    val done = data.isDone(path)
    var down by remember { mutableStateOf(false) }
    val rowKey = Triple(colId, gi, k)
    DisposableEffect(rowKey) { onDispose { geo.rows.remove(rowKey) } }
    Row(Modifier.fillMaxWidth().height(ROW_H.dp).clip(RoundedCornerShape(8.dp))
        .background(if (down) Space.hover else Color.Transparent)
        .trackBounds(geo.rows, rowKey)
        .dragSource(lib.drag, onHold = { lib.fileMenu(folder, ci, gi, path, lib.drag.pos) }) { DragItem.File(path, folder.id, Formats.displayName(path)) }
        .pointerInput(path, folder.id) {
            detectTapGestures(onPress = { down = true; tryAwaitRelease(); down = false }) { at ->
                when {
                    at.x >= size.width - (CHECK_W + 4).dp.toPx() -> data.setDone(path, !data.isDone(path))     // the check-mark spot
                    missing -> lib.dialog(LibDialog.Missing(folder.id, path))
                    else -> lib.open(path)
                }
            }
        }, verticalAlignment = Alignment.CenterVertically) {
        Text("${k + 1}", style = Reed.small.copy(fontSize = 11.sp), modifier = Modifier.width(20.dp), textAlign = TextAlign.End)
        Spacer(Modifier.width(8.dp))
        Thumb(path, Modifier.size(16.dp, 24.dp))
        Spacer(Modifier.width(8.dp))
        Text(Formats.displayName(path), maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f),
            style = Reed.body.copy(fontSize = BOX_TEXT, color = if (missing) Reed.dim else Reed.text,
                textDecoration = if (missing) TextDecoration.LineThrough else null))
        Spacer(Modifier.width(4.dp))
        CheckSpot(done)
    }
}

/** The check-mark spot at a file row's right end: a faint ring, or the tick (drawn in when it's marked done). */
@Composable
private fun CheckSpot(done: Boolean) {
    val tick = remember { Animatable(if (done) 1f else 0f) }
    LaunchedEffect(done) { tick.animateTo(if (done) 1f else 0f, tween(if (done) 620 else 260, easing = LinearEasing)) }
    Box(Modifier.size(CHECK_W.dp), contentAlignment = Alignment.Center) {
        if (done || tick.value > 0f) CheckMark(tick.value, appearing = done, modifier = Modifier.size(CHECK_W.dp))
        else Canvas(Modifier.size(14.dp)) { drawCircle(Color.White.copy(alpha = 0.18f), size.minDimension / 2 - 1.dp.toPx(), style = Stroke(1.dp.toPx())) }
    }
}

@Composable
private fun EmptyHint(text: String, modifier: Modifier) {
    Box(modifier.fillMaxWidth().height((ROW_H + 8).dp).padding(4.dp).drawBehind {
        drawRoundRect(Color.White.copy(alpha = 0.7f), cornerRadius = androidx.compose.ui.geometry.CornerRadius(8.dp.toPx()),
            style = Stroke(1.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(4.dp.toPx(), 3.dp.toPx()))))
    }, contentAlignment = Alignment.Center) {
        Text(text, style = Reed.small.copy(fontSize = 11.sp), maxLines = 1)
    }
}

// ---------------------------------------------------------------------- where a dragged item lands

sealed class BoxTarget {
    class File(val folder: String, val column: Int, val group: Int, val index: Int) : BoxTarget()
    class Group(val folder: String, val column: Int, val index: Int) : BoxTarget()
}

/** Where [item] dropped at [p] (root px) would land in a live box, and the line to show there (null: not in a box). */
fun boxTarget(lib: Lib, item: DragItem, p: Offset): Pair<BoxTarget, Rect>? {
    val geo = lib.geo
    val map = lib.map
    val colId = geo.boxes.entries.lastOrNull { (id, r) -> r.contains(p) && geo.where[id]?.first?.let { map.live(it) } == true }?.key ?: return null
    val (fid, ci) = geo.where[colId] ?: return null
    val box = geo.boxes[colId] ?: return null
    val col = lib.data.store.folder(fid)?.columns?.getOrNull(ci) ?: return null
    val s = map.scale
    val m = 12 * s; val t = maxOf(2f, 3 * s)
    fun line(y: Float) = Rect(box.left + m, y - t / 2, box.right - m, y + t / 2)
    if (item is DragItem.Group) {
        if (item.folder != fid) return null                 // (groups stay in their folder)
        val gr = col.groups.indices.mapNotNull { gi -> geo.groups[colId to gi]?.let { gi to it } }
        val index = gr.count { it.second.center.y < p.y }
        val y = gr.getOrNull(index)?.second?.top ?: gr.lastOrNull()?.second?.bottom ?: (box.top + (HEADER_H + 14) * s)
        return BoxTarget.Group(fid, ci, index) to line(y)
    }
    if (col.groups.isEmpty()) return BoxTarget.File(fid, ci, 0, 0) to line(box.top + (HEADER_H + 14) * s)
    var gi = col.groups.size - 1
    for (i in col.groups.indices) { val r = geo.groups[colId to i] ?: continue; if (p.y <= r.bottom) { gi = i; break } }
    val rows = col.groups[gi].items.indices.mapNotNull { k -> geo.rows[Triple(colId, gi, k)]?.let { k to it } }
    val index = rows.count { it.second.center.y < p.y }
    val y = rows.getOrNull(index)?.second?.top ?: rows.lastOrNull()?.second?.bottom
        ?: geo.hints[colId to gi]?.center?.y ?: geo.groups[colId to gi]?.bottom ?: (box.top + (HEADER_H + 14) * s)
    return BoxTarget.File(fid, ci, gi, index) to line(y)
}

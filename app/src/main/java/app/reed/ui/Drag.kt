package app.reed.ui

import androidx.compose.foundation.gestures.detectDragGesturesAfterLongPress
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.LayoutCoordinates
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalHapticFeedback

/** Something being dragged around the library. */
sealed class DragItem(val label: String) {
    class File(val path: String, val fromFolder: String?, label: String) : DragItem(label)
    class Group(val column: Int, val group: Int, label: String) : DragItem(label)
    class Column(val column: Int, label: String) : DragItem(label)
    class Folder(val id: String, label: String) : DragItem(label)
}

/**
 * Long-press-and-drag for touch. The item follows the finger (as a small "ghost" drawn at the root),
 * the active screen shows where it would land ([indicator]) and handles the drop.
 */
class DragController {
    var item by mutableStateOf<DragItem?>(null); private set
    var pos by mutableStateOf(Offset.Zero)
    var indicator by mutableStateOf<Rect?>(null)
    var highlight by mutableStateOf<String?>(null)        // e.g. the folder card a file would go into
    var onDrop: ((DragItem, Offset) -> Unit)? = null

    fun start(item: DragItem, at: Offset) { this.item = item; pos = at }

    fun drop() {
        val i = item
        item = null; indicator = null; highlight = null
        if (i != null) onDrop?.invoke(i, pos)
    }

    fun cancel() { item = null; indicator = null; highlight = null }
}

fun Modifier.dragSource(drag: DragController, item: () -> DragItem): Modifier = composed {
    var coords by remember { mutableStateOf<LayoutCoordinates?>(null) }
    val haptics = LocalHapticFeedback.current
    this
        .onGloballyPositioned { coords = it }
        .pointerInput(Unit) {
            detectDragGesturesAfterLongPress(
                onDragStart = { off ->
                    haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                    drag.start(item(), coords?.localToRoot(off) ?: off)
                },
                onDrag = { change, delta -> change.consume(); drag.pos += delta },
                onDragEnd = { drag.drop() },
                onDragCancel = { drag.cancel() },
            )
        }
}

/** Records where a composable is on screen (root coordinates) under key. */
fun <K> Modifier.trackBounds(map: MutableMap<K, Rect>, key: K): Modifier =
    this.onGloballyPositioned { map[key] = it.boundsInRootSafe() }

private fun LayoutCoordinates.boundsInRootSafe(): Rect =
    if (isAttached) boundsInRoot() else Rect.Zero

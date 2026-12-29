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
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.PointerId
import androidx.compose.ui.input.pointer.changedToDownIgnoreConsumed
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.util.VelocityTracker
import androidx.compose.ui.layout.LayoutCoordinates
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.unit.Velocity
import kotlin.math.abs

/** Something being dragged around the library. */
sealed class DragItem(val label: String) {
    class File(val path: String, val fromFolder: String?, label: String) : DragItem(label)
    class Group(val folder: String, val column: Int, val group: Int, label: String) : DragItem(label)
}

/**
 * Long-press-and-drag for touch. The item follows the finger (as a small "ghost" drawn at the root),
 * the active screen shows where it would land ([indicator]) and handles the drop. Once picked up, the
 * finger is followed by [dragFingers] on the screen's root ([carried]), not by the row it came from.
 */
class DragController {
    var item by mutableStateOf<DragItem?>(null); private set
    private var start = Offset.Zero
    private var hold: (() -> Unit)? = null
    /** Moved away from where it was picked up (until then it's only being held: no ghost, and letting go opens its menu). */
    var moved by mutableStateOf(false); private set
    private var at by mutableStateOf(Offset.Zero)
    var pos: Offset
        get() = at
        set(v) { at = v; if (!moved && (v - start).getDistance() > SLOP_PX) moved = true }
    var indicator by mutableStateOf<Rect?>(null)
    var highlight by mutableStateOf<String?>(null)        // e.g. the folder card a file would go into
    var carried = false                                   // the root follows the finger (it can't in a pop-up sheet)
    /** Hands a file over to Android once it moves, so it can be dropped in other apps too ([dragOut]); false: it can't be. */
    var onOut: ((DragItem.File) -> Boolean)? = null
    private var asked = false
    /** Android is carrying the item (and shows it at the finger); [over] and [leave] tell where it is. */
    var out by mutableStateOf(false); private set
    /** …and it's over another app now. */
    var away by mutableStateOf(false); private set
    var onDrop: ((DragItem, Offset) -> Unit)? = null
    /** Meanwhile, other fingers scroll: the active screen moves what's under `at` by `delta` (one axis at a time)… */
    var onScroll: ((at: Offset, delta: Offset) -> Unit)? = null
    /** …and lets it glide on when such a finger lifts while moving. */
    var onFling: ((at: Offset, velocity: Velocity) -> Unit)? = null

    /** Picks [item] up at [at]; [onHold]: what letting go without moving it does (its menu: the touch right-click). */
    fun start(item: DragItem, at: Offset, onHold: (() -> Unit)? = null) {
        start = at; moved = false; hold = onHold; asked = false; out = false; away = false
        this.item = item; pos = at; carried = false
    }

    fun tryOut() {
        val i = item as? DragItem.File ?: return
        if (!moved || asked) return
        asked = true
        out = onOut?.invoke(i) == true
    }

    fun over(p: Offset) { away = false; pos = p }
    fun leave() { away = true; indicator = null }

    fun drop() {
        val i = item
        val held = !moved
        item = null; indicator = null; highlight = null
        if (i == null) return
        if (held) hold?.invoke() else onDrop?.invoke(i, pos)
    }

    fun cancel() { item = null; indicator = null; highlight = null }

    private companion object { const val SLOP_PX = 24f }
}

/** A long press picks the item up (the root's [dragFingers] then carries it; the row itself only where the root can't).
 *  Letting go without moving it runs [onHold] instead (its menu). */
fun Modifier.dragSource(drag: DragController, onHold: (() -> Unit)? = null, item: () -> DragItem): Modifier = composed {
    var coords by remember { mutableStateOf<LayoutCoordinates?>(null) }
    val haptics = LocalHapticFeedback.current
    this
        .onGloballyPositioned { coords = it }
        .pointerInput(Unit) {
            detectDragGesturesAfterLongPress(
                onDragStart = { off ->
                    haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                    drag.start(item(), coords?.localToRoot(off) ?: off, onHold)
                },
                onDrag = { change, delta -> change.consume(); if (!drag.carried) drag.pos += delta },
                onDragEnd = { if (!drag.carried) drag.drop() },
                onDragCancel = { if (!drag.carried) drag.cancel() },
            )
        }
}

/**
 * Fingers while something is being dragged; goes on the screen's root. The finger carrying the item is followed
 * here, so the item stays held even when the row it came from scrolls away (a list drops rows out of view), and
 * lifting it drops the item. Any other finger scrolls the screen as usual (the lists up and down, the board
 * sideways, with a fling at the end), so the item can be carried to a place that was out of view; those fingers
 * touch nothing else: no taps, no second drag.
 */
fun Modifier.dragFingers(drag: DragController): Modifier = pointerInput(drag) {
    class Finger { val velocity = VelocityTracker(); var moved = Offset.Zero; var axis = 0 }     // axis: 0 not yet, 1 sideways, 2 up/down
    val fingers = HashMap<PointerId, Finger>()
    var carrier: PointerId? = null
    awaitPointerEventScope {
        while (true) {
            val e = awaitPointerEvent(PointerEventPass.Initial)
            if (drag.item == null) carrier = null
            else if (carrier == null && !drag.out) {
                carrier = e.changes.firstOrNull { it.previousPressed && it.id !in fingers }?.id   // down since the pick-up
                drag.carried = carrier != null
            }
            for (c in e.changes) {
                if (c.id == carrier) {
                    if (drag.out) carrier = null                                                  // Android has it: this touch ends here
                    else if (c.pressed) { drag.pos = c.position; drag.tryOut() }
                    else { if (c.isConsumed) drag.cancel() else drag.drop(); carrier = null }     // (a cancelled touch arrives consumed)
                    c.consume()
                    continue
                }
                if (c.changedToDownIgnoreConsumed() && drag.item != null) fingers[c.id] = Finger()
                val f = fingers[c.id] ?: continue
                c.consume()
                f.velocity.addPosition(c.uptimeMillis, c.position)
                if (c.pressed) {
                    val d = c.position - c.previousPosition
                    if (f.axis == 0) {
                        f.moved += d
                        if (f.moved.getDistance() > viewConfiguration.touchSlop) f.axis = if (abs(f.moved.x) > abs(f.moved.y)) 1 else 2
                    }
                    if (f.axis != 0) drag.onScroll?.invoke(c.position, if (f.axis == 1) Offset(d.x, 0f) else Offset(0f, d.y))
                } else {
                    fingers.remove(c.id)
                    if (f.axis != 0) {
                        val v = f.velocity.calculateVelocity()
                        drag.onFling?.invoke(c.position, if (f.axis == 1) Velocity(v.x, 0f) else Velocity(0f, v.y))
                    }
                }
            }
        }
    }
}

/** Records where a composable is on screen (root coordinates) under key. */
fun <K> Modifier.trackBounds(map: MutableMap<K, Rect>, key: K): Modifier =
    this.onGloballyPositioned { map[key] = it.boundsInRootSafe() }

private fun LayoutCoordinates.boundsInRootSafe(): Rect =
    if (isAttached) boundsInRoot() else Rect.Zero

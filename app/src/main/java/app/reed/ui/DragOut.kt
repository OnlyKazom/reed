package app.reed.ui

import android.content.ClipData
import android.content.ClipDescription
import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Point
import android.net.Uri
import android.text.TextPaint
import android.text.TextUtils
import android.view.View
import androidx.compose.foundation.draganddrop.dragAndDropTarget
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.draganddrop.DragAndDropEvent
import androidx.compose.ui.draganddrop.DragAndDropTarget
import androidx.compose.ui.draganddrop.toAndroidDragEvent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.toArgb
import androidx.core.content.FileProvider
import app.reed.data.Formats
import java.io.File

/*
 * Dragging a file out of reed, into another app (split screen, a floating window, or after going home with the other
 * hand). A file picked up in the library becomes one of Android's own drags as soon as it moves: Android then carries
 * it, over every app, and tells reed where it is while it's over reed ([dragOutTarget]), so moving files around inside
 * the library works as before. If Android won't start its drag, the library's own one just goes on ([dragFingers]).
 */

/** The address another app can read the file at [path] from (share, drag out). */
fun sharedUri(context: Context, path: String): Uri = FileProvider.getUriForFile(context, "${context.packageName}.files", File(path))

/** What the other app receives: the file itself, with its type. */
fun fileClip(context: Context, path: String): ClipData =
    ClipData(ClipDescription(Formats.displayName(path), arrayOf(Formats.mimeType(path))), ClipData.Item(sharedUri(context, path)))

/** Hands the file being dragged over to Android; false if it can't be. */
fun dragOut(view: View, item: DragItem.File): Boolean {
    if (!File(item.path).exists()) return false
    val clip = runCatching { fileClip(view.context, item.path) }.getOrNull() ?: return false
    return view.startDragAndDrop(clip, LabelShadow(view, item.label), item, View.DRAG_FLAG_GLOBAL or View.DRAG_FLAG_GLOBAL_URI_READ)
}

/** On the screen's root: follows a file handed over to Android while it's over reed, and takes it if it's let go here. */
fun Modifier.dragOutTarget(drag: DragController): Modifier = composed {
    val target = remember(drag) {
        object : DragAndDropTarget {
            override fun onMoved(event: DragAndDropEvent) = drag.over(event.at())
            override fun onExited(event: DragAndDropEvent) = drag.leave()
            override fun onDrop(event: DragAndDropEvent): Boolean { drag.over(event.at()); drag.drop(); return true }
            override fun onEnded(event: DragAndDropEvent) = drag.cancel()       // let go somewhere else (after onDrop: nothing left to do)
        }
    }
    dragAndDropTarget(shouldStartDragAndDrop = { it.toAndroidDragEvent().localState is DragItem.File }, target = target)
}

private fun DragAndDropEvent.at() = toAndroidDragEvent().let { Offset(it.x, it.y) }

/** The file's name in a small night box, up and to the right of the finger (as the library's own ghost). */
private class LabelShadow(view: View, label: String) : View.DragShadowBuilder(view) {
    private val dp = view.resources.displayMetrics.density
    private val text = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        textSize = Reed.body.fontSize.value * view.resources.displayMetrics.scaledDensity
        color = Reed.text.toArgb()
    }
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Space.box.toArgb() }
    private val edge = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Space.edge.toArgb(); style = Paint.Style.STROKE; strokeWidth = 1.2f * dp }
    private val name = TextUtils.ellipsize(label, text, 320 * dp, TextUtils.TruncateAt.END).toString()
    private val left = 24f
    private val right = left + text.measureText(name) + 28 * dp
    private val bottom = text.descent() - text.ascent() + 20 * dp

    override fun onProvideShadowMetrics(size: Point, touch: Point) {
        size.set((right + dp).toInt(), maxOf(bottom.toInt() + 1, 64))
        touch.set(0, 64)
    }

    override fun onDrawShadow(canvas: Canvas) {
        for (p in listOf(fill, edge)) canvas.drawRoundRect(left + dp, dp, right - dp, bottom - dp, 11 * dp, 11 * dp, p)
        canvas.drawText(name, left + 14 * dp, 10 * dp - text.ascent(), text)
    }
}

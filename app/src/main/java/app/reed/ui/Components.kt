package app.reed.ui

import android.graphics.Bitmap
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.runtime.SideEffect
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.DialogWindowProvider
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.ClipOp
import androidx.compose.ui.graphics.PathMeasure
import androidx.compose.ui.graphics.PathOperation
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.reed.data.AppData

@Composable
fun IconBtn(
    icon: String, contentDescription: String, onClick: () -> Unit, modifier: Modifier = Modifier,
    selected: Boolean = false, enabled: Boolean = true, tint: Color? = null, size: Dp = 44.dp, onLongClick: (() -> Unit)? = null,
) {
    val density = LocalDensity.current.density
    val dots = remember(density) { tone(density, 0.85f) }
    // on a reader bar the page shows through: the icon is white where the page behind it is dark
    val glass = LocalReaderGlass.current
    var bounds by remember { mutableStateOf(Rect.Zero) }
    val dark = if (glass != null && tint == null) remember(glass.tick, bounds) { glass.darkBehind(bounds) } else LocalOnDark.current
    val ink = tint ?: if (dark) Reed.onDark else Reed.text
    Box(
        modifier.size(size).clip(RoundedCornerShape(12.dp))
            .then(if (glass != null) Modifier.onGloballyPositioned { bounds = it.boundsInRoot() } else Modifier)
            .then(if (!selected) Modifier else if (dark) Modifier.background(Color.White.copy(alpha = 0.18f))
                  else Modifier.background(Reed.ink(0.05f)).background(dots))     // selected: screentone (a light wash on dark)
            .then(if (onLongClick != null) Modifier.combinedClickable(enabled = enabled, onClick = onClick, onLongClick = onLongClick)
                  else Modifier.clickable(enabled = enabled, onClick = onClick)),
        contentAlignment = Alignment.Center,
    ) {
        Icon(ReedIcons.get(icon), contentDescription, Modifier.size(size * 0.5f), tint = if (enabled) ink else ink.copy(alpha = 0.35f))
    }
}

/** A floating panel, like the overlays in desktop reed: a sheet of paper with a hand-drawn ink outline
 *  (in the reader, the page behind it shows blurred through the paper). */
fun Modifier.panel(radius: Dp = 16.dp) = this.readerPanel(radius)

/** A dropdown menu in reed's look: a sheet of paper with an ink outline. */
@Composable
fun ReedMenu(expanded: Boolean, onDismissRequest: () -> Unit, content: @Composable ColumnScope.() -> Unit) =
    if (LocalReaderGlass.current == null && Glass.image != null) {
        // over the library's background picture: glass, its text white where the picture behind it is dark
        val data = AppData.get(LocalContext.current)
        val (at, dark) = rememberOnDark(data)
        DropdownMenu(expanded, onDismissRequest, shape = RoundedCornerShape(12.dp), containerColor = Color.Transparent,
            shadowElevation = 0.dp, tonalElevation = 0.dp, modifier = Modifier.sketch(Reed.menu, 12.dp, glass = true).then(at)) {
            GlassContent(dark) { content() }
        }
    } else DropdownMenu(expanded, onDismissRequest, shape = RoundedCornerShape(12.dp), containerColor = Reed.menu,
        border = BorderStroke(1.3.dp, Reed.ink(0.85f))) { CompositionLocalProvider(LocalReaderGlass provides null) { GlassContent(false) { content() } } }      // paper: ink inside

/**
 * The folder artwork, like desktop reed: inked like the rest of the sketchbook, a pale wash of the folder's
 * colour inside ink lines, the back a little paler than the front. [open] (0..1, may overshoot a little)
 * opens it: a sheet of paper slides up and the front tips forward.
 */
@Composable
fun FolderArt(color: Color, emoji: String, modifier: Modifier = Modifier, lifted: Boolean = false, open: Float = if (lifted) 1f else 0f) {
    val measurer = rememberTextMeasurer()
    Canvas(modifier) {
        val t = open
        val w = minOf(size.width, size.height * 1.3f); val h = w * 0.76f
        val x = (size.width - w) / 2; val y = (size.height - h) / 2 - 2.dp.toPx() * t
        val r = CornerRadius(w * 0.10f)
        val base = wash(color)
        fun tint(alpha: Float, light: Float = 0f) = lerp(base, Color.White, light).copy(alpha = alpha.coerceIn(0f, 1f))
        val tab = Path().apply { addRoundRect(RoundRect(Rect(x, y, x + w * 0.40f, y + h * 0.28f), r)) }
        val body = Path().apply { addRoundRect(RoundRect(Rect(x, y + h * 0.1f, x + w, y + h), r)) }
        val back = Path.combine(PathOperation.Union, tab, body)
        val drop = h * 0.07f * t
        val frontRect = Rect(x, y + h * 0.3f + drop, x + w, y + h)
        val front = Path().apply { addRoundRect(RoundRect(frontRect, r)) }
        clipPath(front, ClipOp.Difference) {           // the back and the sheet only where the glass doesn't cover them
            drawPath(back, tint(0.55f, 0.25f))
            drawPath(back, Reed.ink(0.55f), style = Stroke(maxOf(1.1f, w * 0.010f)))
            if (t > 0.01f) {
                val k = minOf(1f, t * 1.5f)
                val at = Offset(x + w * 0.12f, y + h * 0.32f - h * 0.24f * t); val sz = Size(w * 0.76f, h * 0.42f)
                drawRoundRect(Color(0xFFFFFFFC).copy(alpha = 0.98f * k), at, sz, CornerRadius(w * 0.05f))
                drawRoundRect(Reed.ink(0.6f * k), at, sz, CornerRadius(w * 0.05f), style = Stroke(maxOf(0.9f, w * 0.008f)))
            }
        }
        drawPath(front, Brush.verticalGradient(listOf(tint(0.95f), lerp(base, Color.Black, 0.04f).copy(alpha = 0.85f)), frontRect.top, frontRect.bottom))
        drawPath(front, Reed.ink(0.88f), style = Stroke(maxOf(1.3f, w * 0.012f), cap = StrokeCap.Round, join = StrokeJoin.Round))
        if (emoji.isNotEmpty()) {
            val layout = measurer.measure(emoji, TextStyle(fontSize = (frontRect.height * 0.46f / density / fontScale).sp))
            drawText(layout, topLeft = Offset(frontRect.center.x - layout.size.width / 2f, frontRect.center.y - layout.size.height / 2f))
        }
    }
}

/**
 * A check mark that draws itself in: [progress] goes 0 → 1 when a file is marked done (a soft disc pops,
 * a ring bursts outward, the tick is drawn), and 1 → 0 when the mark is removed (it shrinks and fades).
 */
@Composable
fun CheckMark(progress: Float, appearing: Boolean, modifier: Modifier = Modifier) {
    val ink = onLine()                      // white inside dark glass
    Canvas(modifier.size(34.dp)) {
        val c = center
        val u = size.minDimension / 34f
        val tick = Path().apply { moveTo(c.x - 5.5f * u, c.y + 0.5f * u); lineTo(c.x - 1.5f * u, c.y + 4.5f * u); lineTo(c.x + 6f * u, c.y - 4.5f * u) }
        val stroke = Stroke(2.4f * u, cap = StrokeCap.Round, join = StrokeJoin.Round)
        if (appearing && progress < 1f) {
            val t = progress
            val ring = 1 - (1 - t) * (1 - t) * (1 - t)
            drawCircle(ink.copy(alpha = 0.6f * (1 - ring)), (6 + 11 * ring) * u, c, style = Stroke((0.5f + 2f * (1 - ring)) * u))
            val pop = backOut(minOf(1f, t / 0.5f))
            drawCircle(ink.copy(alpha = 0.24f * (1 - maxOf(0f, (t - 0.55f) / 0.45f))), 10 * pop * u, c)
            val drawn = PathMeasure().apply { setPath(tick, false) }
            val part = Path()
            val f = ((t - 0.06f) / 0.5f).coerceIn(0f, 1f).let { 1 - (1 - it) * (1 - it) * (1 - it) }
            drawn.getSegment(0f, drawn.length * f, part, true)
            val scale = 1 + 0.22f * (1 - minOf(1f, t / 0.7f))
            withTransform({ scale(scale, scale, c) }) { drawPath(part, ink, style = stroke) }
        } else {
            val k = if (appearing) 1f else progress
            withTransform({ scale(0.65f + 0.35f * k, 0.65f + 0.35f * k, c) }) { drawPath(tick, ink.copy(alpha = k), style = stroke) }
        }
    }
}

/** Overshoots a little and settles. */
fun backOut(t: Float, s: Float = 1.9f): Float { val u = t.coerceIn(0f, 1f) - 1; return 1 + u * u * ((s + 1) * u + s) }

private fun lerp(a: Color, b: Color, t: Float) = Color(a.red + (b.red - a.red) * t, a.green + (b.green - a.green) * t, a.blue + (b.blue - a.blue) * t)

/** First-page preview of a file (generated in the background the first time). */
@Composable
fun Thumb(path: String, modifier: Modifier = Modifier) {
    val data = AppData.get(LocalContext.current)
    var bitmap by remember(path) { mutableStateOf<Bitmap?>(null) }
    LaunchedEffect(path) { bitmap = data.thumbnail(path) { bitmap = it } }
    Box(modifier, contentAlignment = Alignment.Center) {
        val b = bitmap
        if (b != null) Image(b.asImageBitmap(), null, Modifier.clip(RoundedCornerShape(3.dp)), contentScale = ContentScale.Fit)
        else Box(Modifier.fillMaxSize(0.8f).clip(RoundedCornerShape(3.dp)).background(Color(0xFFE2DCD0)))
    }
}

@Composable
fun TextPrompt(title: String, initial: String, confirm: String, onDone_: (String?) -> Unit) {
    val onDone = once(onDone_)       // a double tap on the button must not create things twice
    var value by remember { mutableStateOf(TextFieldValue(initial, TextRange(0, initial.length))) }
    val focus = remember { FocusRequester() }
    ReedAlert(
        onDismissRequest = { onDone(null) },
        containerColor = Reed.panelSolid,
        title = { Text(title, style = Reed.heading) },
        text = {
            OutlinedTextField(
                value, { value = it }, singleLine = true, modifier = Modifier.fillMaxWidth().focusRequester(focus),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { if (value.text.isNotBlank()) onDone(value.text.trim()) }),
                colors = fieldColors(),
            )
            LaunchedEffect(Unit) { focus.requestFocus() }
        },
        confirmButton = { TextButton({ if (value.text.isNotBlank()) onDone(value.text.trim()) }) { Text(confirm, color = Reed.accent) } },
        dismissButton = { TextButton({ onDone(null) }) { Text("Cancel", color = Reed.dim) } },
    )
}

@Composable
fun Confirm(title: String, message: String, confirm: String, danger: Boolean = true, onDone_: (Boolean) -> Unit) {
    val onDone = once(onDone_)
    ReedAlert(
        onDismissRequest = { onDone(false) },
        containerColor = Reed.panelSolid,
        title = { Text(title, style = Reed.heading) },
        text = { Text(message, style = Reed.body.copy(color = Reed.dim)) },
        confirmButton = { TextButton({ onDone(true) }) { Text(confirm, color = if (danger) Reed.danger else Reed.accent) } },
        dismissButton = { TextButton({ onDone(false) }) { Text("Cancel", color = Reed.dim) } },
    )
}

@Composable
fun fieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = Reed.accent, unfocusedBorderColor = Reed.border, cursorColor = Reed.accent,
    focusedTextColor = Reed.text, unfocusedTextColor = Reed.text,
)

/** Create or customize a folder: name, colour, emoji — with a live preview. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun FolderDialog(title: String, name: String, color: String, emoji: String, onDone_: (Triple<String, String, String>?) -> Unit) {
    val onDone = once(onDone_)
    var n by remember { mutableStateOf(TextFieldValue(name, TextRange(0, name.length))) }
    var c by remember { mutableStateOf(color) }
    var e by remember { mutableStateOf(emoji) }
    ReedAlert(
        onDismissRequest = { onDone(null) },
        containerColor = Reed.panelSolid,
        title = { Text(title, style = Reed.heading) },
        text = {
            Row(horizontalArrangement = Arrangement.spacedBy(18.dp)) {
                FolderArt(hexColor(c), e, Modifier.size(120.dp, 104.dp))
                Column(Modifier.width(330.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedTextField(n, { n = it }, singleLine = true, placeholder = { Text("Folder name") }, colors = fieldColors(), modifier = Modifier.fillMaxWidth())
                    Text("Colour", style = Reed.small)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Reed.folderColors.forEach { hex ->
                            Box(Modifier.size(30.dp).clip(CircleShape)
                                .border(if (hex == c) 2.dp else 0.dp, Reed.text, CircleShape).padding(4.dp)
                                .clip(CircleShape).background(hexColor(hex)).clickable { c = hex })
                        }
                    }
                    Text("Emoji", style = Reed.small)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(2.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Reed.emojis.forEach { em ->
                            Box(Modifier.size(38.dp).clip(RoundedCornerShape(10.dp))
                                .background(if (em == e) Reed.accent.copy(alpha = 0.24f) else Color.Transparent).clickable { e = em },
                                contentAlignment = Alignment.Center) {
                                Text(em.ifEmpty { "∅" }, fontSize = if (em.isEmpty()) 16.sp else 20.sp, color = Reed.dim, textAlign = TextAlign.Center)
                            }
                        }
                    }
                }
            }
        },
        confirmButton = { TextButton({ if (n.text.isNotBlank()) onDone(Triple(n.text.trim(), c, e)) }) { Text(if (name.isEmpty()) "Create" else "Save", color = Reed.accent) } },
        dismissButton = { TextButton({ onDone(null) }) { Text("Cancel", color = Reed.dim) } },
    )
}

/**
 * reed's dialog. Drop-in for Material's AlertDialog, but the dialog window gets no system dim, blur or
 * animation: on MagicOS those made the whole library vanish into a blur for a moment (a "flash")
 * before the dialog appeared. reed draws its own backdrop instead, in the same frame.
 */
@Composable
fun ReedAlert(
    onDismissRequest: () -> Unit, confirmButton: @Composable () -> Unit, dismissButton: (@Composable () -> Unit)? = null,
    title: @Composable () -> Unit, text: @Composable () -> Unit, containerColor: Color = Reed.menu,
) {
    Dialog(onDismissRequest, DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) { CompositionLocalProvider(LocalReaderGlass provides null) { GlassContent(false) {
        val view = LocalView.current
        SideEffect { (view.parent as? DialogWindowProvider)?.window?.let(::plainWindow) }
        val shown = remember { Animatable(0f) }
        LaunchedEffect(Unit) { shown.animateTo(1f, tween(110)) }
        Box(Modifier.fillMaxSize().graphicsLayer { alpha = shown.value }.background(Reed.ink(0.25f))
            .pointerInput(Unit) { detectTapGestures { onDismissRequest() } }.imePadding().padding(24.dp),
            contentAlignment = Alignment.Center) {
            Column(Modifier.widthIn(min = 280.dp, max = 600.dp).sketch(containerColor, 24.dp)
                .pointerInput(Unit) { detectTapGestures { } }          // taps on the card don't close it
                .padding(start = 24.dp, end = 16.dp, top = 22.dp, bottom = 12.dp)) {
                title()
                Gap(14.dp)
                Box(Modifier.padding(end = 8.dp)) { text() }
                Gap(14.dp)
                Row(Modifier.align(Alignment.End), horizontalArrangement = Arrangement.spacedBy(4.dp)) { dismissButton?.invoke(); confirmButton() }
            }
        }
    } } }
}

private fun plainWindow(w: android.view.Window) {
    w.setLayout(android.view.ViewGroup.LayoutParams.MATCH_PARENT, android.view.ViewGroup.LayoutParams.MATCH_PARENT)
    w.setBackgroundDrawable(android.graphics.drawable.ColorDrawable(android.graphics.Color.TRANSPARENT))
    w.clearFlags(android.view.WindowManager.LayoutParams.FLAG_DIM_BEHIND or android.view.WindowManager.LayoutParams.FLAG_BLUR_BEHIND)
    w.setDimAmount(0f)
    w.setWindowAnimations(0)
    if (android.os.Build.VERSION.SDK_INT >= 31) {
        w.attributes = w.attributes.apply { blurBehindRadius = 0 }
        w.setBackgroundBlurRadius(0)
    }
}

/** Wraps a dialog's result callback so only the first call goes through. */
@Composable
fun <T> once(callback: (T) -> Unit): (T) -> Unit {
    val done = remember { java.util.concurrent.atomic.AtomicBoolean(false) }
    return { v: T -> if (done.compareAndSet(false, true)) callback(v) }
}

@Composable
fun Hint(text: String, modifier: Modifier = Modifier) {
    Box(modifier.fillMaxWidth().height(56.dp).padding(4.dp).clip(RoundedCornerShape(10.dp)).border(1.dp, Reed.border, RoundedCornerShape(10.dp)),
        contentAlignment = Alignment.Center) { Text(text, style = Reed.small) }
}

@Composable
fun Gap(h: Dp) = Spacer(Modifier.height(h))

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
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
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
    selected: Boolean = false, enabled: Boolean = true, tint: Color = Reed.text, size: Dp = 44.dp,
) {
    Box(
        modifier.size(size).clip(RoundedCornerShape(12.dp))
            .background(if (selected) Reed.secondary(0.38f) else Color.Transparent)
            .clickable(enabled = enabled, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(ReedIcons.get(icon), contentDescription, Modifier.size(size * 0.5f), tint = if (enabled) tint else tint.copy(alpha = 0.35f))
    }
}

/** Rounded translucent floating panel, like the overlays in desktop reed: tinted and outlined in the frame colour. */
fun Modifier.panel(shape: RoundedCornerShape = RoundedCornerShape(16.dp)) =
    this.clip(shape).background(Reed.panel).border(2.dp, Reed.frame, shape)

/** A dropdown menu in reed's look: tinted with the frame colour, with a rounded frame-colour outline. */
@Composable
fun ReedMenu(expanded: Boolean, onDismissRequest: () -> Unit, content: @Composable ColumnScope.() -> Unit) =
    DropdownMenu(expanded, onDismissRequest, shape = RoundedCornerShape(12.dp), containerColor = Reed.menu,
        border = BorderStroke(2.dp, Reed.secondary(0.85f)), content = content)

/** The folder artwork: tinted folder with a sheet of paper peeking out and the folder's emoji. */
@Composable
fun FolderArt(color: Color, emoji: String, modifier: Modifier = Modifier, lifted: Boolean = false) {
    Box(modifier, contentAlignment = Alignment.Center) {
        Canvas(Modifier.fillMaxSize()) {
            val w = minOf(size.width, size.height * 1.3f); val h = w * 0.78f
            val x = (size.width - w) / 2; val y = (size.height - h) / 2 + if (lifted) -3.dp.toPx() else 0f
            val r = CornerRadius(w * 0.08f)
            drawRoundRect(Color.Black.copy(alpha = 0.18f), Offset(x - 2, y + h * 0.22f + 6), Size(w + 4, h * 0.8f), r)
            val back = Color(color.red * 0.6f, color.green * 0.6f, color.blue * 0.6f)
            drawRoundRect(back, Offset(x, y), Size(w * 0.42f, h * 0.3f), r)
            drawRoundRect(back, Offset(x, y + h * 0.1f), Size(w, h * 0.9f), r)
            drawRoundRect(Color(0xEBF0F2F8), Offset(x + w * 0.08f, y + h * 0.17f), Size(w * 0.84f, h * 0.5f), CornerRadius(w * 0.05f))
            drawRoundRect(
                Brush.verticalGradient(listOf(lerp(color, Color.White, 0.08f), lerp(color, Color.Black, 0.18f)), y + h * 0.3f, y + h),
                Offset(x, y + h * 0.3f), Size(w, h * 0.7f), r,
            )
        }
        if (emoji.isNotEmpty()) {
            Text(emoji, fontSize = 30.sp, modifier = Modifier.padding(top = 14.dp))
        }
    }
}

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
        else Box(Modifier.fillMaxSize(0.8f).clip(RoundedCornerShape(3.dp)).background(Color(0xFF464A5C)))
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
    Dialog(onDismissRequest, DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        val view = LocalView.current
        SideEffect { (view.parent as? DialogWindowProvider)?.window?.let(::plainWindow) }
        val shown = remember { Animatable(0f) }
        LaunchedEffect(Unit) { shown.animateTo(1f, tween(110)) }
        Box(Modifier.fillMaxSize().graphicsLayer { alpha = shown.value }.background(Color.Black.copy(alpha = 0.45f))
            .pointerInput(Unit) { detectTapGestures { onDismissRequest() } }.imePadding().padding(24.dp),
            contentAlignment = Alignment.Center) {
            Column(Modifier.widthIn(min = 280.dp, max = 600.dp).clip(RoundedCornerShape(24.dp)).background(containerColor)
                .border(2.dp, Reed.frame, RoundedCornerShape(24.dp))
                .pointerInput(Unit) { detectTapGestures { } }          // taps on the card don't close it
                .padding(start = 24.dp, end = 16.dp, top = 22.dp, bottom = 12.dp)) {
                title()
                Gap(14.dp)
                Box(Modifier.padding(end = 8.dp)) { text() }
                Gap(14.dp)
                Row(Modifier.align(Alignment.End), horizontalArrangement = Arrangement.spacedBy(4.dp)) { dismissButton?.invoke(); confirmButton() }
            }
        }
    }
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
    Box(modifier.fillMaxWidth().height(56.dp).padding(4.dp).clip(RoundedCornerShape(10.dp)).border(1.dp, Color(0x33FFFFFF), RoundedCornerShape(10.dp)),
        contentAlignment = Alignment.Center) { Text(text, style = Reed.small) }
}

@Composable
fun Gap(h: Dp) = Spacer(Modifier.height(h))

package app.reed.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDefaults
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.zIndex
import app.reed.data.AppData
import app.reed.data.Planner
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.Locale

/**
 * Deadlines (in the library: closest first, with how many days are left) or this folder's to-do list
 * (inside a folder: drag the handle to reorder). Finished ones stay reachable under "Completed".
 */
@Composable
fun PlannerPanel(data: AppData, folderId: String?, modifier: Modifier = Modifier) {
    val planner = data.planner
    planner.revision                                       // redraw on every change
    var showingDone by remember(folderId) { mutableStateOf(false) }
    var adding by remember(folderId) { mutableStateOf(false) }
    var editing by remember { mutableStateOf<Planner.Deadline?>(null) }
    var renaming by remember { mutableStateOf<Planner.Todo?>(null) }
    val folder = folderId?.let { data.store.folder(it) }
    val deadlines = folderId == null
    val nDone = if (deadlines) planner.deadlines(true).size else planner.todos(folderId!!, true).size

    val (glassAt, glassDark) = rememberOnDark(data)      // white inside, over a dark picture
    Column(modifier.sketch(Reed.card, 18.dp, seed = 3, glass = true).then(glassAt).padding(12.dp)) { GlassContent(glassDark) {
        val (rowAt, rowDark) = rememberOnDark(data)      // white or ink, from the picture right behind it
        Row(Modifier.then(rowAt), verticalAlignment = Alignment.CenterVertically) { GlassContent(rowDark) {
            Column(Modifier.weight(1f)) {
                Text(if (showingDone) (if (deadlines) "Completed deadlines" else "Completed to-dos") else (if (deadlines) "Deadlines" else "To-do"),
                    style = Reed.heading.copy(color = onLine()))
                Text(if (deadlines) (if (showingDone) "" else "Closest first") else folder?.name.orEmpty(), style = Reed.small)
            }
            if (!showingDone && deadlines) IconBtn("plus", "Add a deadline", { adding = !adding }, size = 38.dp)
        }}
        Spacer(Modifier.height(6.dp))
        if (adding && deadlines && !showingDone) DeadlineAdder(onAdd = { t, d -> planner.addDeadline(t, d); adding = false }, onCancel = { adding = false })
        Box(Modifier.weight(1f).fillMaxWidth()) {
            if (deadlines) {
                val list = planner.deadlines(showingDone)
                if (list.isEmpty()) EmptyNote(if (showingDone) "Nothing completed yet." else "No deadlines yet.\nAdd one with + above.")
                Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
                    list.forEach { d -> androidx.compose.runtime.key(d.id) { DeadlineRow(planner, d, onEdit = { editing = d }) } }
                }
            } else {
                TodoList(planner, folderId!!, showingDone, onRename = { renaming = it })
            }
        }
        if (!deadlines && !showingDone) TodoAdder { planner.addTodo(folderId!!, it) }
        if (showingDone || nDone > 0) Text(if (showingDone) "← Back" else "Completed ($nDone)", style = Reed.small,
            modifier = Modifier.padding(top = 6.dp).clip(RoundedCornerShape(8.dp)).clickable { showingDone = !showingDone }.padding(horizontal = 8.dp, vertical = 6.dp))
    }}
    editing?.let { d ->
        DeadlineDialog(d.title, LocalDate.parse(d.date)) { r -> editing = null; r?.let { planner.updateDeadline(d.id, it.first, it.second) } }
    }
    renaming?.let { t ->
        TextPrompt("Rename to-do", t.text, "Rename") { r -> renaming = null; if (!r.isNullOrBlank()) planner.renameTodo(folderId!!, t.id, r.trim()) }
    }
}

@Composable
private fun EmptyNote(text: String) {
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { Text(text, style = Reed.small, textAlign = androidx.compose.ui.text.style.TextAlign.Center) }
}

/** The ring you tap to finish one: the tick draws itself in, then the item moves away. */
@Composable
private fun Ring(done: Boolean, onToggled: (Boolean) -> Unit) {
    val tick = remember { Animatable(if (done) 1f else 0f) }
    var appearing by remember { mutableStateOf(!done) }
    val scope = rememberCoroutineScope()
    Box(Modifier.size(40.dp).clip(CircleShape).clickable {
        scope.launch {
            if (!done) { appearing = true; tick.animateTo(1f, tween(620, easing = LinearEasing)); onToggled(true) }
            else { appearing = false; tick.animateTo(0f, tween(240)); onToggled(false) }
        }
    }, contentAlignment = Alignment.Center) {
        val ring = onLine(if (tick.value > 0f) 0.3f else 0.6f)
        if (tick.value < 1f || !done) androidx.compose.foundation.Canvas(Modifier.size(16.dp)) {
            drawCircle(ring, style = androidx.compose.ui.graphics.drawscope.Stroke(1.5.dp.toPx()))
        }
        if (tick.value > 0f) CheckMark(tick.value, appearing)
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun DeadlineRow(planner: Planner, d: Planner.Deadline, onEdit: () -> Unit) {
    var menu by remember { mutableStateOf(false) }
    val (label, urgency) = if (d.done) "done" to "later" else Planner.daysLeft(d.date)
    Box {
        val (rowAt, rowDark) = rememberOnDark(AppData.get(androidx.compose.ui.platform.LocalContext.current))      // white or ink, from the picture right behind this row
        Row(Modifier.fillMaxWidth().height(56.dp).then(rowAt).clip(RoundedCornerShape(10.dp)).combinedClickable(onClick = onEdit, onLongClick = { menu = true }),
            verticalAlignment = Alignment.CenterVertically) { GlassContent(rowDark) {
            Ring(d.done) { planner.setDone(d.id, it) }
            Column(Modifier.weight(1f)) {
                Text(d.title, style = Reed.body.copy(color = if (d.done) onInkDim() else onInk(), textDecoration = if (d.done) TextDecoration.LineThrough else null),
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(runCatching { LocalDate.parse(d.date).format(DateTimeFormatter.ofPattern("EEE d MMM", Locale.getDefault())) }.getOrDefault(d.date), style = Reed.small)
            }
            val (fg, bg) = when (urgency) {
                "late" -> Reed.danger to Reed.danger.copy(alpha = 0.22f)
                "soon" -> onLine() to onLine(0.3f)
                "week" -> onLine() to onLine(0.14f)
                else -> onInkDim() to Color.Transparent
            }
            Text(label, style = Reed.small.copy(color = if (urgency == "later") onInkDim() else fg,
                fontWeight = if (urgency == "late" || urgency == "soon") FontWeight.Bold else FontWeight.Normal),
                modifier = Modifier.padding(end = 4.dp).clip(RoundedCornerShape(12.dp)).background(bg).padding(horizontal = 10.dp, vertical = 4.dp))
        }}
        ReedMenu(menu, { menu = false }) {
            DropdownMenuItem({ Text("Edit…", color = onInk()) }, { menu = false; onEdit() })
            DropdownMenuItem({ Text(if (d.done) "Mark as not done" else "Mark as done", color = onInk()) }, { menu = false; planner.setDone(d.id, !d.done) })
            DropdownMenuItem({ Text("Delete", color = Reed.danger) }, { menu = false; planner.delete(d.id) })
        }
    }
}

/** The folder's to-dos; the handle on the right drags one up or down. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun TodoList(planner: Planner, fid: String, showingDone: Boolean, onRename: (Planner.Todo) -> Unit) {
    val list = planner.todos(fid, showingDone)
    if (list.isEmpty()) { EmptyNote(if (showingDone) "Nothing completed yet." else "Nothing to do here yet.\nAdd one below."); return }
    val rowH = with(LocalDensity.current) { 50.dp.toPx() }
    var dragging by remember { mutableStateOf<String?>(null) }
    var dragOffset by remember { mutableFloatStateOf(0f) }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        list.forEach { t ->
            androidx.compose.runtime.key(t.id) {
                var menu by remember { mutableStateOf(false) }
                val lifted = dragging == t.id
                Box(Modifier.zIndex(if (lifted) 1f else 0f).graphicsLayer {
                    translationY = if (lifted) dragOffset else 0f
                    scaleX = if (lifted) 1.02f else 1f; scaleY = scaleX
                }) {
                    val (rowAt, rowDark) = rememberOnDark(AppData.get(androidx.compose.ui.platform.LocalContext.current))      // white or ink, from the picture right behind this row
                    Row(Modifier.fillMaxWidth().height(50.dp).then(rowAt).clip(RoundedCornerShape(10.dp))
                        .background(if (lifted) onLine(0.22f) else Color.Transparent)
                        .combinedClickable(onClick = { if (!showingDone) onRename(t) }, onLongClick = { menu = true }),
                        verticalAlignment = Alignment.CenterVertically) { GlassContent(rowDark) {
                        Ring(t.done) { planner.setDone(t.id, it, fid) }
                        Text(t.text, style = Reed.body.copy(color = if (t.done) onInkDim() else onInk(), textDecoration = if (t.done) TextDecoration.LineThrough else null),
                            maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                        if (!showingDone) Box(Modifier.size(40.dp).pointerInput(t.id) {
                            detectDragGestures(
                                onDragStart = { dragging = t.id; dragOffset = 0f },
                                onDragEnd = { dragging = null; dragOffset = 0f; planner.save() },
                                onDragCancel = { dragging = null; dragOffset = 0f; planner.save() },
                            ) { change, drag ->
                                change.consume()
                                dragOffset += drag.y
                                val open = planner.todos(fid, false)
                                val i = open.indexOfFirst { it.id == t.id }
                                if (dragOffset > rowH / 2 && i < open.size - 1) { planner.moveTodo(fid, i, i + 1); dragOffset -= rowH }
                                else if (dragOffset < -rowH / 2 && i > 0) { planner.moveTodo(fid, i, i - 1); dragOffset += rowH }
                            }
                        }, contentAlignment = Alignment.Center) {
                            Icon(ReedIcons.get("drag"), "Drag to reorder", Modifier.size(20.dp), tint = onInkDim())
                        }
                    }}
                    ReedMenu(menu, { menu = false }) {
                        if (!showingDone) DropdownMenuItem({ Text("Rename…", color = onInk()) }, { menu = false; onRename(t) })
                        DropdownMenuItem({ Text(if (t.done) "Mark as not done" else "Mark as done", color = onInk()) }, { menu = false; planner.setDone(t.id, !t.done, fid) })
                        DropdownMenuItem({ Text("Delete", color = Reed.danger) }, { menu = false; planner.delete(t.id, fid) })
                    }
                }
            }
        }
    }
}

@Composable
private fun InlineField(value: String, onChange: (String) -> Unit, placeholder: String, onDone: () -> Unit, modifier: Modifier = Modifier) {
    BasicTextField(value, onChange, singleLine = true, textStyle = Reed.body, cursorBrush = SolidColor(onLine()),
        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done), keyboardActions = KeyboardActions(onDone = { onDone() }),
        decorationBox = { inner -> Box(Modifier.padding(horizontal = 12.dp, vertical = 10.dp)) { if (value.isEmpty()) Text(placeholder, style = Reed.body.copy(color = onInkDim())); inner() } },
        modifier = modifier.clip(RoundedCornerShape(10.dp)).background(Reed.wash).border(1.dp, onLine(0.4f), RoundedCornerShape(10.dp)))
}

@Composable
private fun TodoAdder(onAdd: (String) -> Unit) {
    var text by remember { mutableStateOf("") }
    InlineField(text, { text = it }, "Add a to-do…", { if (text.isNotBlank()) { onAdd(text.trim()); text = "" } }, Modifier.fillMaxWidth().padding(top = 6.dp))
}

@Composable
private fun DeadlineAdder(onAdd: (String, LocalDate) -> Unit, onCancel: () -> Unit) {
    var text by remember { mutableStateOf("") }
    var date by remember { mutableStateOf(LocalDate.now().plusDays(7)) }
    var picking by remember { mutableStateOf(false) }
    Row(Modifier.padding(bottom = 8.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        InlineField(text, { text = it }, "What's due?", { if (text.isNotBlank()) onAdd(text.trim(), date) }, Modifier.weight(1f))
        Text(date.format(DateTimeFormatter.ofPattern("d MMM", Locale.getDefault())), style = Reed.body,
            modifier = Modifier.clip(RoundedCornerShape(10.dp)).background(onLine(0.2f)).clickable { picking = true }.padding(horizontal = 12.dp, vertical = 10.dp))
        IconBtn("check", "Add", { if (text.isNotBlank()) onAdd(text.trim(), date) else onCancel() }, size = 40.dp)
    }
    if (picking) DatePick(date) { d -> picking = false; d?.let { date = it } }
}

/** reed's own date picker window (no system dialog: on MagicOS those flash). */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DatePick(initial: LocalDate, onDone: (LocalDate?) -> Unit) {
    val state = rememberDatePickerState(initialSelectedDateMillis = initial.atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli())
    ReedAlert(onDismissRequest = { onDone(null) },
        confirmButton = { TextButton({ onDone(state.selectedDateMillis?.let { Instant.ofEpochMilli(it).atZone(ZoneOffset.UTC).toLocalDate() }) }) { Text("OK", color = onInk()) } },
        dismissButton = { TextButton({ onDone(null) }) { Text("Cancel", color = onInkDim()) } },
        title = { },
        text = {
            DatePicker(state, title = null, headline = null, showModeToggle = false,
                colors = DatePickerDefaults.colors(containerColor = Color.Transparent, selectedDayContainerColor = onLine(),
                    selectedDayContentColor = Reed.sheet, todayDateBorderColor = onLine(), todayContentColor = onLine(),
                    dayContentColor = onInk(), weekdayContentColor = onInkDim(), navigationContentColor = onInk(),
                    subheadContentColor = onInkDim(), yearContentColor = onInk(), selectedYearContainerColor = onLine()))
        })
}

@Composable
private fun DeadlineDialog(title: String, date: LocalDate, onDone: (Pair<String, LocalDate>?) -> Unit) {
    var text by remember { mutableStateOf(title) }
    var d by remember { mutableStateOf(date) }
    var picking by remember { mutableStateOf(false) }
    ReedAlert(onDismissRequest = { onDone(null) },
        confirmButton = { TextButton({ if (text.isNotBlank()) onDone(text.trim() to d) }) { Text("Save", color = onInk()) } },
        dismissButton = { TextButton({ onDone(null) }) { Text("Cancel", color = onInkDim()) } },
        title = { Text("Deadline", style = Reed.heading) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("What's due", style = Reed.small)
                InlineField(text, { text = it }, "What's due?", {}, Modifier.fillMaxWidth())
                Text("When", style = Reed.small)
                Text(d.format(DateTimeFormatter.ofPattern("EEEE d MMMM yyyy", Locale.getDefault())), style = Reed.body,
                    modifier = Modifier.clip(RoundedCornerShape(10.dp)).background(onLine(0.2f)).clickable { picking = true }.padding(horizontal = 12.dp, vertical = 10.dp))
            }
        })
    if (picking) DatePick(d) { r -> picking = false; r?.let { d = it } }
}

package app.reed.ui

import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.scrollBy
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.runtime.key
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.tween
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.animateFloat
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.foundation.layout.widthIn
import androidx.compose.ui.graphics.graphicsLayer
import android.content.Intent
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.reed.data.AppData
import app.reed.data.Formats
import app.reed.data.LibraryStore
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.io.File

private const val EDGE_DP = 36f           // dragging this close to an edge of the board (or a column) scrolls it…
private const val EDGE_SPEED_DP = 9f      // …this many dp per frame right at the edge (much less further in)

private sealed class LibDialog {
    object NewFolder : LibDialog()
    class Customize(val id: String) : LibDialog()
    class DeleteFolder(val id: String) : LibDialog()
    class Rename(val path: String) : LibDialog()
    class DeleteFile(val folder: String, val path: String) : LibDialog()
    class Missing(val folder: String, val path: String) : LibDialog()
    class NewGroup(val column: Int) : LibDialog()
    class RenameGroup(val column: Int, val group: Int, val title: String) : LibDialog()
    class DeleteGroup(val column: Int, val group: Int) : LibDialog()
    class RenameColumn(val column: Int, val title: String) : LibDialog()
    class DeleteColumn(val column: Int) : LibDialog()
    object Help : LibDialog()
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LibraryScreen(data: AppData, drag: DragController, onOpen: (String) -> Unit) {
    val store = data.store
    val rev by store.revision.collectAsState()
    val recents by data.recents.collectAsState()
    val progressRev by data.progressRevision.collectAsState()
    var folderId by rememberSaveable { mutableStateOf(data.prefs.getString("open_folder", null)?.takeIf { store.folder(it) != null }) }
    var search by rememberSaveable { mutableStateOf("") }
    var dialog by remember { mutableStateOf<LibDialog?>(null) }
    var showRecents by remember { mutableStateOf(false) }
    var showPlanner by remember { mutableStateOf(false) }
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    fun toast(msg: String) = Toast.makeText(context, msg, Toast.LENGTH_SHORT).show()
    fun openFolder(id: String?) { folderId = id; search = ""; data.prefs.edit().putString("open_folder", id).apply() }

    val pickFiles = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris: List<Uri> ->
        val id = folderId ?: return@rememberLauncherForActivityResult
        if (uris.isNotEmpty()) scope.launch {
            val n = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { data.importInto(id, uris) }
            if (n < uris.size) toast("${uris.size - n} file(s) skipped — not a supported type")
        }
    }
    val pickTree = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri: Uri? ->
        if (uri != null) scope.launch {
            val id = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { data.importTree(uri) }
            if (id != null) openFolder(id)
        }
    }
    val pickOne = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        if (uri != null) scope.launch {
            val path = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { data.openFromOtherApp(uri) }
            if (path != null) onOpen(path) else toast("That file type isn't supported")
        }
    }

    BackHandler(enabled = folderId != null || search.isNotEmpty()) { if (search.isNotEmpty()) search = "" else openFolder(null) }
    LaunchedEffect(Unit) { store.sync() }

    val folder = store.folder(folderId).also { rev.hashCode(); progressRev.hashCode() }
    if (folderId != null && folder == null) folderId = null

    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 760.dp
        Row(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing).padding(start = 8.dp, end = 12.dp, top = 12.dp, bottom = 8.dp)) {
            Column(Modifier.weight(1f).fillMaxHeight()) {
                Header(folder, search, { search = it }, wide,
                    onBack = { openFolder(null) },
                    onNewFolder = { dialog = LibDialog.NewFolder },
                    onImportFolder = { pickTree.launch(null) },
                    onAddFiles = { pickFiles.launch(Formats.MIME_TYPES) },
                    onNewGroup = { dialog = LibDialog.NewGroup(0) },
                    onNewColumn = { folder?.let { store.addColumn(it.id) } },
                    onCustomize = { folder?.let { dialog = LibDialog.Customize(it.id) } },
                    onHelp = { dialog = LibDialog.Help },
                    onRecents = { showRecents = true }, onPlanner = { showPlanner = true }, data = data)
                Gap(10.dp)
                if (folder == null && search.isBlank()) SafeHomeCard(data)
                when {
                    folder != null -> Board(data, folder, drag, onOpen, { dialog = it })
                    search.isNotBlank() -> SearchResults(data, search, onOpen, { openFolder(it) })
                    else -> Home(data, drag, onOpenFolder = { openFolder(it) }, onDialog = { dialog = it })
                }
            }
            if (wide) {
                Spacer(Modifier.width(12.dp))
                // the right side: deadlines / this folder's to-dos above, recently opened below
                Column(Modifier.width(310.dp).fillMaxHeight()) {
                    PlannerPanel(data, folder?.id, Modifier.weight(1f).fillMaxWidth())
                    Spacer(Modifier.height(12.dp))
                    RecentPanel(data, recents, drag, onOpen, { pickOne.launch(Formats.MIME_TYPES) }, Modifier.weight(1f).fillMaxWidth())
                }
            }
        }
        if (!wide && showPlanner) {
            ModalBottomSheet(onDismissRequest = { showPlanner = false }, containerColor = Reed.menu) {
                PlannerPanel(data, folder?.id, Modifier.fillMaxWidth().height(560.dp).padding(horizontal = 12.dp))
            }
        }
        if (!wide && showRecents) {
            ModalBottomSheet(onDismissRequest = { showRecents = false }, containerColor = Reed.menu) {
                RecentPanel(data, recents, drag, { showRecents = false; onOpen(it) }, { pickOne.launch(Formats.MIME_TYPES) },
                    Modifier.fillMaxWidth().height(520.dp).padding(horizontal = 12.dp))
            }
        }
    }

    // changes made here go to the home server a few seconds later
    val firstRev = remember { rev }
    val firstProgress = remember { progressRev }
    val planRev = data.planner.revision
    val firstPlan = remember { planRev }
    LaunchedEffect(rev, progressRev, planRev) {
        if (rev != firstRev || progressRev != firstProgress || planRev != firstPlan) data.sync.libraryChanged()   // (deadlines and to-dos too)
    }
    data.sync.question?.let { SyncQuestion(it) }

    // moving the library to Documents/reed
    data.moving?.let { (done, all) ->
        ReedAlert(onDismissRequest = {}, confirmButton = {}, title = { Text("Keeping your library safe", style = Reed.heading) }, text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("Moving your files, notes and reading positions to Documents/reed… $done of $all", style = Reed.body)
                androidx.compose.material3.LinearProgressIndicator({ if (all == 0) 1f else done / all.toFloat() }, Modifier.fillMaxWidth(),
                    color = Reed.ink, trackColor = Reed.ink(0.2f))
            }
        })
    }
    data.moveError?.let { msg -> Confirm("Library not moved", msg, "OK", danger = false) { data.moveError = null } }

    // home: drops go into folder cards or reorder folders; inside a folder the Board installs its own handler
    if (folder == null) HomeDropHandling(data, drag)

    when (val d = dialog) {
        null -> {}
        LibDialog.NewFolder -> FolderDialog("New folder", "", Reed.folderColors[store.folders.size % Reed.folderColors.size], "") { r ->
            dialog = null; r?.let { store.addFolder(it.first, it.second, it.third) }
        }
        is LibDialog.Customize -> store.folder(d.id)?.let { f ->
            FolderDialog("Customize folder", f.name, f.color, f.emoji) { r -> dialog = null; r?.let { store.updateFolder(f.id, it.first, it.second, it.third) } }
        }
        is LibDialog.DeleteFolder -> store.folder(d.id)?.let { f ->
            val n = store.files(f).size
            Confirm("Delete folder", "Delete “${f.name}”" + (if (n > 0) " and its $n file${if (n == 1) "" else "s"}?" else "?") +
                "\n\nThis can't be undone.", "Delete") { ok -> dialog = null; if (ok) { store.deleteFolder(f.id); data.planner.forgetFolder(f.id); if (folderId == f.id) openFolder(null) } }
        }
        is LibDialog.Rename -> TextPrompt("Rename file", Formats.displayName(d.path), "Rename") { name ->
            dialog = null
            if (name != null && data.renameFile(d.path, name) == null) toast("Couldn't rename — a file with that name may already exist")
        }
        is LibDialog.DeleteFile -> Confirm("Delete file", "Delete “${Formats.displayName(d.path)}”?\n\nThis can't be undone.", "Delete") { ok ->
            dialog = null; if (ok) store.deleteFile(d.folder, d.path)
        }
        is LibDialog.Missing -> Confirm("File not found", "“${Formats.displayName(d.path)}” isn't there any more. Remove it from this folder?", "Remove") { ok ->
            dialog = null; if (ok) store.forgetFile(d.folder, d.path)
        }
        is LibDialog.NewGroup -> TextPrompt("New group", "", "Create") { t -> dialog = null; if (t != null && folder != null) store.addGroup(folder.id, d.column, t) }
        is LibDialog.RenameGroup -> TextPrompt("Rename group", d.title, "Rename") { t -> dialog = null; if (t != null && folder != null) store.renameGroup(folder.id, d.column, d.group, t) }
        is LibDialog.DeleteGroup -> folder?.columns?.getOrNull(d.column)?.groups?.getOrNull(d.group)?.let { g ->
            Confirm("Delete group", "Delete the group “${g.title}”" + (if (g.items.isNotEmpty()) " and its ${g.items.size} file${if (g.items.size == 1) "" else "s"}?" else "?"), "Delete") { ok ->
                dialog = null; if (ok) store.deleteGroup(folder.id, d.column, d.group)
            }
        }
        is LibDialog.RenameColumn -> TextPrompt("Rename column", d.title, "Rename") { t -> dialog = null; if (t != null && folder != null) store.renameColumn(folder.id, d.column, t) }
        is LibDialog.DeleteColumn -> folder?.columns?.getOrNull(d.column)?.let { c ->
            val n = c.groups.sumOf { it.items.size }
            Confirm("Delete column", "Delete “${c.title.ifEmpty { "Column ${d.column + 1}" }}”" + (if (n > 0) " and its $n file${if (n == 1) "" else "s"}?" else "?"), "Delete") { ok ->
                dialog = null; if (ok) store.deleteColumn(folder.id, d.column)
            }
        }
        LibDialog.Help -> HelpDialog { dialog = null }
    }
}

// ====================================================================== header

@Composable
private fun Header(
    folder: LibraryStore.Folder?, search: String, onSearch: (String) -> Unit, wide: Boolean,
    onBack: () -> Unit, onNewFolder: () -> Unit, onImportFolder: () -> Unit, onAddFiles: () -> Unit,
    onNewGroup: () -> Unit, onNewColumn: () -> Unit, onCustomize: () -> Unit, onHelp: () -> Unit, onRecents: () -> Unit, onPlanner: () -> Unit,
    data: AppData,
) {
    var settings by remember { mutableStateOf(false) }
    val context = LocalContext.current
    val pickPicture = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri: Uri? ->
        if (uri != null && !data.setBackground(uri)) Toast.makeText(context, "That file couldn't be opened as a picture", Toast.LENGTH_SHORT).show()
    }
    var syncDialog by remember { mutableStateOf(false) }
    if (syncDialog) SyncDialog(data) { syncDialog = false }
    Row(Modifier.fillMaxWidth().height(56.dp), verticalAlignment = Alignment.CenterVertically) {
        if (folder != null) {
            OnPicture(data) { IconBtn("back", "All folders", onBack) }
            if (folder.emoji.isNotEmpty()) Text(folder.emoji, fontSize = 26.sp, modifier = Modifier.padding(start = 4.dp, end = 6.dp))
            val (measure, dark) = rememberOnDark(data)            // white over a dark background picture
            Text(folder.name, style = Reed.title.copy(color = if (dark) Reed.onDark else Reed.text), maxLines = 1, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f, fill = false).then(measure).clickable(onClick = onCustomize).padding(start = if (folder.emoji.isEmpty()) 6.dp else 0.dp))
            Spacer(Modifier.weight(1f))
            if (wide) {
                OnPicture(data) { IconBtn("file", "Add files", onAddFiles) }
                OnPicture(data) { IconBtn("group-plus", "New group", onNewGroup) }
                OnPicture(data) { IconBtn("columns", "New column", onNewColumn) }
                OnPicture(data) { IconBtn("edit", "Customize folder", onCustomize) }
            } else {
                // phones: keep the folder name readable, folder actions go in one menu
                var more by remember { mutableStateOf(false) }
                Box {
                    OnPicture(data) { IconBtn("more", "Folder actions", { more = true }) }
                    ReedMenu(more, { more = false }) {
                        DropdownMenuItem({ Text("Add files…", color = onInk()) }, { more = false; onAddFiles() })
                        DropdownMenuItem({ Text("New group…", color = onInk()) }, { more = false; onNewGroup() })
                        DropdownMenuItem({ Text("New column", color = onInk()) }, { more = false; onNewColumn() })
                        DropdownMenuItem({ Text("Customize folder…", color = onInk()) }, { more = false; onCustomize() })
                    }
                }
            }
        } else {
            val (measure, dark) = rememberOnDark(data)            // white over a dark background picture
            Text("Library", style = Reed.title.copy(color = if (dark) Reed.onDark else Reed.text), modifier = Modifier.padding(start = 16.dp).then(measure))
            Spacer(Modifier.weight(1f))
            OnPicture(data) { SearchField(search, onSearch, Modifier.width(if (wide) 280.dp else 180.dp)) }
            Spacer(Modifier.width(6.dp))
            OnPicture(data) { IconBtn("folder-plus", "New folder", onNewFolder) }
            OnPicture(data) { IconBtn("import", "Import a folder", onImportFolder) }
        }
        if (data.sync.loggedIn) OnPicture(data) { SyncButton(data) { syncDialog = true } }      // tap: sync now · hold: the sync window
        if (!wide) OnPicture(data) { IconBtn("checklist", if (folder == null) "Deadlines" else "To-do", onPlanner) }
        if (!wide) OnPicture(data) { IconBtn("clock", "Recently opened", onRecents) }
        Box {
            OnPicture(data) { IconBtn("sliders", "Settings", { settings = true }) }
            ReedMenu(settings, { settings = false }) {
                SettingSwitch("Animate opening files", data, "animations", true)
                HorizontalDivider(color = onLine(0.2f))
                DropdownMenuItem({ Text("Background picture…", color = onInk()) }, { settings = false; pickPicture.launch("image/*") })
                if (data.background != null)
                    DropdownMenuItem({ Text("No picture (plain paper)", color = onInk()) }, { settings = false; data.setBackground(null) })
                // how see-through bars, panels, columns and menus are
                Text("Panel transparency", style = Reed.small, modifier = Modifier.padding(start = 16.dp, top = 6.dp))
                Slider(1f - Reed.panelOpacity, { Reed.panelOpacity = 1f - it; data.setFloat("panel_transparency", it) }, valueRange = 0f..0.7f,
                    modifier = Modifier.width(240.dp).padding(horizontal = 12.dp),
                    colors = SliderDefaults.colors(thumbColor = onLine(), activeTrackColor = onLine(), inactiveTrackColor = onLine(0.25f)))
                HorizontalDivider(color = onLine(0.2f), modifier = Modifier.padding(top = 4.dp))
                DropdownMenuItem({ Text("Sync…", color = onInk()) }, { settings = false; syncDialog = true })
                DropdownMenuItem({ Text("Gestures & pen", color = onInk()) }, { settings = false; onHelp() })
            }
        }
    }
}

// ====================================================================== syncing (through the home server)

/** In the header once logged in: shows the sync state and turns while syncing; a tap syncs now (saying how it went), holding it opens the sync window. */
@Composable
private fun SyncButton(data: AppData, onLongClick: () -> Unit) {
    val s = data.sync
    val context = LocalContext.current
    var tapped by remember { mutableStateOf(false) }
    LaunchedEffect(s.state) {
        if (!tapped || s.state == app.reed.sync.SyncManager.State.SYNCING) return@LaunchedEffect
        tapped = false
        val ok = s.state == app.reed.sync.SyncManager.State.OK
        Toast.makeText(context, if (ok) "Synced" else s.message.ifEmpty { "Couldn't sync" }, if (ok) Toast.LENGTH_SHORT else Toast.LENGTH_LONG).show()
    }
    val spin by androidx.compose.animation.core.rememberInfiniteTransition(label = "sync").animateFloat(0f, 360f,
        androidx.compose.animation.core.infiniteRepeatable(androidx.compose.animation.core.tween(1100, easing = androidx.compose.animation.core.LinearEasing)), label = "spin")
    val tint = when (s.state) {
        app.reed.sync.SyncManager.State.SYNCING -> Reed.ink
        app.reed.sync.SyncManager.State.ERROR -> Reed.danger
        else -> onInkDim()
    }
    IconBtn("sync", s.message.ifEmpty { "Sync" }, {
        if (s.state != app.reed.sync.SyncManager.State.SYNCING) { tapped = true; s.syncNow() }
    }, tint = tint, onLongClick = onLongClick,
        modifier = Modifier.graphicsLayer { rotationZ = if (s.state == app.reed.sync.SyncManager.State.SYNCING) spin else 0f })
}

private fun ago(t: Long): String {
    if (t == 0L) return "not yet"
    val m = (System.currentTimeMillis() - t) / 60000
    return when { m < 1 -> "just now"; m < 60 -> "$m min ago"; m < 48 * 60 -> "${m / 60} h ago"; else -> "${m / 1440} days ago" }
}

/** Log in to reed's sync server on the home network (the first device creates the account), or see how syncing is going. */
@Composable
private fun SyncDialog(data: AppData, onClose: () -> Unit) {
    val s = data.sync
    var found by remember { mutableStateOf<List<app.reed.sync.SyncManager.Found>?>(null) }
    var pick by remember { mutableStateOf<app.reed.sync.SyncManager.Found?>(null) }
    var manual by remember { mutableStateOf(false) }
    var address by remember { mutableStateOf("") }
    var name by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var again by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var askLogout by remember { mutableStateOf(false) }
    LaunchedEffect(s.loggedIn) { if (!s.loggedIn) s.discover { found = it; if (pick == null) pick = it.firstOrNull() } }
    val creating = pick?.account == false
    val ready = pick != null && name.isNotBlank() && password.isNotEmpty() && !busy
    ReedAlert(onDismissRequest = onClose,
        confirmButton = {
            if (s.loggedIn) androidx.compose.material3.TextButton({ s.syncNow() }, enabled = s.state != app.reed.sync.SyncManager.State.SYNCING) {
                Text("Sync now", color = Reed.text) }
            else if (manual && pick == null) androidx.compose.material3.TextButton({
                busy = true; error = null
                s.probe(address) { f -> busy = false; if (f == null) error = "No reed server answers at ${address.trim()}." else pick = f }
            }, enabled = address.isNotBlank() && !busy) { Text("Connect", color = if (address.isNotBlank()) Reed.text else Reed.dim) }
            else if (pick != null) androidx.compose.material3.TextButton({
                if (creating && password != again) { error = "The two passwords aren't the same."; return@TextButton }
                busy = true; error = null
                s.login(pick!!, name, password) { e -> busy = false; error = e }
            }, enabled = ready) {
                Text(if (busy) "Logging in…" else if (creating) "Create account" else "Log in", color = if (ready) Reed.text else Reed.dim) }
        },
        dismissButton = {
            Row {
                if (s.loggedIn) androidx.compose.material3.TextButton({ askLogout = true }) { Text("Log out", color = Reed.dim) }
                androidx.compose.material3.TextButton(onClose) { Text("Close", color = Reed.dim) }
            }
        },
        title = { Text("Sync", style = Reed.heading) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.widthIn(max = 460.dp)) {
                if (s.loggedIn) {
                    Text("Logged in to ${s.serverName ?: "your home server"} as ${s.user ?: "you"}. Books, folders and groups, reading positions, " +
                         "check marks and the planner sync through it by themselves — your computer gets them even when this tablet is off. " +
                         "Pen notes and highlights stay on this tablet.", style = Reed.body)
                    Text(when (s.state) {
                        app.reed.sync.SyncManager.State.SYNCING -> "Syncing…"
                        else -> (s.message.ifEmpty { "Waiting for the next sync" }) + " · last synced ${ago(s.lastSync)}"
                    }, style = Reed.small.copy(color = if (s.state == app.reed.sync.SyncManager.State.ERROR) Reed.danger else Reed.dim))
                } else {
                    val p = pick
                    when {
                        p != null -> Text("Server: ${p.name} (${p.host}). " + if (p.account) "Log in with your name and password."
                            else "It has no account yet — choose a name and a password. You'll log in with them on your other devices.", style = Reed.body)
                        found == null && !manual -> Text("Looking for your home server on this Wi-Fi…", style = Reed.small)
                        !manual -> Text("No server found. Is it on, and is this tablet on the home Wi-Fi?", style = Reed.small)
                    }
                    if (p == null && !manual) Text("Type its address instead", style = Reed.small.copy(color = Reed.ink),
                        modifier = Modifier.clip(RoundedCornerShape(6.dp)).clickable { manual = true }.padding(4.dp))
                    if (p == null && manual) LabeledField("Server's address (e.g. 192.168.10.69)", address, { address = it }, KeyboardType.Uri)
                    if (p != null) {
                        LabeledField("Name", name, { name = it }, KeyboardType.Text)
                        LabeledField("Password", password, { password = it }, KeyboardType.Password, secret = true)
                        if (creating) LabeledField("Password again", again, { again = it }, KeyboardType.Password, secret = true)
                    }
                    error?.let { Text(it, style = Reed.small.copy(color = Reed.danger)) }
                }
            }
        })
    if (askLogout) Confirm("Log out", "Stop syncing with ${s.serverName ?: "the server"}? Nothing is deleted here or on the server.", "Log out", danger = false) { ok ->
        askLogout = false; if (ok) s.logout()
    }
}

@Composable
private fun LabeledField(label: String, value: String, onChange: (String) -> Unit, type: KeyboardType, secret: Boolean = false) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(label, style = Reed.small)
        BasicTextField(value, onChange, singleLine = true, textStyle = Reed.heading, cursorBrush = SolidColor(Reed.ink),
            keyboardOptions = KeyboardOptions(keyboardType = type),
            visualTransformation = if (secret) androidx.compose.ui.text.input.PasswordVisualTransformation() else androidx.compose.ui.text.input.VisualTransformation.None,
            modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(Reed.wash)
                .border(1.dp, Reed.ink(0.5f), RoundedCornerShape(10.dp)).padding(horizontal = 12.dp, vertical = 10.dp))
    }
}

/** The sync would delete a lot at once (maybe a library failed to load): ask before anything goes. */
@Composable
private fun SyncQuestion(q: app.reed.sync.SyncManager.Question) {
    val lines = buildList {
        if (q.deleteHere.isNotEmpty()) add("On this tablet: " + q.deleteHere.take(8).joinToString(", ") + if (q.deleteHere.size > 8) " … (${q.deleteHere.size} in all)" else "")
        if (q.deleteServer.isNotEmpty()) add("On the server and your other devices: " + q.deleteServer.take(8).joinToString(", ") + if (q.deleteServer.size > 8) " … (${q.deleteServer.size} in all)" else "")
    }
    ReedAlert(onDismissRequest = {},
        confirmButton = { androidx.compose.material3.TextButton({ q.answer(false) }) { Text("Keep them all", color = Reed.text) } },
        dismissButton = { androidx.compose.material3.TextButton({ q.answer(true) }) { Text("Delete them", color = Reed.danger) } },
        title = { Text("Delete these books?", style = Reed.heading) },
        text = { Text("This sync would delete a lot of books at once:\n\n" + lines.joinToString("\n\n") +
            "\n\nIf you didn't delete them on purpose, keep them all — they'll be everywhere again.", style = Reed.body) })
}

/**
 * The library starts inside reed's app storage, which Android deletes when reed is uninstalled.
 * This card offers to keep it in Documents/reed instead (it needs "All files access"), and asks for
 * that access again if it's ever taken away.
 */
@Composable
private fun SafeHomeCard(data: AppData) {
    if (android.os.Build.VERSION.SDK_INT < 30 || data.home == AppData.Home.SAFE) return
    var hidden by rememberSaveable { mutableStateOf(false) }
    if (hidden && data.home == AppData.Home.APP) return
    val context = LocalContext.current
    fun allowAccess() {
        val pkg = Uri.parse("package:${context.packageName}")
        runCatching { context.startActivity(Intent(android.provider.Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, pkg)) }
            .recoverCatching { context.startActivity(Intent(android.provider.Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION)) }
    }
    val locked = data.home == AppData.Home.LOCKED
    Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp).padding(bottom = 10.dp).panel(14.dp)
        .padding(start = 16.dp, end = 6.dp, top = 10.dp, bottom = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(ReedIcons.get("shield"), null, Modifier.size(24.dp), tint = Reed.ink)
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(if (locked) "reed can't reach your library" else "Keep your library safe", style = Reed.body.copy(fontWeight = FontWeight.SemiBold))
            Text(if (locked) "It's in Documents/reed. Allow “All files access” for reed to open it again."
                 else "It lives inside reed's app storage, so uninstalling reed would delete it — with your pen notes and reading positions. " +
                      "Move it to Documents/reed (reed needs “All files access” for that).", style = Reed.small)
        }
        Spacer(Modifier.width(10.dp))
        Box(Modifier.clip(RoundedCornerShape(10.dp)).background(Reed.ink(0.35f)).clickable {
            if (locked) allowAccess()
            else { data.askedForSafeHome(); if (data.canUseSafeHome()) data.moveToSafeHome() else allowAccess() }
        }.padding(horizontal = 14.dp, vertical = 9.dp)) {
            Text(if (locked) "Allow access" else "Keep it safe", style = Reed.body)
        }
        if (!locked) IconBtn("close", "Not now", { hidden = true }, size = 36.dp, tint = Reed.dim)
    }
}

@Composable
private fun SettingSwitch(label: String, data: AppData, key: String, def: Boolean) {
    var on by remember { mutableStateOf(data.bool(key, def)) }
    DropdownMenuItem(
        { Row(verticalAlignment = Alignment.CenterVertically) {
            Text(label, color = onInk(), modifier = Modifier.width(210.dp))
            Switch(on, null, colors = SwitchDefaults.colors(checkedTrackColor = onLine()))
        } },
        { on = !on; data.setBool(key, on) },
    )
}

@Composable
fun SearchField(value: String, onChange: (String) -> Unit, modifier: Modifier = Modifier, placeholder: String = "Search your library…") {
    Row(modifier.height(42.dp).clip(RoundedCornerShape(12.dp)).background(if (LocalOnDark.current) Color(0x24FFFFFF) else Reed.wash).border(1.dp, if (LocalOnDark.current) Color(0x61FFFFFF) else Reed.border, RoundedCornerShape(12.dp))
        .padding(horizontal = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(ReedIcons.get("search"), null, Modifier.size(18.dp), tint = onInkDim())
        Spacer(Modifier.width(8.dp))
        Box(Modifier.weight(1f)) {
            if (value.isEmpty()) Text(placeholder, style = Reed.body.copy(color = onInkDim()), maxLines = 1)
            BasicTextField(value, onChange, singleLine = true, textStyle = Reed.body.copy(color = onInk()), cursorBrush = SolidColor(onInk()), modifier = Modifier.fillMaxWidth())
        }
        if (value.isNotEmpty()) IconBtn("close", "Clear", { onChange("") }, size = 30.dp, tint = Reed.dim)
    }
}

// ====================================================================== home: folder cards

@Composable
private fun Home(data: AppData, drag: DragController, onOpenFolder: (String) -> Unit, onDialog: (LibDialog) -> Unit) {
    val store = data.store
    val cardRects = remember { mutableStateMapOf<String, Rect>() }
    HomeCardRects.rects = cardRects
    if (store.folders.isEmpty()) {
        Column(Modifier.fillMaxWidth().padding(top = 80.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            FolderArt(Reed.accent, "📚", Modifier.size(150.dp, 120.dp))
            Gap(14.dp)
            Text("No folders yet", style = Reed.heading)
            Text("Create one, import a folder of PDFs or e-books, or open a file from the panel.", style = Reed.small)
            Gap(16.dp)
            Box(Modifier.clip(RoundedCornerShape(12.dp)).background(Reed.accent.copy(alpha = 0.25f)).clickable { onDialog(LibDialog.NewFolder) }
                .padding(horizontal = 18.dp, vertical = 10.dp)) { Text("New folder", style = Reed.body) }
        }
        return
    }
    // while something is dragged, a second finger scrolls the folders
    val grid = androidx.compose.foundation.lazy.grid.rememberLazyGridState()
    val scope = rememberCoroutineScope()
    val fling = androidx.compose.foundation.gestures.ScrollableDefaults.flingBehavior()
    var gliding by remember { mutableStateOf<kotlinx.coroutines.Job?>(null) }
    DisposableEffect(Unit) {
        drag.onScroll = { _, d -> gliding?.cancel(); grid.dispatchRawDelta(-d.y) }
        drag.onFling = { _, v -> if (v.y != 0f) gliding = scope.launch { grid.scroll { with(fling) { performFling(-v.y) } } } }
        onDispose { drag.onScroll = null; drag.onFling = null }
    }
    val density = LocalDensity.current.density
    val dots = remember(density) { tone(density, 0.5f) }
    LazyVerticalGrid(GridCells.Adaptive(176.dp), Modifier.fillMaxSize(), state = grid, contentPadding = androidx.compose.foundation.layout.PaddingValues(8.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        items(store.folders, key = { it.id }) { f ->
            val target = drag.highlight == f.id
            var menu by remember { mutableStateOf(false) }
            val press = remember { MutableInteractionSource() }
            val pressed by press.collectIsPressedAsState()
            // the folder opens while you press it (a sheet pops up with a little bounce)
            val open by animateFloatAsState(if (pressed || target) 1f else 0f,
                spring(dampingRatio = 0.42f, stiffness = 380f), label = "open")
            Box(Modifier.height(206.dp).clip(RoundedCornerShape(18.dp))
                .then(if (target) Modifier.background(dots) else Modifier)              // dropping onto it: screentone
                .trackBounds(cardRects, f.id)
                .dragSource(drag) { DragItem.Folder(f.id, f.name) }
                .clickable(press, LocalIndication.current) { onOpenFolder(f.id) }) {
                Column(Modifier.fillMaxSize().padding(10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    FolderArt(hexColor(f.color), f.emoji, Modifier.fillMaxWidth().height(130.dp), open = open)
                    Gap(8.dp)
                    val (measure, dark) = rememberOnDark(data)        // white over a dark background picture
                    Text(f.name, style = Reed.body.copy(color = if (dark) Reed.onDark else Reed.text), maxLines = 1, overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.padding(horizontal = 26.dp).then(measure))
                    val n = store.files(f).size
                    Text(if (target) "Drop to add" else "$n file${if (n == 1) "" else "s"}", style = Reed.small.copy(color = if (dark) Reed.onDarkDim else Reed.dim))
                }
                // options sit beside the name, not floating over the folder art
                Box(Modifier.align(Alignment.BottomEnd).padding(bottom = 18.dp)) {
                    OnPicture(data) { IconBtn("more", "Folder options", { menu = true }, size = 36.dp, tint = onInkDim()) }
                    ReedMenu(menu, { menu = false }) {
                        DropdownMenuItem({ Text("Open", color = onInk()) }, { menu = false; onOpenFolder(f.id) })
                        DropdownMenuItem({ Text("Customize…", color = onInk()) }, { menu = false; onDialog(LibDialog.Customize(f.id)) })
                        DropdownMenuItem({ Text("Delete folder…", color = Reed.danger) }, { menu = false; onDialog(LibDialog.DeleteFolder(f.id)) })
                    }
                }
            }
        }
        item {
            Box(Modifier.height(206.dp).clip(RoundedCornerShape(18.dp)).clickable { onDialog(LibDialog.NewFolder) }, contentAlignment = Alignment.Center) {
                val (measure, dark) = rememberOnDark(data)            // white over a dark background picture: the box…
                val (labelAt, labelDark) = rememberOnDark(data)      // …and its label, each from what's right behind it
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Box(Modifier.size(120.dp, 110.dp).then(measure).border(1.5.dp, if (dark) Reed.onDarkDim else Reed.border, RoundedCornerShape(16.dp)), contentAlignment = Alignment.Center) {
                        Text("+", fontSize = 34.sp, color = if (dark) Reed.onDarkDim else Reed.dim)
                    }
                    Gap(10.dp)
                    Text("New folder", style = Reed.small.copy(color = if (labelDark) Reed.onDarkDim else Reed.dim), modifier = labelAt)
                }
            }
        }
    }
}

private object HomeCardRects { var rects: Map<String, Rect> = emptyMap() }

@Composable
private fun HomeDropHandling(data: AppData, drag: DragController) {
    val store = data.store
    fun cardAt(p: Offset) = HomeCardRects.rects.entries.firstOrNull { it.value.contains(p) && store.folder(it.key) != null }?.key
    LaunchedEffect(Unit) {
        snapshotFlow { Triple(drag.item, drag.pos, HomeCardRects.rects.toMap()) }.collect { (item, p) ->     // (cards move when scrolled)
            when (item) {
                is DragItem.File -> { drag.highlight = cardAt(p); drag.indicator = null }
                is DragItem.Folder -> {
                    drag.highlight = null
                    val card = HomeCardRects.rects.entries.filter { store.folder(it.key) != null }.minByOrNull { (it.value.center - p).getDistance() }?.value
                    drag.indicator = card?.let { c -> if (p.x < c.center.x) Rect(c.left - 6, c.top + 12, c.left - 2, c.bottom - 12) else Rect(c.right + 2, c.top + 12, c.right + 6, c.bottom - 12) }
                }
                else -> { drag.highlight = null; drag.indicator = null }
            }
        }
    }
    DisposableEffect(Unit) {
        drag.onDrop = { item, p ->
            when (item) {
                is DragItem.File -> cardAt(p)?.let { store.placeFiles(it, listOf(item.path)) }
                is DragItem.Folder -> {
                    val entry = HomeCardRects.rects.entries.filter { store.folder(it.key) != null }.minByOrNull { (it.value.center - p).getDistance() }
                    if (entry != null) {
                        val idx = store.folders.indexOfFirst { it.id == entry.key } + if (p.x > entry.value.center.x) 1 else 0
                        store.moveFolder(item.id, idx)
                    }
                }
                else -> {}
            }
        }
        onDispose { }
    }
}

// ====================================================================== inside a folder: the board

private class BoardGeometry {
    val columns = mutableMapOf<Int, Rect>()
    val groups = mutableMapOf<Pair<Int, Int>, Rect>()
    val rows = mutableMapOf<Triple<Int, Int, Int>, Rect>()
    val lists = mutableMapOf<Int, LazyListState>()
    var viewport = Rect.Zero
}

private sealed class Target {
    class File(val column: Int, val group: Int, val index: Int) : Target()
    class Group(val column: Int, val index: Int) : Target()
    class Column(val index: Int) : Target()
}

@Composable
private fun Board(data: AppData, folder: LibraryStore.Folder, drag: DragController, onOpen: (String) -> Unit, onDialog: (LibDialog) -> Unit) {
    val store = data.store
    val geo = remember(folder.id) { BoardGeometry() }
    val hs = rememberScrollState()
    val color = hexColor(folder.color)
    val multi = folder.columns.size > 1

    fun target(item: DragItem, p: Offset): Pair<Target, Rect>? {
        if (geo.columns.isEmpty()) return null
        if (item is DragItem.Column) {
            val cols = geo.columns.entries.sortedBy { it.key }
            val index = cols.count { it.value.center.x < p.x }
            val x = if (index < cols.size) cols[index].value.left - 8 else cols.last().value.right + 4
            return Target.Column(index) to Rect(x, cols.minOf { it.value.top }, x + 4, cols.maxOf { it.value.bottom })
        }
        val (ci, crect) = geo.columns.entries.minByOrNull { e ->
            if (p.x in e.value.left..e.value.right) 0f else minOf(kotlin.math.abs(p.x - e.value.left), kotlin.math.abs(p.x - e.value.right))
        }!!.toPair()
        val col = folder.columns.getOrNull(ci) ?: return null
        if (item is DragItem.Group) {
            val gr = (col.groups.indices).mapNotNull { gi -> geo.groups[ci to gi]?.let { gi to it } }     // the ones on screen
            val index = gr.firstOrNull { it.second.center.y >= p.y }?.first ?: ((gr.lastOrNull()?.first ?: -1) + 1)
            val y = gr.getOrNull(index)?.second?.top ?: gr.lastOrNull()?.second?.bottom ?: crect.top + 60
            return Target.Group(ci, index) to Rect(crect.left + 12, y - 2, crect.right - 12, y + 2)
        }
        // a file: the group under the finger (its title and its files, or the nearest one), then the slot between its files
        val spans = col.groups.indices.mapNotNull { g ->
            val parts = listOfNotNull(geo.groups[ci to g]) + col.groups[g].items.indices.mapNotNull { geo.rows[Triple(ci, g, it)] }
            if (parts.isEmpty()) null else Triple(g, parts.minOf { it.top }, parts.maxOf { it.bottom })
        }
        val gi = spans.minByOrNull { (_, top, bottom) -> maxOf(top - p.y, p.y - bottom, 0f) }?.first ?: (col.groups.size - 1)
        val rows = col.groups[gi].items.indices.mapNotNull { k -> geo.rows[Triple(ci, gi, k)]?.let { k to it } }
        val index = if (rows.isEmpty()) col.groups[gi].items.size else rows.count { it.second.center.y < p.y } + rows.first().first
        val y = rows.firstOrNull { it.first == index }?.second?.top ?: rows.lastOrNull()?.second?.bottom ?: geo.groups[ci to gi]?.center?.y ?: (crect.top + 80)
        return Target.File(ci, gi, index) to Rect(crect.left + 12, y - 2, crect.right - 12, y + 2)
    }

    LaunchedEffect(folder.id) {
        snapshotFlow { drag.item to drag.pos }.collect { (item, p) -> drag.indicator = item?.let { target(it, p)?.second } }
    }
    // auto-scroll when dragging near an edge: slowly at first, faster the closer you get, so aiming at a spot
    // near the edge (the first groups at a column's top) doesn't race the column away
    val density = LocalDensity.current.density
    fun edgeSpeed(inside: Float): Float {          // inside: how far the finger is from the edge, into the view (px)
        val zone = EDGE_DP * density
        return if (inside >= zone) 0f else ((zone - inside) / zone).coerceAtMost(1f).let { it * it } * EDGE_SPEED_DP * density
    }
    LaunchedEffect(folder.id, drag.item) {
        while (drag.item != null) {
            val p = drag.pos
            val vp = geo.viewport
            if (vp != Rect.Zero) {
                val dx = edgeSpeed(vp.right - p.x) - edgeSpeed(p.x - vp.left)
                if (dx != 0f) hs.scrollBy(dx)
            }
            geo.columns.entries.firstOrNull { p.x in it.value.left..it.value.right }?.let { (ci, r) ->
                val list = geo.lists[ci]
                val dy = edgeSpeed(r.bottom - p.y) - edgeSpeed(p.y - r.top)
                if (list != null && dy != 0f) list.scrollBy(dy)
            }
            drag.item?.let { drag.indicator = target(it, drag.pos)?.second }     // the board may have moved under a still finger
            delay(16)
        }
    }
    // a second finger scrolls the column under it up and down, or the board sideways
    val scope = rememberCoroutineScope()
    val fling = androidx.compose.foundation.gestures.ScrollableDefaults.flingBehavior()
    var gliding by remember { mutableStateOf<kotlinx.coroutines.Job?>(null) }
    fun scrollable(at: Offset, sideways: Boolean): androidx.compose.foundation.gestures.ScrollableState? = when {
        !geo.viewport.contains(at) -> null
        sideways -> hs
        else -> geo.columns.entries.firstOrNull { at.x in it.value.left..it.value.right }?.let { geo.lists[it.key] }
    }
    DisposableEffect(folder.id) {
        drag.onDrop = { item, p ->
            val t = target(item, p)?.first
            when {
                t is Target.Column && item is DragItem.Column -> store.moveColumn(folder.id, item.column, t.index)
                t is Target.Group && item is DragItem.Group -> store.moveGroup(folder.id, item.column, item.group, t.column, t.index)
                t is Target.File && item is DragItem.File -> store.placeFiles(folder.id, listOf(item.path), t.column, t.group, t.index)
                else -> {}
            }
        }
        drag.onScroll = { at, d -> gliding?.cancel(); scrollable(at, d.x != 0f)?.dispatchRawDelta(-(d.x + d.y)) }
        drag.onFling = { at, v ->
            scrollable(at, v.x != 0f)?.let { s -> gliding = scope.launch { s.scroll { with(fling) { performFling(-(v.x + v.y)) } } } }
        }
        onDispose { drag.onScroll = null; drag.onFling = null }
    }

    val knownColumns = remember(folder.id) { folder.columns.map { it.id }.toMutableSet() }
    BoxWithConstraints(Modifier.fillMaxSize().onGloballyPositioned { geo.viewport = it.boundsInRoot() }) {
        val n = folder.columns.size
        val colWidth = if (n == 1) maxWidth else maxOf(300.dp, (maxWidth - 12.dp * (n - 1)) / n)
        Row(Modifier.fillMaxSize().horizontalScroll(hs), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            folder.columns.forEachIndexed { ci, col -> key(col.id) {
                val list = rememberLazyListState()
                geo.lists[ci] = list
                // a column that wasn't there a moment ago fades and glides in (moving pixels only: smooth)
                val appear = remember { Animatable(if (col.id in knownColumns) 1f else 0f) }
                LaunchedEffect(Unit) { knownColumns += col.id; appear.animateTo(1f, tween(340, easing = FastOutSlowInEasing)) }
                val (glassAt, glassDark) = rememberOnDark(data)      // white inside, over a dark picture
                Column(Modifier.width(colWidth).fillMaxHeight()
                    .graphicsLayer { alpha = appear.value; translationX = (1 - appear.value) * 40.dp.toPx() }
                    .sketch(Reed.card, 16.dp, seed = ci, glass = true).then(glassAt).trackBounds(geo.columns, ci).padding(8.dp)) { GlassContent(glassDark) {
                    if (multi || col.title.isNotEmpty()) ColumnHeader(store, folder, ci, col, drag, onDialog)
                    LazyColumn(Modifier.weight(1f), state = list) {
                        col.groups.forEachIndexed { gi, g ->
                            val headed = g.title.isNotEmpty() || g.items.isEmpty()
                            item(key = "g-${g.id}") {
                                DisposableEffect(ci, gi) { onDispose { geo.groups.remove(ci to gi) } }     // scrolled away: not a drop target
                                Column(Modifier.animateItem(fadeInSpec = tween(280), fadeOutSpec = tween(160)).trackBounds(geo.groups, ci to gi)
                                    .then(if (headed) Modifier.groupCard(top = true, bottom = g.items.isEmpty()) else Modifier)) {
                                    if (g.title.isNotEmpty()) GroupHeader(data, store, folder, ci, gi, g, color, drag, onDialog)
                                    if (g.items.isEmpty()) Hint(if (col.groups.size == 1) "Long-press a file and drop it here" else "Empty group — drop files here")
                                }
                            }
                            items(g.items.size, key = { k -> "r-${g.id}-${g.items[k]}" }) { k ->
                                val path = g.items[k]
                                val key = Triple(ci, gi, k)
                                DisposableEffect(key, path) { onDispose { geo.rows.remove(key) } }
                                FileRow(data, folder, ci, gi, k, path, drag, onOpen, onDialog,
                                    Modifier.animateItem(fadeInSpec = tween(280), fadeOutSpec = tween(160))
                                        .groupCard(top = k == 0 && !headed, bottom = k == g.items.size - 1).trackBounds(geo.rows, key))
                            }
                            item(key = "gap-${g.id}") { Box(Modifier.animateItem()) { Gap(6.dp) } }
                        }
                        item(key = "add-$ci") {
                            Text("+  New group", style = Reed.small, modifier = Modifier.animateItem().clip(RoundedCornerShape(8.dp))
                                .clickable { onDialog(LibDialog.NewGroup(ci)) }.padding(horizontal = 10.dp, vertical = 10.dp))
                        }
                    }
                }}
            } }
        }
    }
}

/** One slice of a group's card: the first slice has the top corners rounded, the last one the bottom corners. */
private fun Modifier.groupCard(top: Boolean, bottom: Boolean): Modifier {
    val r = 12.dp
    val shape = RoundedCornerShape(topStart = if (top) r else 0.dp, topEnd = if (top) r else 0.dp,
        bottomStart = if (bottom) r else 0.dp, bottomEnd = if (bottom) r else 0.dp)
    return this.background(Reed.groupCard, shape).padding(horizontal = 4.dp)
}

@Composable
private fun ColumnHeader(store: LibraryStore, folder: LibraryStore.Folder, ci: Int, col: LibraryStore.Column, drag: DragController, onDialog: (LibDialog) -> Unit) {
    var menu by remember { mutableStateOf(false) }
    val (rowAt, rowDark) = rememberOnDark(AppData.get(androidx.compose.ui.platform.LocalContext.current))      // white or ink, from the picture right behind it
    Row(Modifier.fillMaxWidth().height(44.dp).then(rowAt).dragSource(drag) { DragItem.Column(ci, col.title.ifEmpty { "Column ${ci + 1}" }) }
        .clickable { onDialog(LibDialog.RenameColumn(ci, col.title)) }.padding(start = 8.dp), verticalAlignment = Alignment.CenterVertically) { GlassContent(rowDark) {
        Text(col.title.ifEmpty { "Column ${ci + 1}" }, style = Reed.heading.copy(color = if (col.title.isEmpty()) onLine(0.7f) else onLine()), modifier = Modifier.weight(1f))
        Box {
            IconBtn("more", "Column options", { menu = true }, size = 36.dp, tint = onInkDim())
            ReedMenu(menu, { menu = false }) {
                DropdownMenuItem({ Text("Rename…", color = onInk()) }, { menu = false; onDialog(LibDialog.RenameColumn(ci, col.title)) })
                DropdownMenuItem({ Text("New group…", color = onInk()) }, { menu = false; onDialog(LibDialog.NewGroup(ci)) })
                DropdownMenuItem({ Text("Remove column (keep its files)", color = onInk()) }, { menu = false; store.deleteColumn(folder.id, ci, keepFiles = true) })
                DropdownMenuItem({ Text("Delete column and its files…", color = Reed.danger) }, { menu = false; onDialog(LibDialog.DeleteColumn(ci)) })
            }
        }
    }}
    HorizontalDivider(color = onLine(0.6f), modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp))
}

@Composable
private fun GroupHeader(data: AppData, store: LibraryStore, folder: LibraryStore.Folder, ci: Int, gi: Int, g: LibraryStore.Group, color: Color, drag: DragController, onDialog: (LibDialog) -> Unit) {
    var menu by remember { mutableStateOf(false) }
    val done = g.items.count { data.isDone(it) }
    // the name takes the room; the count and ⋮ sit at the right edge, in line with the files' ⋮
    val (rowAt, rowDark) = rememberOnDark(data)      // white or ink, from the picture right behind it
    Row(Modifier.fillMaxWidth().height(42.dp).then(rowAt).dragSource(drag) { DragItem.Group(ci, gi, g.title) }
        .clickable { onDialog(LibDialog.RenameGroup(ci, gi, g.title)) }.padding(start = 10.dp, end = 2.dp), verticalAlignment = Alignment.CenterVertically) { GlassContent(rowDark) {
        Text(g.title, style = Reed.body.copy(fontWeight = FontWeight.Bold, color = onInk()), maxLines = 1,
            overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
        Text(if (done > 0) "$done/${g.items.size}" else "${g.items.size}", style = Reed.small, modifier = Modifier.padding(start = 8.dp))
        Box {
            IconBtn("more", "Group options", { menu = true }, size = 34.dp, tint = onInkDim())
            ReedMenu(menu, { menu = false }) {
                DropdownMenuItem({ Text("Rename…", color = onInk()) }, { menu = false; onDialog(LibDialog.RenameGroup(ci, gi, g.title)) })
                DropdownMenuItem({ Text("Sort A → Z", color = onInk()) }, {
                    menu = false; g.items.sortBy { Formats.naturalKey(Formats.displayName(it)) }; store.save()
                })
                DropdownMenuItem({ Text("Ungroup (keep its files)", color = onInk()) }, { menu = false; store.deleteGroup(folder.id, ci, gi, keepFiles = true) })
                DropdownMenuItem({ Text("Delete group and its files…", color = Reed.danger) }, { menu = false; onDialog(LibDialog.DeleteGroup(ci, gi)) })
            }
        }
    }}
    GroupProgress(done, g.items.size)
}

@Composable
private fun FileRow(
    data: AppData, folder: LibraryStore.Folder, ci: Int, gi: Int, k: Int, path: String, drag: DragController,
    onOpen: (String) -> Unit, onDialog: (LibDialog) -> Unit, modifier: Modifier,
) {
    val missing = !File(path).exists()
    val done = data.isDone(path)
    var menu by remember { mutableStateOf(false) }
    val (rowAt, rowDark) = rememberOnDark(data)      // white or ink, from the picture right behind this row
    Row(modifier.fillMaxWidth().height(60.dp).then(rowAt).clip(RoundedCornerShape(10.dp))
        .dragSource(drag) { DragItem.File(path, folder.id, Formats.displayName(path)) }
        .clickable { if (missing) onDialog(LibDialog.Missing(folder.id, path)) else onOpen(path) }
        .padding(end = 2.dp), verticalAlignment = Alignment.CenterVertically) { GlassContent(rowDark) {
        Text("${k + 1}", style = Reed.small, modifier = Modifier.width(30.dp), textAlign = androidx.compose.ui.text.style.TextAlign.End)
        Spacer(Modifier.width(10.dp))
        Thumb(path, Modifier.size(34.dp, 46.dp))
        Spacer(Modifier.width(12.dp))
        Text(Formats.displayName(path), style = Reed.body.copy(color = if (missing) onInkDim() else onInk(),
            textDecoration = if (missing) TextDecoration.LineThrough else null), maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
        DoneMark(done) { data.setDone(path, false) }
        Box {
            IconBtn("more", "File options", { menu = true }, size = 34.dp, tint = onInkDim())
            ReedMenu(menu, { menu = false }) {
                DropdownMenuItem({ Text("Open", color = onInk()) }, { menu = false; onOpen(path) })
                DropdownMenuItem({ Text(if (done) "Remove check mark" else "Mark as done", color = onInk()) }, { menu = false; data.setDone(path, !done) })
                DropdownMenuItem({ Text("Rename…", color = onInk()) }, { menu = false; onDialog(LibDialog.Rename(path)) })
                folder.columns.forEachIndexed { c, col -> col.groups.forEachIndexed { g, grp ->
                    if ((c to g) != (ci to gi)) DropdownMenuItem({ Text("Move to " + (if (folder.columns.size > 1) "${col.title.ifEmpty { "Column ${c + 1}" }} › " else "") + grp.title.ifEmpty { "(untitled)" }, color = onInk()) },
                        { menu = false; data.store.placeFiles(folder.id, listOf(path), c, g) })
                } }
                DropdownMenuItem({ Text("Delete file…", color = Reed.danger) }, { menu = false; onDialog(LibDialog.DeleteFile(folder.id, path)) })
            }
        }
    }}
}

// ====================================================================== search

@Composable
private fun SearchResults(data: AppData, query: String, onOpen: (String) -> Unit, onOpenFolder: (String) -> Unit) {
    val store = data.store
    val words = query.lowercase().split(Regex("\\s+")).filter { it.isNotEmpty() }
    fun match(s: String) = words.all { it in s.lowercase() }
    val folders = store.folders.filter { match(it.name) }
    val files = ArrayList<Pair<String, String>>()
    val seen = HashSet<String>()
    for (f in store.folders) for (c in f.columns) for (g in c.groups) for (p in g.items) {
        if (match(Formats.displayName(p))) {
            files += p to listOfNotNull(f.name, c.title.takeIf { f.columns.size > 1 && it.isNotEmpty() }, g.title.ifEmpty { null }).joinToString(" › ")
            seen += p
        }
    }
    data.recents().filter { it !in seen && match(Formats.displayName(it)) }.forEach { files += it to "Recently opened" }
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 8.dp)) {
        if (folders.isEmpty() && files.isEmpty()) item { OnPicture(data) { Text("Nothing in your library matches “$query”.", style = Reed.small.copy(color = onInkDim()), modifier = Modifier.padding(30.dp)) } }
        if (folders.isNotEmpty()) item { OnPicture(data) { Text("Folders", style = Reed.small.copy(color = onInkDim()), modifier = Modifier.padding(10.dp)) } }
        items(folders, key = { "f" + it.id }) { f ->
            val (measure, dark) = rememberOnDark(data)
            Row(Modifier.fillMaxWidth().height(62.dp).then(measure).clip(RoundedCornerShape(10.dp)).clickable { onOpenFolder(f.id) }, verticalAlignment = Alignment.CenterVertically) {
                FolderArt(hexColor(f.color), "", Modifier.size(52.dp, 46.dp))
                Spacer(Modifier.width(12.dp))
                Column {
                    Text(f.name, style = Reed.body.copy(color = if (dark) Reed.onDark else Reed.text))
                    Text("${store.files(f).size} files", style = Reed.small.copy(color = if (dark) Reed.onDarkDim else Reed.dim))
                }
            }
        }
        if (files.isNotEmpty()) item { OnPicture(data) { Text("Files", style = Reed.small.copy(color = onInkDim()), modifier = Modifier.padding(10.dp)) } }
        items(files.take(200), key = { "p" + it.first }) { (p, where) ->
            val (measure, dark) = rememberOnDark(data)
            Row(Modifier.fillMaxWidth().height(62.dp).then(measure).clip(RoundedCornerShape(10.dp)).clickable { onOpen(p) }, verticalAlignment = Alignment.CenterVertically) {
                Thumb(p, Modifier.padding(start = 10.dp).size(34.dp, 46.dp))
                Spacer(Modifier.width(14.dp))
                Column {
                    Text(Formats.displayName(p), style = Reed.body.copy(color = if (dark) Reed.onDark else Reed.text), maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(where, style = Reed.small.copy(color = if (dark) Reed.onDarkDim else Reed.dim), maxLines = 1)
                }
            }
        }
    }
}

// ====================================================================== recently opened

@Composable
private fun RecentPanel(data: AppData, recents: List<String>, drag: DragController, onOpen: (String) -> Unit, onOpenFile: () -> Unit, modifier: Modifier) {
    val store = data.store
    val list = recents.filter { File(it).exists() }
    val where = HashMap<String, MutableList<String>>()
    for (f in store.folders) for (p in store.files(f)) where.getOrPut(p) { mutableListOf() } += f.name
    var renaming by remember { mutableStateOf<String?>(null) }
    var clearing by remember { mutableStateOf(false) }
    val (glassAt, glassDark) = rememberOnDark(data)      // white inside, over a dark picture
    Column(modifier.sketch(Reed.card, 18.dp, seed = 7, glass = true).then(glassAt).padding(12.dp)) { GlassContent(glassDark) {
        val (rowAt, rowDark) = rememberOnDark(data)      // white or ink, from the picture right behind it
        Row(Modifier.then(rowAt), verticalAlignment = Alignment.CenterVertically) { GlassContent(rowDark) {
            Text("Recently opened", style = Reed.heading.copy(color = onLine()), modifier = Modifier.weight(1f))
            if (list.isNotEmpty()) Text("Clear", style = Reed.small, modifier = Modifier.clip(RoundedCornerShape(8.dp))
                .clickable { clearing = true }.padding(horizontal = 10.dp, vertical = 6.dp))
        }}
        Text("Long-press and drag a file onto a folder", style = Reed.small)
        Gap(8.dp)
        if (list.isEmpty()) Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) { Text("Files you open will show up here.", style = Reed.small) }
        else LazyColumn(Modifier.weight(1f)) {
            items(list, key = { it }) { p ->
                var menu by remember { mutableStateOf(false) }
                val done = data.isDone(p)
                val (rowAt, rowDark) = rememberOnDark(data)      // white or ink, from the picture right behind this row
                Row(Modifier.fillMaxWidth().height(64.dp).then(rowAt).clip(RoundedCornerShape(10.dp))
                    .dragSource(drag) { DragItem.File(p, null, Formats.displayName(p)) }
                    .clickable { onOpen(p) }, verticalAlignment = Alignment.CenterVertically) { GlassContent(rowDark) {
                    Thumb(p, Modifier.padding(start = 6.dp).size(36.dp, 48.dp))
                    Spacer(Modifier.width(10.dp))
                    Column(Modifier.weight(1f)) {
                        Text(Formats.displayName(p), style = Reed.body, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(where[p]?.joinToString(" · ") ?: "not in a folder", style = Reed.small, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                    DoneMark(done) { data.setDone(p, false) }
                    Box {
                        IconBtn("more", "Options", { menu = true }, size = 34.dp, tint = onInkDim())
                        ReedMenu(menu, { menu = false }) {
                            DropdownMenuItem({ Text("Open", color = onInk()) }, { menu = false; onOpen(p) })
                            DropdownMenuItem({ Text(if (done) "Remove check mark" else "Mark as done", color = onInk()) }, { menu = false; data.setDone(p, !done) })
                            store.folders.forEach { f ->
                                DropdownMenuItem({ Text("Add to ${f.emoji} ${f.name}".replace("  ", " "), color = onInk()) }, { menu = false; store.placeFiles(f.id, listOf(p)) })
                            }
                            DropdownMenuItem({ Text("Rename…", color = onInk()) }, { menu = false; renaming = p })
                            DropdownMenuItem({ Text("Remove from recent", color = onInk()) }, { menu = false; data.forgetRecent(p) })
                        }
                    }
                }}
            }
        }
        Gap(8.dp)
        Row(Modifier.fillMaxWidth().height(44.dp).clip(RoundedCornerShape(12.dp)).background(Reed.wash).clickable(onClick = onOpenFile),
            horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
            Icon(ReedIcons.get("file"), null, Modifier.size(18.dp), tint = onInk())
            Spacer(Modifier.width(8.dp)); Text("Open a file…", style = Reed.body)
        }
    }}
    if (clearing) Confirm("Clear recently opened", "Clear the list of recently opened files?\n\nThe files themselves aren't deleted.", "Clear", danger = false) { ok ->
        clearing = false; if (ok) data.clearRecents()
    }
    renaming?.let { p -> TextPrompt("Rename file", Formats.displayName(p), "Rename") { name -> renaming = null; if (name != null) data.renameFile(p, name) } }
}

// ====================================================================== help

@Composable
private fun HelpDialog(onClose: () -> Unit) {
    val rows = listOf(
        "Pen" to "Draws, highlights or erases (pick the tool from the reader's controls)",
        "Pen eraser end / side button" to "Erases, whatever tool is picked",
        "Hand tool" to "The pen scrolls and selects like a finger",
        "Tap the page" to "Show or hide the reader's controls",
        "Finger" to "Scroll · pinch to zoom · double-tap to zoom",
        "Long-press text" to "Select it, then copy or highlight",
        "Sync button (library)" to "Tap to sync now · hold it for the sync settings",
        "Long-press elsewhere" to "Draw a loop touching pen ink to pick it up (or long-press right on it): drag it, pinch and twist it with two fingers, or delete it",
        "Two-finger tap" to "Undo the last ink",
        "Back" to "Close a panel → hide controls → back to the library",
        "Library: long-press & drag" to "Move files, groups, columns and folders",
    )
    ReedAlert(
        onDismissRequest = onClose, containerColor = Reed.panelSolid,
        title = { Text("Gestures & pen", style = Reed.heading) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                rows.forEach { (a, b) -> Row { Text(a, style = Reed.body.copy(fontWeight = FontWeight.SemiBold), modifier = Modifier.width(210.dp)); Text(b, style = Reed.small) } }
            }
        },
        confirmButton = { androidx.compose.material3.TextButton(onClose) { Text("Got it", color = Reed.accent) } },
    )
}

/**
 * Under a group's name, across the group: how much of it is marked done. It opens out with the first finished
 * file and fills smoothly; once everything is done it shines a little brighter.
 */
@Composable
private fun GroupProgress(done: Int, total: Int) {
    val shown by animateFloatAsState(if (done > 0) 1f else 0f, tween(320, easing = FastOutSlowInEasing), label = "bar")
    val fill by animateFloatAsState(if (total == 0) 0f else done / total.toFloat(), tween(700, easing = FastOutSlowInEasing), label = "fill")
    if (shown <= 0.01f) return
    val shape = RoundedCornerShape(4.dp)
    val end = Reed.ink(if (fill >= 0.999f) 0.9f else 0.7f)                 // darker ink once all done
    Box(Modifier.fillMaxWidth().height(18.dp * shown).padding(start = 10.dp, end = 12.dp, bottom = 10.dp)
        .graphicsLayer { alpha = shown }.clip(shape).background(Reed.ink(0.14f))) {
        Box(Modifier.fillMaxHeight().fillMaxWidth(fill.coerceIn(0f, 1f)).clip(shape)
            .background(Brush.horizontalGradient(listOf(Reed.ink(0.55f), end))))
    }
}

/** The check mark on a file marked done; tapping it takes the mark off. */

@Composable
private fun DoneMark(done: Boolean, onClear: () -> Unit) {
    // drawn in when a file is marked done, fading out when the mark is removed (not when the row first shows)
    val tick = remember { Animatable(if (done) 1f else 0f) }
    LaunchedEffect(done) { tick.animateTo(if (done) 1f else 0f, tween(if (done) 620 else 260, easing = LinearEasing)) }
    if (!done && tick.value == 0f) return
    Box(Modifier.size(34.dp).clip(CircleShape).clickable(enabled = done, onClick = onClear)
        .semantics { contentDescription = "Done — tap to remove the check mark" }, contentAlignment = Alignment.Center) {
        CheckMark(tick.value, appearing = done)
    }
}

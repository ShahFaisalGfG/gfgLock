// BrowserScreens.kt - the built-in file browser: the places and recent files on the Files tab, a
// folder with its path, sort, filter, search and selection, and the sheets for what can be done with
// a file. Encrypted files carry a lock badge in the "protected" teal and never get a thumbnail.

package io.github.shahfaisalgfg.gfglock.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.text.format.DateUtils
import android.text.format.Formatter
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import androidx.core.net.toUri
import com.gfgroyal.kit.ChipRow
import com.gfgroyal.kit.DOT
import com.gfgroyal.kit.EmptyState
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GfgShapes
import com.gfgroyal.kit.GfgSwitch
import com.gfgroyal.kit.GfgTextField
import com.gfgroyal.kit.GfgTheme
import com.gfgroyal.kit.GlassDialog
import com.gfgroyal.kit.GlassSheet
import com.gfgroyal.kit.GlassSurface
import com.gfgroyal.kit.Illustration
import com.gfgroyal.kit.NAV_BAR_GAP
import com.gfgroyal.kit.NAV_BAR_HEIGHT
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SCREEN_EDGE
import com.gfgroyal.kit.SettingsRow
import com.gfgroyal.kit.TintedCard
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.RecentFile
import io.github.shahfaisalgfg.gfglock.browse.FileKind
import io.github.shahfaisalgfg.gfglock.browse.Item
import io.github.shahfaisalgfg.gfglock.browse.Location
import io.github.shahfaisalgfg.gfglock.browse.PictureCache
import io.github.shahfaisalgfg.gfglock.browse.Playable
import io.github.shahfaisalgfg.gfglock.browse.Show
import io.github.shahfaisalgfg.gfglock.browse.SortBy
import io.github.shahfaisalgfg.gfglock.files.FileSystemDocumentStore
import io.github.shahfaisalgfg.gfglock.files.Mode
import io.github.shahfaisalgfg.gfglock.format.Algorithm
import io.github.shahfaisalgfg.gfglock.vaults.VaultInfo
import io.github.shahfaisalgfg.gfglock.vaults.VaultLocation
import java.util.Locale

// ── The Files tab's start: places and recent files ───────────────────

/** The places to browse (or the access card when there are none), then the recently encrypted files. */
fun LazyListScope.browserStart(
    ui: BrowserUi,
    onOpen: (Location) -> Unit,
    onRemove: (Location) -> Unit,
    onAllowAccess: () -> Unit,
    onAddFolder: () -> Unit,
    onRecent: (RecentFile) -> Unit,
) {
    item(key = "places-title") {
        Row(verticalAlignment = Alignment.CenterVertically) {
            SectionTitle(stringResource(R.string.places), Modifier.weight(1f))
            if (ui.access || ui.locations.isNotEmpty()) {
                IconButton(onAddFolder) { Icon(GfgIcons.FolderAdd, stringResource(R.string.add_folder), tint = MaterialTheme.colorScheme.primary) }
            }
        }
    }
    if (!ui.access) {
        item(key = "access") {
            TintedCard(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(stringResource(R.string.access_title), style = MaterialTheme.typography.titleMedium)
                    Text(stringResource(R.string.access_body), style = MaterialTheme.typography.bodyMedium, color = quiet())
                    ButtonRow {
                        PillButton(stringResource(R.string.allow_access), onAllowAccess, icon = GfgIcons.Shield)
                        PillButton(stringResource(R.string.add_folder), onAddFolder, kind = PillKind.Tonal, icon = GfgIcons.FolderAdd)
                    }
                }
            }
        }
    }
    items(ui.locations.chunked(2), key = { row -> "place-" + row.first().id }) { row ->
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            row.forEach { place -> PlaceTile(place, { onOpen(place) }, { onRemove(place) }, Modifier.weight(1f)) }
            if (row.size == 1) Spacer(Modifier.weight(1f))
        }
    }
    if (ui.recent.isNotEmpty()) {
        item(key = "recent-title") { SectionTitle(stringResource(R.string.recently_encrypted)) }
        item(key = "recent") {
            val context = LocalContext.current
            TintedCard(Modifier.fillMaxWidth()) {
                ui.recent.forEach { recent ->
                    val folder = remember(recent.id) { FileSystemDocumentStore.fileOrNull(recent.id)?.parentFile?.let { VaultLocation.label(context, it) } }
                    SettingsRow(
                        title = recent.name,
                        subtitle = folder ?: stringResource(R.string.added_folder),
                        icon = GfgIcons.Lock,
                        onClick = { onRecent(recent) },
                    )
                }
            }
        }
    }
}

@Composable
fun SectionTitle(text: String, modifier: Modifier = Modifier) {
    Text(text, style = MaterialTheme.typography.titleMedium, modifier = modifier.padding(start = 4.dp))
}

@Composable
private fun PlaceTile(place: Location, onClick: () -> Unit, onRemove: () -> Unit, modifier: Modifier) {
    var menu by remember { mutableStateOf(false) }
    TintedCard(modifier, onClick = onClick, onClickLabel = stringResource(R.string.open_place, place.label),
        onLongClick = if (place.kind == Location.Kind.ADDED) ({ menu = true }) else null) {
        Row(Modifier.heightIn(min = 60.dp).padding(horizontal = 10.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            IconBox(placeIcon(place.kind), MaterialTheme.colorScheme.primary, 36.dp)
            Spacer(Modifier.width(10.dp))
            Column {
                Text(place.label, style = MaterialTheme.typography.titleSmall, maxLines = if (place.freeBytes >= 0) 1 else 2, overflow = TextOverflow.Ellipsis)
                if (place.freeBytes >= 0) {
                    Text(stringResource(R.string.free_space, Formatter.formatShortFileSize(LocalContext.current, place.freeBytes)),
                        style = MaterialTheme.typography.bodySmall, color = quiet())
                }
            }
        }
        DropdownMenu(menu, { menu = false }, shape = GfgShapes.field, containerColor = GfgTheme.colors.glassSolid) {
            DropdownMenuItem({ Text(stringResource(R.string.remove_folder)) }, { menu = false; onRemove() })
        }
    }
}

private fun placeIcon(kind: Location.Kind): ImageVector = when (kind) {
    Location.Kind.INTERNAL -> GfgIcons.Phone
    Location.Kind.DOWNLOAD -> GfgIcons.Download
    Location.Kind.DOCUMENTS -> GfgIcons.Document
    Location.Kind.PICTURES -> GfgIcons.Image
    Location.Kind.MOVIES -> GfgIcons.Video
    Location.Kind.MUSIC -> GfgIcons.Music
    Location.Kind.REMOVABLE -> GfgIcons.Card
    Location.Kind.ADDED -> GfgIcons.Folder
}

@Composable
private fun IconBox(icon: ImageVector, tint: androidx.compose.ui.graphics.Color, size: Dp = 40.dp) {
    Box(Modifier.size(size).clip(GfgShapes.field).background(tint.copy(alpha = 0.14f)), contentAlignment = Alignment.Center) {
        Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(size * 0.55f))
    }
}

// ── One folder ───────────────────────────────────────────────────────

/** What the folder screen asks the activity to do. */
class FolderActions(
    val offer: (PendingFiles) -> Unit,
    val addToVault: (List<Item>) -> Unit,
    val open: (Item) -> Unit,
)

internal const val GRID_COLUMNS = 4

@Composable
fun FolderScreen(model: BrowserViewModel, ui: BrowserUi, actions: FolderActions, listState: LazyListState, contentPadding: PaddingValues) {
    LazyColumn(
        state = listState,
        modifier = Modifier.fillMaxSize(),
        contentPadding = screenPadding(contentPadding, titled = true),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        item(key = "trail") { Breadcrumbs(listOf(stringResource(R.string.places)) + ui.trail.map { it.label }) { if (it == 0) model.close() else model.crumb(it - 1) } }
        item(key = "tools") {
            if (ui.selecting) {
                SelectionHeader(model, ui) {
                    // One file: everything that can be done with it (the grid's tiles have no room for a button of their own).
                    ui.selectedItems.singleOrNull()?.takeIf { !it.isDir }?.let { item ->
                        MoreButton(item.name) { model.clearSelection(); model.show(BrowserSheet.Actions(item)) }
                    }
                }
            } else {
                val canAdd = !ui.unreadable && !ui.appPrivate && !ui.inVault
                Toolbar(model, ui, onNewFolder = if (ui.album == null) ({ model.show(BrowserSheet.NewFolder) }) else null, canAdd = canAdd)
            }
        }
        if (ui.searchOpen) {
            item(key = "search") {
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    SearchBox(model, ui, stringResource(R.string.search_here))
                    if (!ui.inTree && ui.album == null) SubfoldersSwitch(ui.subfolders, model::setSubfolders)
                }
            }
        }
        item(key = "filter") {
            ChipRow(
                listOf(Show.ALL to stringResource(R.string.show_all), Show.ENCRYPTED to stringResource(R.string.show_encrypted),
                    Show.NOT_ENCRYPTED to stringResource(R.string.show_not_encrypted)),
                ui.show, model::setShow,
            )
        }
        ui.busy?.let { label -> item(key = "busy") { BusyBanner(label) } }
        when {
            ui.inVault -> item(key = "note") { Note(stringResource(R.string.folder_is_vault)) }
            ui.appPrivate -> item(key = "note") { Note(stringResource(R.string.app_private_folder)) }
            ui.unreadable -> item(key = "note") { Note(stringResource(R.string.folder_unreadable)) }
            ui.shown.isEmpty() -> item(key = "empty") {
                EmptyState(Illustration.Files,
                    stringResource(if (ui.searchOpen && ui.query.isNotBlank()) R.string.nothing_found else R.string.folder_empty_title),
                    stringResource(if (ui.searchOpen && ui.query.isNotBlank()) R.string.nothing_found_body else R.string.folder_empty_body))
            }
            ui.grid -> items(ui.shown.chunked(GRID_COLUMNS), key = { row -> "row-" + row.first().id }) { row ->
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    row.forEach { item ->
                        ItemTile(item, item.id in ui.selected, Modifier.weight(1f), onClick = { model.tap(item, actions.offer, actions.open) }, onLongClick = { model.toggle(item) })
                    }
                    repeat(GRID_COLUMNS - row.size) { Spacer(Modifier.weight(1f)) }
                }
            }
            else -> items(ui.shown, key = { it.id }) { item -> ItemRow(model, ui, item, actions) }
        }
    }
}

/** The path to the folder shown, its last step where the user is; the others lead back. */
@Composable
internal fun Breadcrumbs(steps: List<String>, onCrumb: (Int) -> Unit) {
    Row(Modifier.horizontalScroll(rememberScrollState()), verticalAlignment = Alignment.CenterVertically) {
        steps.forEachIndexed { index, step ->
            if (index > 0) Icon(icon(R.drawable.ic_chevron_right), contentDescription = null, tint = quiet(), modifier = Modifier.size(18.dp))
            val last = index == steps.lastIndex
            Text(step, style = MaterialTheme.typography.labelLarge, maxLines = 1,
                color = if (last) MaterialTheme.colorScheme.onBackground else MaterialTheme.colorScheme.primary,
                modifier = Modifier.clip(GfgShapes.pill).then(if (last) Modifier else Modifier.clickable { onCrumb(index) }).padding(8.dp))
        }
    }
}

/** Search, sort, list or grid, hidden files, and a new folder; [onNewFolder] is null where none can be made, and [canAdd] false while the folder can't be read. */
@Composable
internal fun Toolbar(model: FolderControls, ui: FolderLook, onNewFolder: (() -> Unit)?, canAdd: Boolean = true) {
    var sortMenu by remember { mutableStateOf(false) }
    Row(verticalAlignment = Alignment.CenterVertically) {
        IconButton({ model.openSearch(!ui.searchOpen) }) {
            Icon(icon(if (ui.searchOpen) R.drawable.ic_close else R.drawable.ic_search),
                stringResource(if (ui.searchOpen) R.string.close_search else R.string.search))
        }
        Box {
            IconButton({ sortMenu = true }) { Icon(icon(R.drawable.ic_sort), stringResource(R.string.sort)) }
            DropdownMenu(sortMenu, { sortMenu = false }, shape = GfgShapes.field, containerColor = GfgTheme.colors.glassSolid) {
                listOf(SortBy.NAME to R.string.sort_name, SortBy.DATE to R.string.sort_date, SortBy.SIZE to R.string.sort_size).forEach { (sort, label) ->
                    DropdownMenuItem(
                        { Text(stringResource(label)) },
                        { sortMenu = false; model.setSort(sort) },
                        trailingIcon = if (ui.sort == sort) ({ Icon(icon(R.drawable.ic_check_circle), null, tint = MaterialTheme.colorScheme.primary) }) else null,
                        modifier = Modifier.semantics { selected = ui.sort == sort },
                    )
                }
            }
        }
        IconButton({ model.setGrid(!ui.grid) }) {
            Icon(if (ui.grid) GfgIcons.List else GfgIcons.Grid, stringResource(if (ui.grid) R.string.view_list else R.string.view_grid))
        }
        IconButton({ model.setShowHidden(!ui.showHidden) }, Modifier.semantics { stateDescription = if (ui.showHidden) "On" else "Off" }) {
            Icon(if (ui.showHidden) GfgIcons.Visible else GfgIcons.Hidden, stringResource(R.string.show_hidden),
                tint = if (ui.showHidden) MaterialTheme.colorScheme.primary else quiet())
        }
        if (onNewFolder != null) {
            IconButton(onNewFolder, enabled = canAdd) {
                Icon(GfgIcons.FolderAdd, stringResource(R.string.new_folder))
            }
        }
        Spacer(Modifier.weight(1f))
        Text(pluralStringResource(R.plurals.item_count, ui.shown.size, ui.shown.size), style = MaterialTheme.typography.bodySmall, color = quiet())
    }
}

@Composable
internal fun SearchBox(model: FolderControls, ui: FolderLook, label: String) = GfgTextField(ui.query, model::setQuery, label, Modifier.fillMaxWidth())

@Composable
private fun SubfoldersSwitch(on: Boolean, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().clip(GfgShapes.field).clickable { onChange(!on) }.padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(stringResource(R.string.search_subfolders), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
        GfgSwitch(on, null)
    }
}

@Composable
private fun Note(text: String) {
    TintedCard(Modifier.fillMaxWidth(), color = Status.attentionCard) {
        Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(GfgIcons.Info, contentDescription = null, tint = Status.attention)
            Spacer(Modifier.width(12.dp))
            Text(text, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

@Composable
private fun ItemRow(model: BrowserViewModel, ui: BrowserUi, item: Item, actions: FolderActions) {
    FileRow(
        item,
        onClick = { model.tap(item, actions.offer, actions.open) },
        onClickLabel = if (item.encrypted) stringResource(R.string.decrypt) else stringResource(R.string.open_folder, item.name),
        onLongClick = { model.toggle(item) },
        picked = item.id in ui.selected,
        button = if (item.isDir) null else ({ MoreButton(item.name) { model.show(BrowserSheet.Actions(item)) } }),
    )
}

/** The three dots of the file or folder [name]. */
@Composable
internal fun MoreButton(name: String, onClick: () -> Unit) {
    IconButton(onClick) { Icon(icon(R.drawable.ic_more_vert), stringResource(R.string.more_actions_for, name), tint = quiet()) }
}

/** A file or folder in a list, on the phone or in a vault: its picture, name, and facts, with its [button] at the end. */
@Composable
fun FileRow(
    item: Item,
    onClick: () -> Unit,
    onClickLabel: String,
    onLongClick: (() -> Unit)? = null,
    picked: Boolean = false,
    pictures: PictureCache = phonePictures,
    button: (@Composable () -> Unit)? = null,
) {
    TintedCard(
        Modifier.fillMaxWidth().itemSemantics(item, picked),
        onClick = onClick,
        onClickLabel = onClickLabel,
        onLongClick = onLongClick,
        color = if (picked) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceContainerLow,
    ) {
        Row(Modifier.padding(start = 10.dp, end = if (button == null) 10.dp else 2.dp, top = 8.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Box { Preview(item, 40.dp, pictures); if (item.encrypted) LockMark(Modifier.align(Alignment.BottomEnd)) }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(item.name, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(meta(item), style = MaterialTheme.typography.bodySmall, color = quiet(), maxLines = 1)
            }
            if (item.encrypted) MethodTag(item.name)
            button?.invoke()
        }
    }
}

/** A file or folder in a grid, on the phone or in a vault. */
@Composable
internal fun ItemTile(item: Item, picked: Boolean, modifier: Modifier, pictures: PictureCache = phonePictures, onClick: () -> Unit, onLongClick: () -> Unit) {
    TintedCard(
        modifier.itemSemantics(item, picked),
        onClick = onClick,
        onLongClick = onLongClick,
        color = if (picked) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceContainerLow,
    ) {
        Column(Modifier.padding(6.dp)) {
            Box(Modifier.fillMaxWidth().aspectRatio(1f), contentAlignment = Alignment.Center) {
                Preview(item, null, pictures)
                if (item.encrypted) LockMark(Modifier.align(Alignment.BottomEnd))
            }
            Spacer(Modifier.height(4.dp))
            Text(item.name, style = MaterialTheme.typography.labelSmall, textAlign = TextAlign.Center, minLines = 2, maxLines = 2,
                overflow = TextOverflow.Ellipsis, modifier = Modifier.fillMaxWidth())
        }
    }
}

/** A video, song, or picture as a wide card, as Media Downloader's Library shows them; [button] is its three dots. */
@Composable
internal fun MediaCard(item: Item, picked: Boolean, modifier: Modifier, pictures: PictureCache, onClick: () -> Unit, onLongClick: () -> Unit,
                       button: @Composable () -> Unit) {
    TintedCard(
        modifier.itemSemantics(item, picked),
        onClick = onClick,
        onLongClick = onLongClick,
        color = if (picked) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceContainerLow,
    ) {
        Box(Modifier.padding(6.dp).fillMaxWidth().aspectRatio(16f / 9f)) { Preview(item, null, pictures) }
        Column(Modifier.padding(start = 12.dp, end = 2.dp)) {
            Text(item.name.substringBeforeLast('.'), style = MaterialTheme.typography.titleSmall, minLines = 2, maxLines = 2, overflow = TextOverflow.Ellipsis,
                modifier = Modifier.padding(end = 10.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(meta(item), style = MaterialTheme.typography.bodySmall, color = quiet(), maxLines = 1, overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f))
                button()
            }
        }
    }
}

/** What TalkBack says about an entry: its kind, whether it is encrypted, and whether it is selected. */
@Composable
private fun Modifier.itemSemantics(item: Item, picked: Boolean): Modifier {
    val kind = stringResource(when {
        item.isDir -> R.string.kind_folder
        item.encrypted -> R.string.kind_encrypted
        else -> R.string.kind_file
    })
    val selectedText = stringResource(R.string.item_selected)
    return semantics {
        stateDescription = if (picked) "$kind, $selectedText" else kind
        selected = picked
    }
}

/** The teal lock badge on an encrypted entry. */
@Composable
private fun LockMark(modifier: Modifier = Modifier) {
    Box(modifier.size(20.dp).clip(GfgShapes.pill).background(Status.protected), contentAlignment = Alignment.Center) {
        Icon(GfgIcons.Lock, contentDescription = null, tint = MaterialTheme.colorScheme.surface, modifier = Modifier.size(12.dp))
    }
}

/** "GCM" or "ChaCha" (or "v1" for 3.1's files), in monospace. */
@Composable
private fun MethodTag(name: String) {
    val lower = name.lowercase(Locale.ROOT)
    val tag = when {
        lower.endsWith(Algorithm.CHACHA.extension) -> "ChaCha"
        lower.endsWith(".gfglck") -> "v1"
        else -> "GCM"
    }
    Text(tag, style = MaterialTheme.typography.labelSmall, fontFamily = FontFamily.Monospace, color = Status.protected,
        modifier = Modifier.clip(GfgShapes.pill).background(Status.protected.copy(alpha = 0.14f)).padding(horizontal = 8.dp, vertical = 2.dp))
}

/** A line of facts under a name: a folder's item count or a file's size, and the date. */
@Composable
private fun meta(item: Item): String {
    val context = LocalContext.current
    val first = when {
        item.isDir && item.childCount >= 0 -> pluralStringResource(R.plurals.item_count, item.childCount, item.childCount)
        !item.isDir && item.size >= 0 -> Formatter.formatShortFileSize(context, item.size)
        else -> ""
    }
    val date = if (item.modifiedMs > 0) DateUtils.formatDateTime(context, item.modifiedMs, DateUtils.FORMAT_SHOW_DATE or DateUtils.FORMAT_ABBREV_MONTH) else ""
    return listOf(first, date).filter { it.isNotEmpty() }.joinToString(DOT)
}

// ── Selection ────────────────────────────────────────────────────────

/** What can be done with a selection, in the navigation bar's place and size, so it covers nothing more. */
@Composable
internal fun ActionBar(actions: @Composable RowScope.() -> Unit) {
    GlassSurface(
        Modifier.navigationBarsPadding().padding(horizontal = SCREEN_EDGE, vertical = NAV_BAR_GAP).fillMaxWidth().height(NAV_BAR_HEIGHT),
        shape = GfgShapes.pill,
        shadow = 18.dp,
    ) {
        Row(Modifier.fillMaxSize().padding(horizontal = 6.dp), content = actions)
    }
}

/** The bar for files selected in a folder of the phone. */
@Composable
fun SelectionBar(model: BrowserViewModel, ui: BrowserUi, actions: FolderActions) {
    val items = ui.selectedItems
    ActionBar {
        BarAction(GfgIcons.Lock, R.string.encrypt, enabled = items.any { it.isDir || !it.encrypted }) { model.gather(Mode.ENCRYPT, items, actions.offer) }
        BarAction(GfgIcons.LockOpen, R.string.decrypt, enabled = items.any { it.isDir || it.encrypted }) { model.gather(Mode.DECRYPT, items, actions.offer) }
        BarAction(GfgIcons.Shield, R.string.vault) { actions.addToVault(items) }
        BarAction(GfgIcons.SelectAll, R.string.show_all, onClick = model::selectAll)
        BarAction(GfgIcons.Delete, R.string.delete, danger = true) { model.askDelete(items) }
    }
}

@Composable
internal fun RowScope.BarAction(icon: ImageVector, label: Int, enabled: Boolean = true, danger: Boolean = false, onClick: () -> Unit) {
    val scheme = MaterialTheme.colorScheme
    val tint = (if (danger) scheme.error else scheme.primary).copy(alpha = if (enabled) 1f else 0.38f)
    Column(
        Modifier.weight(1f).fillMaxHeight().clip(GfgShapes.pill).clickable(enabled = enabled, role = Role.Button, onClick = onClick),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(22.dp))
        Text(stringResource(label), style = MaterialTheme.typography.labelMedium, maxLines = 1,
            color = if (danger) tint else scheme.onSurface.copy(alpha = if (enabled) 1f else 0.38f))
    }
}

/** The toolbar's place while files are selected: how many, a way out, and with one selected its [more] menu. */
@Composable
internal fun SelectionHeader(model: FolderControls, ui: FolderLook, more: @Composable () -> Unit) {
    Row(Modifier.heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
        IconButton(model::clearSelection) { Icon(icon(R.drawable.ic_close), stringResource(R.string.clear_selection)) }
        Text(selectedText(ui), style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
        more()
    }
}

/** "4 selected". */
@Composable
fun selectedText(ui: FolderLook): String = pluralStringResource(R.plurals.selected_count, ui.selected.size, ui.selected.size)

// ── Sheets and dialogs ───────────────────────────────────────────────

/** The sheet or dialog [ui] asks for. */
@Composable
fun BrowserSheets(model: BrowserViewModel, ui: BrowserUi, actions: FolderActions, vaults: List<VaultInfo>,
                  onVault: (VaultInfo, List<Item>) -> Unit) {
    when (val sheet = ui.sheet) {
        null -> Unit
        is BrowserSheet.Actions -> ActionsSheet(model, sheet.item, actions)
        is BrowserSheet.Details -> DetailsDialog(model, sheet.item)
        is BrowserSheet.Rename -> NameDialog(stringResource(R.string.rename), sheet.item.name) { name ->
            model.show(null)
            if (name != null && name != sheet.item.name) model.rename(sheet.item, name)
        }
        BrowserSheet.NewFolder -> NameDialog(stringResource(R.string.new_folder), "") { name ->
            model.show(null)
            if (name != null) model.newFolder(name)
        }
        is BrowserSheet.Delete -> DeleteDialog(sheet.items, sheet.vault, onDelete = { model.delete(sheet.items) }, onCancel = { model.show(null) })
        is BrowserSheet.AddToVault -> VaultPickerSheet(vaults, onPick = { onVault(it, sheet.items); model.show(null) }, onDismiss = { model.show(null) })
    }
}

@Composable
private fun ActionsSheet(model: BrowserViewModel, item: Item, actions: FolderActions) {
    val context = LocalContext.current
    val close = { model.show(null) }
    GlassSheet(close) {
        Column(Modifier.padding(vertical = 16.dp).navigationBarsPadding()) {
            Row(Modifier.padding(horizontal = 20.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Preview(item, 48.dp)
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text(item.name, style = MaterialTheme.typography.titleMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Text(meta(item), style = MaterialTheme.typography.bodySmall, color = quiet())
                }
            }
            if (item.encrypted) {
                SheetAction(GfgIcons.LockOpen, R.string.decrypt) { model.gather(Mode.DECRYPT, listOf(item), actions.offer) }
            } else {
                SheetAction(GfgIcons.Lock, R.string.encrypt) { model.gather(Mode.ENCRYPT, listOf(item), actions.offer) }
            }
            SheetAction(GfgIcons.Shield, R.string.add_to_vault) { close(); actions.addToVault(listOf(item)) }
            if (!item.encrypted && FileKind.of(item) != FileKind.APP) SheetAction(GfgIcons.OpenOutside, R.string.open_with) { close(); openItem(context, model, item, ask = true) }
            SheetAction(GfgIcons.Share, R.string.share) { close(); share(context, model, item) }
            SheetAction(GfgIcons.Edit, R.string.rename) { model.show(BrowserSheet.Rename(item)) }
            SheetAction(GfgIcons.Info, R.string.details) { model.show(BrowserSheet.Details(item)) }
            SheetAction(GfgIcons.Delete, R.string.delete, danger = true) { model.askDelete(listOf(item)) }
        }
    }
}

@Composable
private fun SheetAction(icon: ImageVector, label: Int, danger: Boolean = false, onClick: () -> Unit) {
    val tint = if (danger) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 24.dp, vertical = 14.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(icon, contentDescription = null, tint = tint)
        Spacer(Modifier.width(20.dp))
        Text(stringResource(label), style = MaterialTheme.typography.bodyLarge, color = if (danger) tint else MaterialTheme.colorScheme.onSurface)
    }
}

@Composable
private fun DetailsDialog(model: BrowserViewModel, item: Item) {
    val context = LocalContext.current
    GlassDialog(
        onDismiss = { model.show(null) },
        title = item.name,
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Detail(stringResource(R.string.detail_where), model.pathOf(item), mono = true)
                if (!item.isDir && item.size >= 0) Detail(stringResource(R.string.detail_size), Formatter.formatFileSize(context, item.size))
                if (item.modifiedMs > 0) Detail(stringResource(R.string.detail_modified),
                    DateUtils.formatDateTime(context, item.modifiedMs, DateUtils.FORMAT_SHOW_DATE or DateUtils.FORMAT_SHOW_TIME or DateUtils.FORMAT_SHOW_YEAR))
                Detail(stringResource(R.string.detail_type), if (item.isDir) stringResource(R.string.kind_folder) else mimeOf(item.name))
                if (item.encrypted) {
                    CipherChip(if (item.name.lowercase(Locale.ROOT).endsWith(Algorithm.CHACHA.extension)) Algorithm.CHACHA else Algorithm.GCM)
                }
            }
        },
        buttons = { PillButton(stringResource(R.string.done), { model.show(null) }) },
    )
}

@Composable
private fun Detail(label: String, value: String, mono: Boolean = false) {
    Column {
        Text(label, style = MaterialTheme.typography.labelMedium, color = quiet())
        Text(value, style = MaterialTheme.typography.bodyMedium, fontFamily = if (mono) FontFamily.Monospace else null)
    }
}

/** Deleting always asks first, with the count, and says it can't be undone (there is no recycle bin). */
@Composable
private fun DeleteDialog(items: List<Item>, vault: Boolean, onDelete: () -> Unit, onCancel: () -> Unit) {
    val folders = items.count { it.isDir }
    GlassDialog(
        onDismiss = onCancel,
        title = pluralStringResource(R.plurals.delete_items_title, items.size, items.size),
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(stringResource(if (folders > 0) R.string.delete_items_body_folders else R.string.delete_items_body), style = MaterialTheme.typography.bodyMedium)
                if (vault) Text(stringResource(R.string.delete_holds_vault), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error)
            }
        },
        buttons = {
            PillButton(stringResource(R.string.cancel), onCancel, kind = PillKind.Ghost)
            PillButton(stringResource(R.string.delete_for_good), onDelete, kind = PillKind.Danger, icon = GfgIcons.Delete)
        },
    )
}

/** The vaults to add files to: open ones take them now, locked ones after their unlock. */
@Composable
private fun VaultPickerSheet(vaults: List<VaultInfo>, onPick: (VaultInfo) -> Unit, onDismiss: () -> Unit) {
    GlassSheet(onDismiss) {
        Column(Modifier.padding(vertical = 16.dp).navigationBarsPadding()) {
            Text(stringResource(R.string.add_to_vault), style = MaterialTheme.typography.headlineSmall, modifier = Modifier.padding(horizontal = 24.dp, vertical = 8.dp))
            val usable = vaults.filter { it.available }
            if (usable.isEmpty()) {
                Text(stringResource(R.string.no_vaults_to_add), style = MaterialTheme.typography.bodyMedium, color = quiet(),
                    modifier = Modifier.padding(horizontal = 24.dp, vertical = 8.dp))
            }
            usable.forEach { vault ->
                Row(Modifier.fillMaxWidth().clickable { onPick(vault) }.padding(horizontal = 24.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                    LockBadge(vault.open)
                    Spacer(Modifier.width(16.dp))
                    Column(Modifier.weight(1f)) {
                        Text(vault.name, style = MaterialTheme.typography.titleSmall)
                        Text(stringResource(if (vault.open) R.string.vault_open_now else R.string.vault_unlock_first), style = MaterialTheme.typography.bodySmall,
                            color = quiet())
                    }
                }
            }
        }
    }
}

// ── Other apps ───────────────────────────────────────────────────────

/** The address another app can read [item] through: a FileProvider one for paths, the document itself otherwise. */
fun shareable(context: Context, model: BrowserViewModel, item: Item): Uri =
    model.fileOf(item)?.let { FileProvider.getUriForFile(context, "${context.packageName}.files", it) } ?: item.id.toUri()

/**
 * Open [item] (see [Opener]), with the files of the folder around it for the viewer and players to step through;
 * with [ask], in an app chosen for this time.
 */
fun openItem(context: Context, model: BrowserViewModel, item: Item, ask: Boolean = false) {
    if (FileKind.of(item) == FileKind.APP) return model.show(BrowserSheet.Actions(item)) // gfgLock doesn't install apps
    val shown = model.ui.value.shown.filter { !it.isDir && Playable.inMediaDownloader(it.name) }
    val neighbours = Playable.around(if (item in shown) shown else listOf(item), item, Item::name).map { it to OpenFile(shareable(context, model, it), it.name) }
    val file = neighbours.first { it.first == item }.second
    val all = neighbours.map { it.second }
    val opened = if (ask) Opener.openWith(context, file, all, keepReading = true) else Opener.open(context, file, all, keepReading = true)
    if (!opened) model.say(context.getString(R.string.no_app_opens))
}

private fun share(context: Context, model: BrowserViewModel, item: Item) {
    val intent = Intent(Intent.ACTION_SEND).setType(mimeOf(item.name)).putExtra(Intent.EXTRA_STREAM, shareable(context, model, item))
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    context.startActivity(Intent.createChooser(intent, item.name))
}

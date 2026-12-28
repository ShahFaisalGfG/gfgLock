// FolderLook.kt - how a folder is shown, on the phone or in a vault: what the toolbar, the search box,
// the selection header, and the grid's tiles read, and what they change.

package io.github.shahfaisalgfg.gfglock.ui

import io.github.shahfaisalgfg.gfglock.browse.Item
import io.github.shahfaisalgfg.gfglock.browse.SortBy

/** What is shown of a folder, and how. */
interface FolderLook {
    val shown: List<Item>
    val sort: SortBy
    val grid: Boolean
    val showHidden: Boolean
    val searchOpen: Boolean
    val query: String

    /** The ids of the selected entries. */
    val selected: Set<String>

    val selecting: Boolean get() = selected.isNotEmpty()
}

/** Changes what a [FolderLook] says. */
interface FolderControls {
    fun openSearch(open: Boolean)
    fun setQuery(query: String)
    fun setSort(sort: SortBy)
    fun setGrid(on: Boolean)
    fun setShowHidden(on: Boolean)
    fun toggle(item: Item)
    fun selectAll()
    fun clearSelection()
}

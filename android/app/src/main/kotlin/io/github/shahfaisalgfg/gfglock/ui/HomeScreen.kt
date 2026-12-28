// HomeScreen.kt - the Files tab: the security status hero, Encrypt and Decrypt tiles that open the
// system picker, and the file browser's places and recent files.

package io.github.shahfaisalgfg.gfglock.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.SCREEN_EDGE
import com.gfgroyal.kit.ShapeTile
import com.gfgroyal.kit.staggeredEntrance
import io.github.shahfaisalgfg.gfglock.R

@Composable
fun HomeScreen(
    listState: LazyListState,
    contentPadding: PaddingValues,
    onEncrypt: () -> Unit,
    onDecrypt: () -> Unit,
    status: @Composable (Modifier) -> Unit,
    browser: LazyListScope.() -> Unit,
) {
    LazyColumn(
        state = listState,
        modifier = Modifier.fillMaxSize(),
        contentPadding = screenPadding(contentPadding),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        item(key = "status") { status(Modifier.fillMaxWidth().staggeredEntrance(0)) }
        item(key = "pick") {
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                ActionTile(GfgIcons.Lock, R.string.encrypt, onEncrypt, Modifier.weight(1f))
                ActionTile(GfgIcons.LockOpen, R.string.decrypt, onDecrypt, Modifier.weight(1f))
            }
        }
        browser()
    }
}

/** The list padding every tab shares: the kit's edge at the sides, clear of the status bar (with a gap, unless the page starts with a title) and the floating bar. */
fun screenPadding(content: PaddingValues, titled: Boolean = false) = PaddingValues(
    start = SCREEN_EDGE,
    end = SCREEN_EDGE,
    top = content.calculateTopPadding() + if (titled) 0.dp else 8.dp,
    bottom = content.calculateBottomPadding(),
)

@Composable
private fun ActionTile(icon: ImageVector, title: Int, onClick: () -> Unit, modifier: Modifier) {
    ShapeTile(selected = false, onClick = onClick, modifier = modifier, role = Role.Button, contentPadding = PaddingValues(horizontal = 14.dp, vertical = 12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Icon(icon, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
            Text(stringResource(title), style = MaterialTheme.typography.titleSmall)
        }
    }
}

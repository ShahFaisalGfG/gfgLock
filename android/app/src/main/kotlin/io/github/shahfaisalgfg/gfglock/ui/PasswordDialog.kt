// PasswordDialog.kt - the password for a batch: typed twice to encrypt, with the desktop's strength
// meter as advice; once to decrypt. The first step of BatchDialog, which also chooses where results go
// and whether originals are deleted.

package io.github.shahfaisalgfg.gfglock.ui

import androidx.compose.animation.animateColorAsState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.gfgroyal.kit.GfgMotion
import com.gfgroyal.kit.GfgShapes
import com.gfgroyal.kit.GfgSwitch
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import com.gfgroyal.kit.SegmentedPill
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.files.Mode
import io.github.shahfaisalgfg.gfglock.files.Passwords

/**
 * What a batch may choose. [home] is where results go without a folder of the user's (next to the
 * originals, or Download), null where neither can be written; [folderName] is the folder they chose, if
 * any. Deleting is offered only when some original can be deleted ([canDelete]).
 */
class BatchChoices(
    val home: Destination?,
    val folderName: String?,
    val onPickFolder: () -> Unit,
    val canDelete: Boolean,
    val deleteByDefault: Boolean,
)

/** The dialog's first step; [onStart] gets the password, where results go, and whether originals are deleted. */
@Composable
fun passwordParts(pending: PendingFiles, choices: BatchChoices, onStart: (String, Destination, Boolean) -> Unit, onCancel: () -> Unit): DialogParts {
    val encrypting = pending.mode == Mode.ENCRYPT
    var password by rememberSaveable { mutableStateOf("") }
    var confirm by rememberSaveable { mutableStateOf("") }
    var confirmFinished by remember { mutableStateOf(false) }
    // A folder chosen in Settings, or just now from this dialog, is where results go.
    var place by rememberSaveable(choices.folderName) {
        mutableStateOf(if (choices.folderName != null) Destination.FOLDER else choices.home ?: Destination.FOLDER)
    }
    var delete by rememberSaveable { mutableStateOf(choices.deleteByDefault) }
    val problem = Passwords.blocker(pending.mode, password, confirm, confirmFinished)
    val focus = remember { FocusRequester() }
    val submit = {
        confirmFinished = true
        if (Passwords.blocker(pending.mode, password, confirm) == "") {
            if (place == Destination.FOLDER && choices.folderName == null) choices.onPickFolder() else onStart(password, place, delete && choices.canDelete)
        }
    }
    return DialogParts(
        onDismiss = onCancel,
        title = stringResource(if (encrypting) R.string.encrypt_files else R.string.decrypt_files),
        text = {
            LaunchedEffect(Unit) { focus.requestFocus() }
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(pluralStringResource(R.plurals.file_count, pending.sources.size, pending.sources.size),
                    style = MaterialTheme.typography.bodyMedium, color = quiet())
                PasswordField(password, { password = it }, stringResource(R.string.password), Modifier.focusRequester(focus),
                    last = !encrypting, onDone = submit)
                if (encrypting) {
                    StrengthMeter(password)
                    PasswordField(confirm, { confirm = it }, stringResource(R.string.password_again),
                        isError = Passwords.mismatch(password, confirm, confirmFinished), onDone = submit)
                }
                if (problem.isNotEmpty() && (password.isNotEmpty() || confirmFinished)) {
                    Text(problem, style = MaterialTheme.typography.bodySmall,
                        color = if (Passwords.mismatch(password, confirm, confirmFinished)) MaterialTheme.colorScheme.error else quiet())
                }
                Text(stringResource(R.string.save_to), style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(top = 4.dp))
                SegmentedPill(
                    listOfNotNull(
                        choices.home?.let { it to stringResource(if (it == Destination.SAME_FOLDER) R.string.same_folder else R.string.place_download) },
                        Destination.FOLDER to (choices.folderName ?: stringResource(R.string.choose_folder)),
                    ),
                    place, { if (it == Destination.FOLDER && choices.folderName == null) choices.onPickFolder() else place = it },
                    Modifier.fillMaxWidth(), onGlass = true,
                )
                if (choices.canDelete) {
                    Row(Modifier.fillMaxWidth().clip(GfgShapes.field).toggleable(delete, role = Role.Switch) { delete = it }.padding(vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        Text(stringResource(if (encrypting) R.string.delete_originals else R.string.delete_encrypted),
                            style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                        GfgSwitch(delete, null)
                    }
                }
            }
        },
        buttons = {
            PillButton(stringResource(R.string.cancel), onCancel, kind = PillKind.Ghost)
            PillButton(stringResource(if (encrypting) R.string.encrypt else R.string.decrypt), submit, enabled = problem.isEmpty())
        },
    )
}

/** The desktop's strength meter: a bar in the strength's colour and its name, with advice when weak. Hidden until something is typed. */
@Composable
fun StrengthMeter(password: String) {
    if (password.isEmpty()) return
    val strength = Passwords.strength(password)
    val color by animateColorAsState(strengthColor(strength), GfgMotion.fade(), label = "strength")
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        LinearProgressIndicator(
            progress = { strength / 5f },
            color = color,
            trackColor = MaterialTheme.colorScheme.surfaceContainerHighest,
            drawStopIndicator = {},
            modifier = Modifier.fillMaxWidth().height(6.dp).clip(GfgShapes.pill),
        )
        Text(Passwords.STRENGTH_NAMES[strength] + if (strength in 1..2) ". " + Passwords.WEAK_HINT else "",
            style = MaterialTheme.typography.bodySmall, color = quiet())
    }
}

@Composable
private fun strengthColor(strength: Int): Color = when (strength) {
    0, 1 -> MaterialTheme.colorScheme.error
    2 -> Color(0xFFD97706)
    3 -> Color(0xFFCA8A04)
    else -> Color(0xFF16A34A)
}

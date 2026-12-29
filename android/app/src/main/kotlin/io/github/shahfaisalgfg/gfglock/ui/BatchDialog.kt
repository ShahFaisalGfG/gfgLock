// BatchDialog.kt - encrypting and decrypting from start to end in one dialog, over whatever screen the
// files were picked on: the password, then how far it has got, then, only when something went wrong,
// what and why. A batch that worked closes it, and the screen says so in a message.

package io.github.shahfaisalgfg.gfglock.ui

import android.content.res.Resources
import android.os.SystemClock
import android.text.format.Formatter
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.gfgroyal.kit.DOT
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GfgShapes
import com.gfgroyal.kit.GlassDialog
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.files.BatchProgress
import io.github.shahfaisalgfg.gfglock.files.BatchState
import io.github.shahfaisalgfg.gfglock.files.FileResult
import io.github.shahfaisalgfg.gfglock.files.Mode
import io.github.shahfaisalgfg.gfglock.files.Outcome

/** What the one dialog shows at each step. */
class DialogParts(
    val title: String,
    val onDismiss: () -> Unit,
    val text: @Composable () -> Unit,
    val buttons: @Composable () -> Unit,
)

/**
 * The dialog for the files in [pending] (with its [choices]) and then for the [batch] they become; nothing
 * while there is neither. [onRetry] asks for the password again for the files that failed.
 */
@Composable
fun BatchDialog(
    pending: PendingFiles?,
    choices: BatchChoices?,
    batch: BatchState,
    onStart: (String, Destination, Boolean) -> Unit,
    onCancel: () -> Unit,
    onStop: () -> Unit,
    onRetry: (BatchState.Finished) -> Unit,
    onClose: () -> Unit,
) {
    // Hiding lasts for the batch that was hidden.
    var hidden by remember(batch is BatchState.Running) { mutableStateOf(false) }
    val parts = when {
        batch is BatchState.Running -> if (hidden) null else runningParts(batch, onHide = { hidden = true }, onStop = onStop)
        batch is BatchState.Finished -> if (batch.wentWell) null else problemParts(batch, onRetry = { onRetry(batch) }, onClose = onClose)
        pending != null && choices != null -> key(pending) { passwordParts(pending, choices, onStart, onCancel) }
        else -> null
    } ?: return
    GlassDialog(onDismiss = parts.onDismiss, title = parts.title, text = parts.text, buttons = parts.buttons)
}

/** "Encrypted 3 files", "Stopped": what the screen says once a batch [BatchState.Finished.wentWell]. */
fun BatchState.Finished.summary(resources: Resources): String {
    val done = results.count { it.outcome == Outcome.DONE }
    return when {
        done < results.size -> resources.getString(R.string.stopped)
        mode == Mode.ENCRYPT -> resources.getQuantityString(R.plurals.encrypted_files, done, done)
        else -> resources.getQuantityString(R.plurals.decrypted_files, done, done)
    }
}

@Composable
private fun runningParts(state: BatchState.Running, onHide: () -> Unit, onStop: () -> Unit) = DialogParts(
    title = stringResource(if (state.mode == Mode.ENCRYPT) R.string.encrypting else R.string.decrypting),
    onDismiss = {}, // a tap beside it must not hide work under way; Hide does
    text = {
        val progress = state.progress
        if (progress == null) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                ShieldLoader(size = 40.dp)
                Spacer(Modifier.width(16.dp))
                Text(stringResource(R.string.securing), style = MaterialTheme.typography.bodyLarge)
            }
        } else {
            FileProgress(progress)
        }
    },
    buttons = {
        PillButton(stringResource(R.string.hide), onHide, kind = PillKind.Ghost)
        PillButton(stringResource(if (state.stopping) R.string.stopping else R.string.stop), onStop, kind = PillKind.Tonal, enabled = !state.stopping)
    },
)

@Composable
private fun FileProgress(progress: BatchProgress) {
    val file = if (progress.size > 0) (progress.done.toFloat() / progress.size).coerceIn(0f, 1f) else 0f
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(progress.name, style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.MiddleEllipsis)
        LinearProgressIndicator(
            progress = { (progress.index + file) / progress.total },
            drawStopIndicator = {},
            gapSize = 0.dp,
            modifier = Modifier.fillMaxWidth().height(6.dp).clip(GfgShapes.pill),
        )
        val count = if (progress.total > 1) stringResource(R.string.count_of, progress.index + 1, progress.total) else null
        Text(listOfNotNull(count, rememberSpeed(progress)).joinToString(DOT), style = MaterialTheme.typography.bodyMedium, color = quiet())
    }
}

/** Bytes per second over the last second or so, as "12 MB/s"; null until there is a second of it. */
@Composable
private fun rememberSpeed(progress: BatchProgress): String? {
    val context = LocalContext.current
    var sampleAt by remember(progress.index) { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    var sampleDone by remember(progress.index) { mutableLongStateOf(progress.done) }
    var shown by remember(progress.index) { mutableStateOf<String?>(null) }
    val now = SystemClock.elapsedRealtime()
    if (now - sampleAt >= 1_000 && progress.done > sampleDone) {
        val perSecond = (progress.done - sampleDone) * 1_000 / (now - sampleAt)
        shown = Formatter.formatShortFileSize(context, perSecond) + "/s"
        sampleAt = now
        sampleDone = progress.done
    }
    return shown
}

@Composable
private fun problemParts(state: BatchState.Finished, onRetry: () -> Unit, onClose: () -> Unit): DialogParts {
    val done = state.results.count { it.outcome == Outcome.DONE }
    val encrypting = state.mode == Mode.ENCRYPT
    val title = when {
        done > 0 -> stringResource(if (encrypting) R.string.encrypted_count else R.string.decrypted_count, done, state.results.size)
        else -> stringResource(if (encrypting) R.string.encrypt_failed else R.string.decrypt_failed)
    }
    return DialogParts(
        title = title,
        onDismiss = onClose,
        text = {
            LazyColumn(Modifier.heightIn(max = 320.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                items(state.results.filter { it.outcome != Outcome.DONE || it.reason != null }) { Problem(it) }
            }
        },
        buttons = {
            PillButton(stringResource(R.string.close), onClose, kind = PillKind.Ghost)
            if (state.results.any { it.outcome == Outcome.FAILED }) PillButton(stringResource(R.string.try_again), onRetry)
        },
    )
}

/** One file that wasn't done, and why. */
@Composable
private fun Problem(result: FileResult) {
    val failed = result.outcome == Outcome.FAILED
    val tint = if (failed) MaterialTheme.colorScheme.error else quiet()
    Row {
        Icon(if (failed) GfgIcons.Error else GfgIcons.Info, contentDescription = null, tint = tint, modifier = Modifier.padding(top = 2.dp).size(20.dp))
        Spacer(Modifier.width(12.dp))
        Column {
            Text(result.name, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.MiddleEllipsis)
            result.reason?.let { Text(it.sentence, style = MaterialTheme.typography.bodyMedium, color = tint) }
        }
    }
}

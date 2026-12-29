// Security.kt - what makes gfgLock read as a security app at a glance: the status hero (are vaults
// locked, when the open ones lock themselves), the security checkup, the faint hex grid over the
// aurora, the cipher chip and "Screenshots blocked" pill, the shield loader, and screens kept out of
// screenshots and the recent apps list.

package io.github.shahfaisalgfg.gfglock.ui

import android.view.Window
import android.view.WindowManager
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.gfgroyal.kit.GfgIcons
import com.gfgroyal.kit.GfgShapes
import com.gfgroyal.kit.GfgTheme
import com.gfgroyal.kit.HeroCard
import com.gfgroyal.kit.PillButton
import com.gfgroyal.kit.PillKind
import io.github.shahfaisalgfg.gfglock.R
import io.github.shahfaisalgfg.gfglock.Settings
import io.github.shahfaisalgfg.gfglock.browse.Check
import io.github.shahfaisalgfg.gfglock.browse.CheckItem
import io.github.shahfaisalgfg.gfglock.browse.Checkup
import io.github.shahfaisalgfg.gfglock.format.Algorithm
import io.github.shahfaisalgfg.gfglock.vaults.VaultInfo
import kotlin.math.sqrt
import kotlinx.coroutines.delay

// ── Screenshots and recent apps ──────────────────────────────────────

/** Turn FLAG_SECURE on [window] on or off: its content stays out of screenshots, recordings, and the recent apps list. */
fun secureWindow(window: Window?, on: Boolean) {
    if (on) window?.addFlags(WindowManager.LayoutParams.FLAG_SECURE) else window?.clearFlags(WindowManager.LayoutParams.FLAG_SECURE)
}

/** Keep [window] secure while this is shown; afterwards it follows the app-wide setting again. */
@Composable
fun SecureWhileShown(window: Window?) {
    val context = LocalContext.current
    DisposableEffect(window) {
        secureWindow(window, true)
        onDispose { secureWindow(window, Settings(context).secureWindows) }
    }
}

/** A small pill saying this screen can't be captured. */
@Composable
fun SecurePill(modifier: Modifier = Modifier, onHero: Boolean = false) {
    val color = if (onHero) Status.protectedOnHero else Status.protected
    StatusPill(stringResource(R.string.screenshots_blocked), GfgIcons.Shield, color, modifier)
}

/** The cipher a file or vault is sealed with, as a chip: "AES-256-GCM • Argon2id". */
@Composable
fun CipherChip(algorithm: Algorithm, modifier: Modifier = Modifier, onHero: Boolean = false) {
    val name = stringResource(if (algorithm == Algorithm.CHACHA) R.string.cipher_chacha else R.string.cipher_gcm)
    StatusPill(name, GfgIcons.Lock, if (onHero) Status.protectedOnHero else Status.protected, modifier, mono = true)
}

@Composable
private fun StatusPill(text: String, icon: ImageVector, color: Color, modifier: Modifier, mono: Boolean = false) {
    Row(
        modifier.clip(GfgShapes.pill).background(color.copy(alpha = 0.16f)).padding(horizontal = 10.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Icon(icon, contentDescription = null, tint = color, modifier = Modifier.size(14.dp))
        Text(text, style = MaterialTheme.typography.labelMedium, color = color, fontFamily = if (mono) FontFamily.Monospace else null)
    }
}

// ── The hex grid ─────────────────────────────────────────────────────

/** A faint hexagon grid drawn behind the content, over the aurora: gfgLock's texture. */
fun Modifier.hexGrid(color: Color, cell: Dp = 28.dp): Modifier = drawBehind {
    val r = cell.toPx() / 2
    val w = sqrt(3f) * r
    val stroke = Stroke(width = 1.dp.toPx())
    val hex = Path()
    var row = 0
    var y = 0f
    while (y < size.height + r * 2) {
        var x = if (row % 2 == 0) 0f else w / 2
        while (x < size.width + w) {
            hex.reset()
            for (i in 0..5) {
                val angle = Math.toRadians(60.0 * i - 30)
                val px = x + r * kotlin.math.cos(angle).toFloat()
                val py = y + r * kotlin.math.sin(angle).toFloat()
                if (i == 0) hex.moveTo(px, py) else hex.lineTo(px, py)
            }
            hex.close()
            drawPath(hex, color, style = stroke)
            x += w
        }
        y += r * 1.5f
        row++
    }
}

/** The grid's colour: barely there, so it is texture rather than pattern. */
@Composable
fun hexGridColor(): Color = MaterialTheme.colorScheme.primary.copy(alpha = if (GfgTheme.colors.dark) 0.07f else 0.06f)

// ── The shield loader ────────────────────────────────────────────────

/** A shield whose ring turns while keys are being made ("Securing…"); still where motion is off. */
@Composable
fun ShieldLoader(modifier: Modifier = Modifier, size: Dp = 96.dp, label: String = stringResource(R.string.securing)) {
    val color = MaterialTheme.colorScheme.primary
    val ring = Status.protected
    val motion = GfgTheme.effects.motion
    val transition = rememberInfiniteTransition(label = "shield")
    val turn by if (motion) transition.animateFloat(0f, 360f, infiniteRepeatable(tween(1400, easing = LinearEasing)), label = "turn")
    else remember { mutableFloatStateOf(0f) }
    val pulse by if (motion) transition.animateFloat(0.92f, 1f, infiniteRepeatable(tween(700), RepeatMode.Reverse), label = "pulse")
    else remember { mutableFloatStateOf(1f) }
    Canvas(modifier.size(size).semantics { contentDescription = label }) {
        val stroke = this.size.minDimension * 0.06f
        rotate(turn) {
            drawArc(ring.copy(alpha = 0.25f), 0f, 360f, false, Offset(stroke / 2, stroke / 2),
                Size(this.size.width - stroke, this.size.height - stroke), style = Stroke(stroke))
            drawArc(ring, 0f, 100f, false, Offset(stroke / 2, stroke / 2),
                Size(this.size.width - stroke, this.size.height - stroke), style = Stroke(stroke, cap = StrokeCap.Round))
        }
        scale(0.62f * pulse) { drawShield(color) }
    }
}

/** A shield filling the draw area, with a keyhole cut in it. */
private fun DrawScope.drawShield(color: Color) {
    val w = size.width
    val h = size.height
    val shield = Path().apply {
        moveTo(w * 0.5f, h * 0.04f)
        lineTo(w * 0.9f, h * 0.18f)
        lineTo(w * 0.9f, h * 0.47f)
        cubicTo(w * 0.9f, h * 0.72f, w * 0.72f, h * 0.88f, w * 0.5f, h * 0.97f)
        cubicTo(w * 0.28f, h * 0.88f, w * 0.1f, h * 0.72f, w * 0.1f, h * 0.47f)
        lineTo(w * 0.1f, h * 0.18f)
        close()
    }
    drawPath(shield, color)
    val hole = Color.White.copy(alpha = 0.92f)
    drawCircle(hole, radius = w * 0.085f, center = Offset(w * 0.5f, h * 0.43f))
    drawPath(Path().apply {
        moveTo(w * 0.46f, h * 0.46f)
        lineTo(w * 0.54f, h * 0.46f)
        lineTo(w * 0.565f, h * 0.66f)
        lineTo(w * 0.435f, h * 0.66f)
        close()
    }, hole)
}

// ── The status hero ──────────────────────────────────────────────────

/** An open vault for the status hero: its name, auto-lock minutes, and when it was last used. */
data class OpenVaultStatus(val name: String, val autoLockMinutes: Int, val lastActivityMs: Long)

/**
 * The top of the Files tab: a shield ringed in teal while every vault is locked, amber while any is
 * open, with the soonest auto-lock counting down and Lock now; the encrypted files seen; the cipher
 * new files get; and whether screenshots are blocked.
 */
@Composable
fun SecurityHero(
    vaults: List<VaultInfo>,
    readOpen: () -> List<OpenVaultStatus>,
    encryptedSeen: Int,
    algorithm: Algorithm,
    secure: Boolean,
    onLockAll: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val anyOpen = vaults.any { it.open }
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(anyOpen) {
        while (anyOpen) {
            now = System.currentTimeMillis()
            delay(1000)
        }
    }
    // Read each second: using a vault moves its auto-lock back.
    val open = remember(now, vaults) { readOpen() }
    val vaultCount = vaults.size
    val locked = open.isEmpty()
    val ring = if (locked) Status.protectedOnHero else Status.attentionOnHero
    val soonest = open.mapNotNull { Checkup.lockIn(it.autoLockMinutes, it.lastActivityMs, now) }.minOrNull()
    HeroCard(modifier) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(48.dp), contentAlignment = Alignment.Center) {
                Canvas(Modifier.size(48.dp)) {
                    val stroke = 3.dp.toPx()
                    drawCircle(ring.copy(alpha = 0.3f), radius = size.minDimension / 2 - stroke / 2, style = Stroke(stroke))
                    drawArc(ring, -90f, 360f, false, Offset(stroke / 2, stroke / 2), Size(size.width - stroke, size.height - stroke),
                        style = Stroke(stroke, cap = StrokeCap.Round))
                }
                Icon(if (locked) GfgIcons.Shield else GfgIcons.LockOpen, contentDescription = null,
                    tint = GfgTheme.colors.onHero, modifier = Modifier.size(24.dp))
            }
            Spacer(Modifier.width(14.dp))
            Column(Modifier.weight(1f)) {
                Text(
                    when {
                        vaultCount == 0 -> stringResource(R.string.status_no_vaults)
                        locked -> stringResource(R.string.status_all_locked)
                        else -> pluralStringResource(R.plurals.status_open, open.size, open.size)
                    },
                    style = MaterialTheme.typography.titleMedium,
                )
                val detail = when {
                    locked -> pluralStringResource(R.plurals.status_encrypted_seen, encryptedSeen, encryptedSeen)
                    soonest != null -> stringResource(R.string.status_locks_in, Checkup.clock(soonest))
                    else -> stringResource(R.string.status_stays_open)
                }
                Text(detail, style = MaterialTheme.typography.bodyMedium, fontFamily = if (!locked && soonest != null) FontFamily.Monospace else null)
            }
        }
        Spacer(Modifier.height(10.dp))
        // One under the other: side by side they don't fit a phone's width.
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            CipherChip(algorithm, onHero = true)
            if (secure) SecurePill(onHero = true)
        }
        if (!locked) {
            Spacer(Modifier.height(8.dp))
            PillButton(stringResource(R.string.lock_now), onLockAll, kind = PillKind.OnHero, icon = GfgIcons.Lock)
        }
    }
}

// ── The checkup ──────────────────────────────────────────────────────

/** The security checkup's lines: a tick or a warning each; tapping a warning fixes it (or goes where it can be fixed). */
@Composable
fun CheckupRows(checks: List<Check>, onFix: (CheckItem) -> Unit) {
    Column(Modifier.padding(vertical = 4.dp)) {
        checks.forEach { check -> CheckRow(check) { onFix(check.item) } }
    }
}

@Composable
private fun CheckRow(check: Check, onClick: () -> Unit) {
    val color = if (check.ok) Status.protected else Status.attention
    val title = stringResource(when (check.item) {
        CheckItem.RECOVERY_KEYS -> R.string.check_recovery
        CheckItem.AUTO_LOCK -> R.string.check_auto_lock
        CheckItem.BIOMETRIC -> R.string.check_biometric
        CheckItem.SCREENSHOTS -> R.string.check_screenshots
    })
    val detail = check.vaults.joinToString(", ")
    Row(
        Modifier.fillMaxWidth().then(if (check.ok) Modifier else Modifier.clickable(onClickLabel = stringResource(R.string.fix), onClick = onClick))
            .padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Icon(if (check.ok) icon(R.drawable.ic_check_circle) else GfgIcons.Warning, contentDescription = null, tint = color,
            modifier = Modifier.size(24.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            if (detail.isNotEmpty()) Text(detail, style = MaterialTheme.typography.bodyMedium, color = quiet())
        }
        if (!check.ok) Text(stringResource(R.string.fix), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
    }
}

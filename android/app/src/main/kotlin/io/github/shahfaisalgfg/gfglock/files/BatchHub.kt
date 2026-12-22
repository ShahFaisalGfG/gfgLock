// BatchHub.kt - the one batch the app runs at a time, shared by the screen that starts it and the
// foreground service that runs it. The password stays in this process: it never goes into an
// Intent, which the system could keep.

package io.github.shahfaisalgfg.gfglock.files

import android.net.Uri
import java.io.File
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** A batch the screen asked for: results go into [outputTree] or [outputDir], or next to their originals without either. */
class BatchRequest(
    val mode: Mode,
    val sources: List<SourceFile>,
    val password: String,
    val options: BatchOptions,
    val outputTree: Uri?,
    val outputDir: File? = null,
)

/** What the screen shows about the batch. */
sealed interface BatchState {
    data object Idle : BatchState

    data class Running(val mode: Mode, val progress: BatchProgress?, val stopping: Boolean = false) : BatchState

    /** The [results] of [sources], in the same order. */
    data class Finished(val mode: Mode, val sources: List<SourceFile>, val results: List<FileResult>) : BatchState {
        /** True when there is nothing to tell but that it is done, or that the user stopped it. */
        val wentWell: Boolean get() = results.all { (it.outcome == Outcome.DONE && it.reason == null) || it.reason == Reason.STOPPED }

        /** The files that failed, to try again. */
        val failed: List<SourceFile> get() = sources.zip(results).filter { (_, result) -> result.outcome == Outcome.FAILED }.map { it.first }
    }
}

object BatchHub {
    private val mutableState = MutableStateFlow<BatchState>(BatchState.Idle)
    private val stop = AtomicBoolean(false)
    private var pending: BatchRequest? = null

    val state: StateFlow<BatchState> = mutableState.asStateFlow()

    /** True while a batch is waiting or running. */
    val busy: Boolean get() = mutableState.value is BatchState.Running

    /** Hand a request to the service; false while another batch is running. */
    @Synchronized
    fun submit(request: BatchRequest): Boolean {
        if (busy) return false
        pending = request
        stop.set(false)
        mutableState.value = BatchState.Running(request.mode, null)
        return true
    }

    /** The request the service runs next (once). */
    @Synchronized
    fun take(): BatchRequest? = pending.also { pending = null }

    /** Ask the running batch to stop at its next chunk. */
    fun requestStop() {
        stop.set(true)
        (mutableState.value as? BatchState.Running)?.let { mutableState.value = it.copy(stopping = true) }
    }

    val stopRequested: Boolean get() = stop.get()

    fun progress(mode: Mode, progress: BatchProgress) {
        mutableState.value = BatchState.Running(mode, progress, stop.get())
    }

    fun finish(mode: Mode, sources: List<SourceFile>, results: List<FileResult>) {
        mutableState.value = BatchState.Finished(mode, sources, results)
    }

    /** The finished batch has been told about. */
    fun dismiss() {
        if (mutableState.value is BatchState.Finished) mutableState.value = BatchState.Idle
    }
}

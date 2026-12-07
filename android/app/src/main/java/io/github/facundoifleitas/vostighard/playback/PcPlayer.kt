package io.github.facundoifleitas.vostighard.playback

import android.os.Looper
import android.os.SystemClock
import androidx.annotation.OptIn
import androidx.media3.common.C
import androidx.media3.common.DeviceInfo
import androidx.media3.common.Player
import androidx.media3.common.SimpleBasePlayer
import androidx.media3.common.util.UnstableApi
import com.google.common.util.concurrent.Futures
import com.google.common.util.concurrent.ListenableFuture
import io.github.facundoifleitas.vostighard.VostighardApp
import io.github.facundoifleitas.vostighard.data.Api
import io.github.facundoifleitas.vostighard.data.NotPairedException
import io.github.facundoifleitas.vostighard.data.PcClosedException
import io.github.facundoifleitas.vostighard.data.PcState
import io.github.facundoifleitas.vostighard.data.QueueRow
import io.github.facundoifleitas.vostighard.data.RefusedException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.guava.future
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.io.IOException
import kotlin.coroutines.cancellation.CancellationException

private const val POLL_MS = 1000L
private const val OPEN_WAIT_MS = 20_000L
private const val VOLUME_STEP = 5

/** How the PC looks from here. */
sealed interface PcStatus {
    data object Unknown : PcStatus
    data object Closed : PcStatus
    data object Opening : PcStatus
    data object Unreachable : PcStatus
    data class Open(val state: PcState) : PcStatus
}

/** The desktop app as a Media3 player: the notification, the lock screen, headsets and the
 *  phone's volume keys control the PC, and the screens show what plays there. It asks the PC
 *  every second while it is the chosen output. */
@OptIn(UnstableApi::class)
class PcPlayer(private val app: VostighardApp, private val scope: CoroutineScope) :
    SimpleBasePlayer(Looper.getMainLooper()), Output {
    override val kind = PC

    private val statusFlow = MutableStateFlow<PcStatus>(PcStatus.Unknown)
    val status: StateFlow<PcStatus> get() = statusFlow

    private val modeFlow = MutableStateFlow(app.playMode.value)
    override val mode: StateFlow<String> get() = modeFlow

    private val changeCount = MutableStateFlow(0)
    override val changes: StateFlow<Int> get() = changeCount

    private var state: PcState? = null
    private var stateAt = 0L
    private var polling: Job? = null
    private val lock = Mutex()

    private fun api(): Api? = app.pairing.current.value?.let { Api(it, app.http) }

    fun startPolling() {
        if (polling?.isActive == true) return
        polling = scope.launch {
            while (isActive) {
                refresh()
                delay(POLL_MS)
            }
        }
    }

    /** Ask once, e.g. to show the PC's state before choosing it. */
    fun check() {
        scope.launch { refresh() }
    }

    fun stopPolling() {
        polling?.cancel()
        polling = null
    }

    private suspend fun refresh() {
        val api = api() ?: return
        try {
            show(api.pc())
        } catch (e: CancellationException) {
            throw e
        } catch (e: PcClosedException) {
            if (statusFlow.value != PcStatus.Opening) show(null, PcStatus.Closed)
        } catch (e: IOException) {
            show(null, PcStatus.Unreachable)
        }
    }

    private fun show(new: PcState?, status: PcStatus? = null) {
        val old = state
        state = new
        stateAt = SystemClock.elapsedRealtime()
        statusFlow.value = status ?: PcStatus.Open(new!!)
        new?.let { modeFlow.value = it.mode }
        if (old?.track?.id != new?.track?.id || old?.queued != new?.queued || old?.mode != new?.mode) changeCount.value++
        invalidateState()
    }

    /** Open Vostighard on the PC and wait until it answers. */
    fun open() {
        scope.launch { openAndWait() }
    }

    private suspend fun openAndWait(): Boolean {
        val api = api() ?: return false
        statusFlow.value = PcStatus.Opening
        try {
            api.openPc()
            val until = SystemClock.elapsedRealtime() + OPEN_WAIT_MS
            while (SystemClock.elapsedRealtime() < until) {
                try {
                    show(api.pc())
                    return true
                } catch (e: PcClosedException) {
                    delay(700)
                }
            }
            app.notify("Vostighard no terminó de abrirse en la PC")
        } catch (e: CancellationException) {
            throw e
        } catch (e: IOException) {
            report(e)
        }
        show(null, PcStatus.Closed)
        return false
    }

    /** One command at a time; if the app is closed on the PC, it is opened first. */
    private fun command(call: suspend (Api) -> PcState): ListenableFuture<*> = scope.future {
        val api = api() ?: return@future
        lock.withLock {
            try {
                show(call(api))
            } catch (e: CancellationException) {
                throw e
            } catch (e: PcClosedException) {
                if (openAndWait()) {
                    try {
                        show(call(api))
                    } catch (e: IOException) {
                        report(e)
                    }
                }
            } catch (e: IOException) {
                report(e)
            }
        }
    }

    private fun report(e: IOException) {
        when (e) {
            is NotPairedException -> app.notify("La PC ya no reconoce este celular")
            is RefusedException -> app.notify(e.message ?: "La PC rechazó el pedido")
            is PcClosedException -> app.notify("La PC no tiene Vostighard abierto")
            else -> app.notify("No se puede conectar con la PC")
        }
    }

    // ----- Output -----

    override fun start(kind: String, id: Long, trackId: Long?) {
        command { it.pcPlay(kind, id, mode.value, trackId) }
    }

    override fun queue(trackIds: List<Long>, playNext: Boolean) {
        command {
            val reply = it.pcQueue(trackIds, playNext)
            val what = if (trackIds.size == 1) "1 tema" else "${trackIds.size} temas"
            app.notify(if (playNext) "$what a continuación en la PC" else "$what en la cola de la PC")
            reply
        }
    }

    override fun setMode(mode: String) {
        modeFlow.value = mode
        command { it.pcMode(mode) }
    }

    override fun jump(trackId: Long) {
        command { it.pcJump(trackId) }
    }

    override fun dequeue(trackId: Long) {
        command { it.pcDequeue(trackId) }
    }

    override suspend fun queueView(api: Api): List<QueueRow> = try {
        api.pcQueueView()
    } catch (e: PcClosedException) {
        emptyList()
    }

    /** What the phone was playing continues on the PC, at the same second. */
    fun takeFromPhone(position: Double, playing: Boolean) = command {
        val state = it.handoffToPc(position, playing)
        app.setOutputKind(PC)
        state
    }

    fun next() = command { it.pcCommand("next") }

    fun previous() = command { it.pcCommand("previous") }

    fun setVolume(value: Int) = command { it.pcVolume(value.coerceIn(0, 100)) }

    fun setBitPerfect(on: Boolean) = command { it.pcBitPerfect(on) }

    // ----- Player -----

    override fun getState(): State {
        val s = state
        val builder = State.Builder()
            .setAvailableCommands(
                Player.Commands.Builder().addAll(
                    COMMAND_PLAY_PAUSE, COMMAND_SEEK_IN_CURRENT_MEDIA_ITEM, COMMAND_GET_CURRENT_MEDIA_ITEM,
                    COMMAND_GET_METADATA, COMMAND_GET_TIMELINE, COMMAND_GET_DEVICE_VOLUME,
                    COMMAND_SET_DEVICE_VOLUME_WITH_FLAGS, COMMAND_ADJUST_DEVICE_VOLUME_WITH_FLAGS,
                    COMMAND_STOP, COMMAND_RELEASE,
                ).build()
            )
            .setDeviceInfo(DeviceInfo.Builder(DeviceInfo.PLAYBACK_TYPE_REMOTE).setMaxVolume(100).build())
            .setDeviceVolume((s?.volume ?: 0).coerceIn(0, 100))
        val track = s?.track
        val api = api()
        if (s == null || track == null || api == null) {
            return builder.setPlaybackState(STATE_IDLE).setPlaylist(emptyList()).build()
        }
        val positionMs = (s.position * 1000).toLong()
        val item = MediaItemData.Builder(track.id)
            .setMediaItem(track.toMediaItem(api))
            .setDurationUs(if (s.duration > 0) (s.duration * 1_000_000).toLong() else C.TIME_UNSET)
            .setIsSeekable(true)
            .build()
        return builder
            .setPlaylist(listOf(item))
            .setCurrentMediaItemIndex(0)
            .setPlaybackState(STATE_READY)
            .setPlayWhenReady(!s.paused, PLAY_WHEN_READY_CHANGE_REASON_REMOTE)
            .setContentPositionMs(
                if (s.paused) PositionSupplier.getConstant(positionMs)
                else PositionSupplier.getExtrapolating(positionMs + SystemClock.elapsedRealtime() - stateAt, 1f)
            )
            .build()
    }

    override fun handleSetPlayWhenReady(playWhenReady: Boolean) =
        command { it.pcCommand(if (playWhenReady) "resume" else "pause") }

    override fun handleSeek(mediaItemIndex: Int, positionMs: Long, seekCommand: Int) =
        command { it.pcSeek(positionMs.coerceAtLeast(0) / 1000.0) }

    override fun handleSetDeviceVolume(deviceVolume: Int, flags: Int) = setVolume(deviceVolume)

    override fun handleIncreaseDeviceVolume(flags: Int) = setVolume((state?.volume ?: 0) + VOLUME_STEP)

    override fun handleDecreaseDeviceVolume(flags: Int) = setVolume((state?.volume ?: 0) - VOLUME_STEP)

    override fun handleStop(): ListenableFuture<*> = Futures.immediateVoidFuture()

    override fun handleRelease(): ListenableFuture<*> {
        stopPolling()
        return Futures.immediateVoidFuture()
    }
}

package io.github.facundoifleitas.vostighard.playback

import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import io.github.facundoifleitas.vostighard.VostighardApp
import io.github.facundoifleitas.vostighard.data.Api
import io.github.facundoifleitas.vostighard.data.NoSessionException
import io.github.facundoifleitas.vostighard.data.NotPairedException
import io.github.facundoifleitas.vostighard.data.PcClosedException
import io.github.facundoifleitas.vostighard.data.QueueRow
import io.github.facundoifleitas.vostighard.data.RefusedException
import io.github.facundoifleitas.vostighard.data.SessionState
import io.github.facundoifleitas.vostighard.data.Track
import android.content.Context
import androidx.core.content.edit
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.io.IOException
import kotlin.coroutines.cancellation.CancellationException

private const val MIN_LISTEN_MS = 30_000L   // or half the track, if it is shorter (same as the desktop)
private const val RESTART_BELOW_MS = 3_000L

/** Plays what the PC decides: the player always holds [current, next], like the desktop's mpv
 *  playlist, so songs follow each other without gaps. Reports listened tracks to the PC. */
class Sequencer(private val app: VostighardApp, private val player: Player, private val scope: CoroutineScope) :
    Player.Listener, Output {
    override val kind = PHONE
    override val mode: StateFlow<String> get() = app.playMode

    private data class Source(val kind: String, val id: Long)

    private val lock = Mutex()
    private var source: Source? = null
    private var listenedId: String? = null
    private var reported = false
    private var heardMs = 0L
    private var lastPosition = 0L
    private val ticker: Job
    private val saved = app.getSharedPreferences("last_played", Context.MODE_PRIVATE)
    private val changeCount = MutableStateFlow(0)

    /** Grows after every change of what plays or what is queued, so screens can reload. */
    override val changes: StateFlow<Int> get() = changeCount

    val active get() = source != null

    init {
        player.addListener(this)
        ticker = scope.launch {
            while (isActive) {
                checkListened()
                remember()
                delay(1000)
            }
        }
        restore()
    }

    /** Like the desktop: what played last is loaded again, paused at the same second. */
    private fun restore() {
        val kind = saved.getString("kind", null) ?: return
        val id = saved.getLong("id", 0)
        val trackId = saved.getLong("track", 0)
        val position = saved.getLong("position", 0)
        run(quiet = true) {
            val state = it.start(kind, id, app.playMode.value, trackId)
            if (player.mediaItemCount > 0) return@run   // something started meanwhile
            source = Source(kind, id)
            val items = listOfNotNull(state.current, state.next).map { t -> t.toMediaItem(it) }
            player.setMediaItems(items, 0, position)
            player.prepare()
        }
    }

    private fun remember() {
        val from = source ?: return
        val trackId = player.currentMediaItem?.mediaId?.toLongOrNull() ?: return
        saved.edit {
            putString("kind", from.kind)
            putLong("id", from.id)
            putLong("track", trackId)
            putLong("position", player.currentPosition)
        }
    }

    override suspend fun queueView(api: Api): List<QueueRow> = try {
        api.queueView()
    } catch (e: NoSessionException) {
        emptyList()
    }

    override fun jump(trackId: Long) = run { load(it, session(it) { api -> api.jump(trackId) }) }

    override fun dequeue(trackId: Long) = run { replaceNext(it, session(it) { api -> api.dequeue(trackId) }.next) }

    private fun api(): Api? = app.pairing.current.value?.let { Api(it, app.http) }

    override fun start(kind: String, id: Long, trackId: Long?) = run {
        val state = it.start(kind, id, app.playMode.value, trackId)
        source = Source(kind, id)
        load(it, state)
    }

    /** Seconds into the current track and whether it sounds, to hand it over to the PC. */
    val handoffPoint get() = player.currentPosition / 1000.0 to player.isPlaying

    /** What the PC was playing continues here, at the same second; the PC pauses. */
    fun takeFromPc() = run {
        val h = it.handoffToPhone()
        app.setPlayMode(h.session.mode)
        source = Source(h.source.kind, h.source.id)
        val items = listOfNotNull(h.session.current, h.session.next).map { t -> t.toMediaItem(it) }
        if (items.isEmpty()) return@run
        app.setOutputKind(PHONE)
        player.setMediaItems(items, 0, (h.position * 1000).toLong())
        player.prepare()
        if (h.playing) player.play() else player.pause()
    }

    fun skip() = run { load(it, session(it) { api -> api.next() }) }

    fun previous() {
        if (player.currentPosition > RESTART_BELOW_MS || source == null) {
            player.seekTo(0)
            return
        }
        run {
            val state = session(it) { api -> api.previous() }
            if (state.current == null) player.seekTo(0) else load(it, state)
        }
    }

    override fun setMode(mode: String) {
        app.setPlayMode(mode)
        if (source != null) run { replaceNext(it, session(it) { api -> api.mode(mode) }.next) }
    }

    override fun queue(trackIds: List<Long>, playNext: Boolean) {
        if (source == null) {
            app.notify("Primero reproducí algo")
            return
        }
        run {
            val state = session(it) { api -> api.queue(trackIds, playNext) }
            replaceNext(it, state.next)
            val what = if (trackIds.size == 1) "1 tema" else "${trackIds.size} temas"
            app.notify(if (playNext) "$what a continuación" else "$what en la cola")
        }
    }

    fun stop() {
        source = null
        saved.edit { clear() }
        player.stop()
        player.clearMediaItems()
    }

    override fun onMediaItemTransition(mediaItem: MediaItem?, reason: Int) {
        if (reason == Player.MEDIA_ITEM_TRANSITION_REASON_PLAYLIST_CHANGED || source == null) return
        if (player.currentMediaItemIndex == 0) return
        run {   // the preloaded next one started: the PC moves on too and says what follows
            val state = session(it) { api -> api.next() }
            val playing = player.currentMediaItem?.mediaId
            if (state.current?.id?.toString() != playing) {
                load(it, state)
                return@run
            }
            while (player.currentMediaItemIndex > 0) player.removeMediaItem(0)
            replaceNext(it, state.next)
        }
    }

    private fun load(api: Api, state: SessionState) {
        val items = listOfNotNull(state.current, state.next).map { it.toMediaItem(api) }
        if (items.isEmpty()) return
        player.setMediaItems(items, 0, 0)
        player.prepare()
        player.play()
    }

    private fun replaceNext(api: Api, next: Track?) {
        val after = player.currentMediaItemIndex + 1
        if (player.mediaItemCount > after) {
            if (player.getMediaItemAt(after).mediaId == next?.id?.toString()) return
            player.removeMediaItems(after, player.mediaItemCount)
        }
        next?.let { player.addMediaItem(it.toMediaItem(api)) }
    }

    /** A session call; if the PC lost the session (it restarted), start it again from what plays. */
    private suspend fun session(api: Api, call: suspend (Api) -> SessionState): SessionState = try {
        call(api)
    } catch (e: NoSessionException) {
        val from = source ?: throw e
        api.start(from.kind, from.id, app.playMode.value, player.currentMediaItem?.mediaId?.toLongOrNull())
        call(api)
    }

    /** One request to the PC at a time, in order; errors become a short notice unless quiet. */
    private fun run(quiet: Boolean = false, block: suspend (Api) -> Unit) {
        scope.launch {
            val api = api() ?: return@launch
            lock.withLock {
                try {
                    block(api)
                    changeCount.value++
                } catch (e: CancellationException) {
                    throw e
                } catch (e: IOException) {
                    if (!quiet) report(e)
                }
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

    /** A track counts as listened after 30 s of it, or half if it is shorter; seeking doesn't count. */
    private fun checkListened() {
        val id = player.currentMediaItem?.mediaId ?: return
        val position = player.currentPosition
        if (id != listenedId) {
            listenedId = id
            reported = false
            heardMs = 0
            lastPosition = position
        }
        val step = position - lastPosition
        if (player.isPlaying && step in 1..2500) heardMs += step
        lastPosition = position
        val duration = player.duration.takeIf { it != C.TIME_UNSET && it > 0 }
        val needed = duration?.let { minOf(MIN_LISTEN_MS, it / 2) } ?: MIN_LISTEN_MS
        if (!reported && source != null && heardMs >= needed) {
            reported = true
            val trackId = id.toLongOrNull() ?: return
            run { session(it) { api -> api.listened(trackId); SessionState(mode = "") } }
        }
    }

    fun release() {
        ticker.cancel()
        player.removeListener(this)
    }
}

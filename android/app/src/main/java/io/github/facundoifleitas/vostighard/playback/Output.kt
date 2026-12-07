package io.github.facundoifleitas.vostighard.playback

import io.github.facundoifleitas.vostighard.data.Api
import io.github.facundoifleitas.vostighard.data.QueueRow
import kotlinx.coroutines.flow.StateFlow

const val PHONE = "phone"
const val PC = "pc"

/** Where the music sounds: this phone (Sequencer) or the PC (PcPlayer). The screens only talk
 *  to this, so every button works the same on both. */
interface Output {
    val kind: String

    /** The play mode of what sounds there. */
    val mode: StateFlow<String>

    /** Grows after every change of what plays or what is queued, so screens can reload. */
    val changes: StateFlow<Int>

    fun start(kind: String, id: Long, trackId: Long? = null)
    fun queue(trackIds: List<Long>, playNext: Boolean)
    fun setMode(mode: String)
    fun jump(trackId: Long)
    fun dequeue(trackId: Long)
    suspend fun queueView(api: Api): List<QueueRow>
}
